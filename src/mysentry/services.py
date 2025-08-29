from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone
from typing import Sequence

import structlog
from advanced_alchemy.extensions.litestar import (
    repository,
    service,
)
from advanced_alchemy.service.typing import BulkModelDictT, ModelDictT, schema_dump
from litestar.exceptions import TooManyRequestsException

from .cache import cache_client
from .config import password_backend
from .const import LOGGING_RATE_LIMIE_PER_MINUTE, TOKEN_LENGTH, TOKEN_PREFIX
from .models import LogRecord, Project, Token

logger = structlog.get_logger()


class ProjectService(service.SQLAlchemyAsyncRepositoryService[Project]):
    class Repo(repository.SQLAlchemyAsyncRepository[Project]):
        model_type = Project

    repository_type = Repo


class TokenService(service.SQLAlchemyAsyncRepositoryService[Token]):
    class Repo(repository.SQLAlchemyAsyncRepository[Token]):
        model_type = Token

    repository_type = Repo

    def get_token_cache_key(self, plain_token: str) -> str:
        return f"cache:token:{plain_token}"

    async def create(
        self,
        data: ModelDictT[Token],
        **kwargs,
    ) -> tuple[str, Token]:
        plain_token_bs = secrets.token_bytes(TOKEN_LENGTH)
        hashed_token = password_backend.hash(plain_token_bs)
        plain_token = plain_token_bs.hex()
        data = schema_dump(data)
        data["hashed_token"] = hashed_token
        data["plain_token_prefix"] = plain_token[:TOKEN_PREFIX]
        if "duration_days" in data:
            now = datetime.now(timezone.utc)
            data["created_at"] = now
            data["expires_at"] = now + timedelta(days=data["duration_days"])
        db_obj = await super().create(data, **kwargs)
        return (plain_token, db_obj)

    async def query_project_id(self, plain_token: str) -> int | None:
        key = self.get_token_cache_key(plain_token)
        async with cache_client() as client:
            if project_id := await client.get(key):
                logger.debug("cache hit", method="query_project_id")
                return int(project_id)
            else:
                logger.debug("cache miss", method="query_project_id")
                project_id = await self._query_project_id(plain_token)
                if project_id:
                    await client.set(key, project_id, ex=3600)
                else:
                    await client.set(key, 0, ex=5)
                return project_id

    async def _query_project_id(self, plain_token: str) -> int | None:
        now = datetime.now(tz=timezone.utc)
        db_objs = await super().list(plain_token_prefix=plain_token[:TOKEN_PREFIX])
        plain_token_bs = bytes.fromhex(plain_token)
        for db_obj in db_objs:
            if db_obj.expires_at <= now:
                continue
            if password_backend.verify(plain_token_bs, db_obj.hashed_token):
                return db_obj.project_id
        return None


class LogService(service.SQLAlchemyAsyncRepositoryService[LogRecord]):
    class Repo(repository.SQLAlchemyAsyncRepository[LogRecord]):
        model_type = LogRecord

    repository_type = Repo

    def get_rate_limit_key(self, project_id: int) -> str:
        return f"ratelimit:logging:{project_id}"

    async def is_rate_limit(self, project_id: int, amount: int) -> bool:
        key = self.get_rate_limit_key(project_id)
        async with cache_client() as client:
            count = await client.get(key) + amount
            if count is not None:
                await client.set(key, amount, ex=60)
                return False
            elif count >= LOGGING_RATE_LIMIE_PER_MINUTE:
                return True
            else:
                await client.incr(key, amount)
                return False

    async def create(self, data: ModelDictT[LogRecord], project_id: int, **kwargs) -> LogRecord:
        if self.is_rate_limit(project_id, 1):
            raise TooManyRequestsException()
        data = schema_dump(data)
        data["project_id"] = project_id
        return await super().create(data, **kwargs)

    async def create_many(
        self, data: BulkModelDictT[LogRecord], project_id: int, **kwargs
    ) -> Sequence[LogRecord]:
        if isinstance(data, Sequence):
            if self.is_rate_limit(project_id, len(data)):
                raise TooManyRequestsException()
            data = [schema_dump(d) | dict(project_id=project_id) for d in data]
        return await super().create_many(data, **kwargs)
