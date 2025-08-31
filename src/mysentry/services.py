from __future__ import annotations

import itertools
import secrets
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from enum import Enum
from textwrap import dedent
from typing import TYPE_CHECKING, Annotated, Any, cast

import structlog
from advanced_alchemy.extensions.litestar import (
    repository,
    service,
)
from advanced_alchemy.service.typing import BulkModelDictT, ModelDictT, schema_dump
from msgspec import msgpack
from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import JSONB
from uuid_utils import uuid7

from .cache import cache_client
from .config import const, password_backend
from .models import LogRecord, Project, Token
from .utils import token_short_hash

if TYPE_CHECKING:
    from advanced_alchemy.filters import FilterTypes
    from litestar.params import Dependency
    from redis.typing import EncodableT, FieldT

logger = structlog.get_logger()


class ProjectService(service.SQLAlchemyAsyncRepositoryService[Project]):
    class Repo(repository.SQLAlchemyAsyncRepository[Project]):
        model_type = Project

    repository_type = Repo


class TokenService(service.SQLAlchemyAsyncRepositoryService[Token]):
    class Repo(repository.SQLAlchemyAsyncRepository[Token]):
        model_type = Token

    repository_type = Repo

    def get_token_cache_key(self, plain_token: bytes) -> bytes:
        return b"cache:token:" + plain_token

    async def create_with_plain(
        self,
        data: ModelDictT[Token],
        **kwargs,
    ) -> tuple[str, Token]:
        plain_token_bs = secrets.token_bytes(const.token_length)
        hashed_token = password_backend.hash(plain_token_bs)
        short_hash = token_short_hash(plain_token_bs)
        data = schema_dump(data)
        data["hashed_token"] = hashed_token
        data["short_hash"] = short_hash
        if "duration_days" in data:
            now = datetime.now(UTC)
            data["created_at"] = now
            data["expires_at"] = now + timedelta(days=data["duration_days"])
        db_obj = await super().create(data, **kwargs)
        async with cache_client() as client:
            logger.debug("short_hash: %s", short_hash)
            await client.bf().add(const.token_bf_key, short_hash)
        return (plain_token_bs.hex(), db_obj)

    async def query_project_id(self, plain_token: bytes) -> int | None:
        logger.debug(plain_token.hex())
        key = self.get_token_cache_key(plain_token)
        async with cache_client() as client:
            logger.debug("query short hash")
            short_hash = token_short_hash(plain_token)
            logger.debug("short_hash: %s", short_hash)
            is_bf_exists = await client.bf().exists(const.token_bf_key, short_hash)
            if not is_bf_exists:
                logger.debug("short hash not exists")
                return None
            if project_id := await client.get(key):
                logger.debug("cache hit", method="query_project_id")
                return int(project_id)
            logger.debug("cache miss", method="query_project_id")
            project_id = await self.querydb_project_id(
                short_hash=short_hash, plain_token=plain_token
            )
            if project_id:
                await client.set(key, project_id, ex=3600)
            return project_id

    async def querydb_project_id(self, short_hash: bytes, plain_token: bytes) -> int | None:
        now = datetime.now(UTC)
        db_objs = await super().list(short_hash=short_hash)
        for db_obj in db_objs:
            if db_obj.expires_at <= now:
                continue
            if password_backend.verify(plain_token, db_obj.hashed_token):
                return db_obj.project_id
        return None


