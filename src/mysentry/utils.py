from __future__ import annotations

import hashlib
import itertools
import logging
from datetime import datetime
from pathlib import Path

import orjson
from advanced_alchemy.utils.fixtures import open_fixture_async
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError as DuplicateKeyError
from structlog import get_logger

from .cache import CacheClient
from .config import const, sqlalchemy_config, struct_logging_config
from .models import LogRecord, Project, Token

logger = get_logger()


def unify_logging() -> None:
    # remove other loggers' handlers
    all_logger_names = logging.root.manager.loggerDict.keys()
    has_handler_logger_names = [
        "uvicorn.access",
        "uvicorn",
        "sqlalchemy.engine.Engine",
    ]

    for logger_name in all_logger_names:
        logging_logger = logging.getLogger(logger_name)
        logging_logger.handlers.clear()
        logging_logger.propagate = True

    # apply monkey patch for some loggers
    class StructlogHandler(logging.Handler):
        def __init__(self, module: str):
            self._module = module
            get_logger = struct_logging_config.configure()
            self._logger = get_logger()
            super().__init__()

        def emit(self, record: logging.LogRecord) -> None:
            level = record.levelname.lower()
            record.module = f"{self._module}:{record.module}"
            _logger = self._logger.bind(  # pyright: ignore[reportAttributeAccessIssue]
                _from_structlog=False,
                _record=record,
            )
            log = getattr(_logger, level)
            log(record.msg % record.args)

    def patched_addHandler(*_args, **_kwargs) -> None:  # noqa: ANN002, N802
        return None

    for logger_name in has_handler_logger_names:
        logging_logger = logging.getLogger(logger_name)
        logging_logger.handlers.clear()
        logging_logger.addHandler(StructlogHandler(logger_name))
        logging_logger.addHandler = patched_addHandler
        logging_logger.propagate = False


async def seed_database() -> None:
    log = logger.bind()
    log.info("seeding database...")
    fixtures_path = Path(__file__).parent.parent.parent / "fixtures"
    filename_model_rowmappers = [
        ("project", Project, lambda x: x),
        (
            "token",
            Token,
            lambda x: x
            | {
                "created_at": datetime.fromisoformat(x["created_at"]),
                "expires_at": datetime.fromisoformat(x["expires_at"]),
                "short_hash": bytes.fromhex(x["short_hash"]),
            },
        ),
        (
            "log_record",
            LogRecord,
            lambda x: x
            | {
                "timestamp": datetime.fromisoformat(x["timestamp"]),
                "content": orjson.loads(x["content"]),
            },
        ),
    ]
    async with sqlalchemy_config.get_session() as db_session:
        for filename, Model, rowmapper in filename_model_rowmappers:  # noqa: N806
            log.info("seeding %s", Model.__tablename__)
            count = await db_session.execute(select(func.count(1)).select_from(Model))
            count = count.scalar_one()
            if count:
                log.info("row exists (count=%s), ignored", count)
                continue
            log.info("attempting to load fixtures from %s/%s.json", fixtures_path, filename)
            data = await open_fixture_async(fixtures_path, filename)
            log.info("loaded %s items from fixture", len(data))
            try:
                for batch in itertools.batched(data, n=const.logging_batch_size, strict=False):
                    db_session.add_all(Model(**rowmapper(item)) for item in batch)
                    await db_session.flush()
                    db_session.expunge_all()
                await db_session.commit()
            except DuplicateKeyError:
                log.info("row exists (DuplicateKeyError) ignored")
            finally:
                await db_session.rollback()
    log.info("seeding database...done")


async def seed_redis_bf() -> None:
    log = logger.bind()
    log.info("seeding redis bloom filter...")
    key = const.token_bf_key
    async with CacheClient() as client, sqlalchemy_config.get_session() as db_session:
        stmt = select(Token.short_hash)
        result = await db_session.scalars(stmt)
        if items := result.all():
            await client.redis.bf().insert(key=key, items=items)
        else:
            log.info("no token exists")
    log.info("seeding redis bloom filter...done")


def token_short_hash(plain_token: bytes) -> bytes:
    return hashlib.sha256(plain_token).digest()[: const.token_short_hash_length]


__all__ = ["seed_database", "seed_redis_bf", "unify_logging"]
