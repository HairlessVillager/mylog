import asyncio
import json
import uuid
from datetime import datetime, timezone
from typing import Self, cast

from msgspec.msgpack import Decoder, encode
from msgspec.structs import astuple
from redis.asyncio import Redis
from redis.typing import KeyT, StreamIdT
from structlog import get_logger

from src.mysentry.cache import cache_client
from src.mysentry.config import const, sqlalchemy_config
from src.mysentry.dto import LogRecordDTO
from src.mysentry.models import LogRecord
from src.mysentry.utils import unify_logging

type XReadResult = list[tuple[KeyT, list[tuple[StreamIdT, dict[bytes, bytes]]]]]

unify_logging()
logger = get_logger("background_task")


class BatchInsertLogging:
    @staticmethod
    def get_last_ids_key(stream_name: KeyT) -> str:
        if isinstance(stream_name, str):
            return f"lastid:{stream_name}"
        elif isinstance(stream_name, bytes):
            return f"lastid:{stream_name.decode()}"
        elif isinstance(stream_name, memoryview):
            return f"lastid:{bytes(stream_name).decode()}"
        else:
            raise TypeError(f"unsupported type {type(stream_name)} for building cache key")

    @classmethod
    async def new(cls) -> Self:
        async with cache_client() as client:
            key = const.logging_stream_key
            last_ids: dict[KeyT, StreamIdT] = {
                key: await client.get(cls.get_last_ids_key(key)) or b"0-0"
            }
        return cls(last_ids=last_ids)

    def __init__(self, last_ids: dict[KeyT, StreamIdT]):
        self.last_ids = last_ids
        self.decoder = Decoder(type=list[LogRecordDTO])

    async def fetch_stream_messages(self, redis: Redis) -> list[LogRecordDTO]:
        messages: list[LogRecordDTO] = []
        logger.debug(f"last_ids (before): {self.last_ids}")
        result: XReadResult = await redis.xread(
            streams=self.last_ids, count=const.logging_batch_size
        )
        for stream_key, message in result:
            for message_id, message_data in message:
                messages.extend(self.decoder.decode(message_data[const.redis_msgpack_field]))
            self.last_ids[stream_key] = message_id
            logger.debug("redis stream last id", stream_key=stream_key, message_id=message_id)
        logger.debug(f"last_ids (after): {self.last_ids}")
        logger.info(f"read {len(messages)} messages from Redis Stream", rcount=len(messages))
        return messages

    async def postgres_copy_from(self, data: list[LogRecordDTO]):
        from asyncpg import Connection as PgConnection

        async with sqlalchemy_config.get_session() as session:
            async_con = await session.connection()
            raw_con = await async_con.get_raw_connection()
            pg_con = cast(PgConnection, raw_con.driver_connection)
            columns = LogRecordDTO.__struct_fields__
            logger.debug("run COPY FROM...")
            result = await pg_con.copy_records_to_table(  # COPY FROM in sql
                table_name=LogRecord.__tablename__,
                records=(astuple(row) for row in data),
                columns=columns,
            )
            tag, count = cast(str, result).split()
            assert tag == "COPY", f"COPY FROM unexpectedly returned: {result}"
            logger.info("successd to run COPY FROM", wcount=count)

    async def postgres_insert(self, data: list[LogRecordDTO]):
        from sqlalchemy.dialects.postgresql import insert as pg_insert

        async with sqlalchemy_config.get_session() as session:
            con = await session.connection()
            await con.execution_options(preserve_rowcount=True)
            logger.debug("try to run batch INSERT with ON CONFLICT DO NOTHING")
            stmt = pg_insert(LogRecord).values([record.to_dict() for record in data])
            stmt = stmt.on_conflict_do_nothing(index_elements=["id"])
            result = await session.execute(stmt)
            await session.commit()
            logger.info("successfully completed batch INSERT", wcount=result.rowcount)

    async def loop(self, redis: Redis):
        from asyncpg.exceptions import UniqueViolationError as PgUniqueViolationError

        logger.debug("fetch_stream_messages...")
        messages = await self.fetch_stream_messages(redis)
        if not messages:
            return

        try:
            logger.debug("postgres_copy_from...")
            await self.postgres_copy_from(messages)

        except PgUniqueViolationError as e:
            logger.warning(
                "encountered PgUniqueViolationError, fallback to insert",
                exc=e,
                detail=e.detail,  # type: ignore
            )
            await self.postgres_insert(messages)

        except Exception as e:
            logger.exception("failed to postgres_copy_from, fallback to insert", exc=e)
            await self.postgres_insert(messages)

        logger.debug("set last_ids...")
        key = const.logging_stream_key
        await redis.set(self.get_last_ids_key(key), self.last_ids[key])

    async def run(self):
        async with cache_client() as client:
            while True:
                try:
                    start_time = datetime.now()
                    await self.loop(client)
                    processing_time = (datetime.now() - start_time).total_seconds()
                    wait_time = const.logging_batch_interval_ms / 1000 - processing_time
                    logger.info(f"sleep {wait_time}s", wait_time=wait_time)
                    if wait_time > 0:
                        await asyncio.sleep(wait_time)
                except asyncio.CancelledError:
                    logger.info("cannelled")
                    break
                except Exception as e:
                    logger.exception(f"loop encountered an error, sleep and continue: {e}")
                    await asyncio.sleep(const.logging_batch_interval_ms / 1000)


async def test():
    row = {
        "id": uuid.uuid4(),
        "timestamp": datetime.now(tz=timezone.utc),
        "content": json.dumps(dict(level="info", msg="hello")),
        "project_id": 1,
    }

    async with cache_client() as client:
        await client.xadd("logging", {const.redis_msgpack_field: encode([row])})
        resp = await client.xread({"test": 0}, 2)
        logger.info(resp)

        x = await BatchInsertLogging.new()
        ls = await x.fetch_stream_messages(client)
        logger.info(ls)
        await x.postgres_copy_from(ls)


async def main():
    x = await BatchInsertLogging.new()
    task = asyncio.create_task(x.run())
    await task


if __name__ == "__main__":
    asyncio.run(main())