class LogService(service.SQLAlchemyAsyncRepositoryService[LogRecord]):
    class Repo(repository.SQLAlchemyAsyncRepository[LogRecord]):
        model_type = LogRecord

    repository_type = Repo

    async def _populate_project_id(
        self, data: ModelDictT[LogRecord], project_id: int
    ) -> ModelDictT[LogRecord]:
        return schema_dump(data) | {"project_id": project_id}

    async def _populate_id(self, data: dict[str, Any], project_id: int) -> ModelDictT[LogRecord]:
        return data | {"id": uuid7().bytes, "project_id": project_id}

    async def create_with_project_id(
        self, data: ModelDictT[LogRecord], project_id: int, **kwargs
    ) -> LogRecord:
        data = self._populate_project_id(data, project_id)
        return await super().create(data, **kwargs)

    async def create_in_queue(self, data: ModelDictT[LogRecord], project_id: int) -> None:
        return await self.create_many_in_queue([data], project_id)

    async def create_many_with_project_id(
        self, data: BulkModelDictT[LogRecord], project_id: int, **kwargs
    ) -> Sequence[LogRecord]:
        if isinstance(data, Sequence):
            data = [self._populate_project_id(row, project_id) for row in data]
        return await super().create_many(data, **kwargs)

    async def _check_jsons(self, data: Sequence[ModelDictT[LogRecord]]) -> list[dict[str, Any]]:
        repo = cast("repository.SQLAlchemyAsyncRepository", self.repository)
        placeholders = ", ".join([f"(:p{i})" for i in range(len(data))])
        stmt = dedent(f"""\
            SELECT j IS JSON
            FROM (VALUES {placeholders}) AS _(j)
        """)  # noqa: S608
        stmt = text(stmt)
        params = {f"p{i}": row.content for i, row in enumerate(data)}  # pyright: ignore[reportAttributeAccessIssue]
        result = await repo.session.execute(stmt, params)
        filtered = itertools.compress(data, result.scalars().all())
        return [schema_dump(row) for row in filtered]

    async def create_many_in_queue(
        self, data: BulkModelDictT[LogRecord], project_id: int
    ) -> None:
        if not data:
            logger.debug("no data")
            return
        if isinstance(data, Sequence):
            data = await self._check_jsons(data)
            data = [await self._populate_id(row, project_id) for row in data]
            logger.debug(data)
            if not data:
                logger.debug("no data after filtering")
                return
            async with cache_client() as client:
                fields: dict[FieldT, EncodableT] = {
                    const.redis_msgpack_field: msgpack.encode(data)
                }
                await client.xadd(const.logging_stream_key, fields)


class JSONBComparatorEnum(str, Enum):
    # default GIN
    has_key = "has_key"
    """jsonb ? text -> boolean"""
    has_any = "has_any"
    """jsonb ?| text[] -> boolean"""
    has_all = "has_all"
    """jsonb ?& text[] -> boolean"""

    # default GIN, GIN with jsonb_path_ops
    contained_by = "contained_by"
    """jsonb <@ jsonb -> boolean"""
    contains = "contains"
    """jsonb @> jsonb -> boolean"""
    path_exists = "path_exists"
    """jsonb @? jsonpath -> boolean"""
    path_match = "path_match"
    """jsonb @@ jsonpath -> boolean"""


class LogQueryService(service.SQLAlchemyAsyncRepositoryService[LogRecord]):
    class Repo(repository.SQLAlchemyAsyncRepository[LogRecord]):
        model_type = LogRecord

    repository_type = Repo

    async def query_jsonb(
        self,
        filters: Annotated[list[FilterTypes], Dependency(skip_validation=True)],
        project_id: int,
        comp: JSONBComparatorEnum,
        argument: str,
    ) -> tuple[list[LogRecord], int]:
        stmt = select(LogRecord)
        stmt = stmt.where(LogRecord.project_id == project_id)
        jsonb = LogRecord.__table__.c.content
        comper = JSONB.Comparator(jsonb)
        match comp:
            case JSONBComparatorEnum.has_key:
                stmt = stmt.where(comper.has_key(argument))
            case JSONBComparatorEnum.has_any:
                stmt = stmt.where(comper.has_any(func.string_to_array(argument, ",")))
            case JSONBComparatorEnum.has_all:
                stmt = stmt.where(comper.has_all(func.string_to_array(argument, ",")))
            case JSONBComparatorEnum.contained_by:
                stmt = stmt.where(comper.contained_by(func.jsonb(argument)))
            case JSONBComparatorEnum.contains:
                stmt = stmt.where(comper.contains(func.jsonb(argument)))
            case JSONBComparatorEnum.path_exists:
                stmt = stmt.where(comper.path_exists(func.jsonpath(argument)))
            case JSONBComparatorEnum.path_match:
                stmt = stmt.where(comper.path_match(func.jsonpath(argument)))
        for f in filters:
            stmt = f.append_to_statement(stmt, LogRecord)
        logger.info(stmt)
        repo = cast("repository.SQLAlchemyAsyncRepository", self.repository)
        repo = repository.SQLAlchemyAsyncQueryRepository(session=repo.session)
        rows, total = await repo.list_and_count(stmt)
        logger.info(rows)
        rows = cast("list[LogRecord]", rows)
        return rows, total
