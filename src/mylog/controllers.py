from __future__ import annotations

from datetime import datetime  # noqa: TC003
from random import randint
from typing import TYPE_CHECKING
from uuid import UUID  # noqa: TC003

from advanced_alchemy.extensions.litestar import (
    providers,
    service,
)
from advanced_alchemy.extensions.litestar.dto import SQLAlchemyDTO, SQLAlchemyDTOConfig
from litestar import Controller, Request, get, post
from litestar.di import Provide
from litestar.exceptions import NotFoundException, TooManyRequestsException
from pydantic import BaseModel
from structlog import get_logger

from .cache import CacheClient
from .config import const
from .deps import (
    JSONBFilter,
    provide_jsonb_filter,
    provide_pagination_filter,
    provide_timestamp_filter,
)
from .middlewares import AuthnProject, AuthnToken, LoggingAuthnMiddleware
from .models import LogRecord, Token
from .services import LogQueryService, LogService, TokenService

if TYPE_CHECKING:
    from advanced_alchemy.filters import BeforeAfter, LimitOffset
    from litestar.datastructures import State

logger = get_logger()


class RateLimitMixin:
    def get_rate_limit_key(self, operation: str, project_id: int) -> str:
        return f"ratelimit:{operation}:{project_id}"

    async def rate_limit_guard(
        self,
        operation: str,
        project_id: int,
        amount: int = 1,
        *,
        rate_limit: int,
        expire_time: int | tuple[int, int],
    ) -> None:
        key = self.get_rate_limit_key(operation, project_id)
        async with CacheClient() as client:
            count = await client.get_int(key)
            logger.debug("rate count of %s: %s", key, count)
            if count is None:
                if isinstance(expire_time, tuple):
                    ex = randint(expire_time[0], expire_time[1])  # noqa: S311
                else:
                    ex = expire_time
                await client.redis.set(key, amount, ex=ex)
                return
            if int(count) + amount >= rate_limit:
                raise TooManyRequestsException
            await client.redis.incr(key, amount)
            return


class LogCreate(BaseModel):
    timestamp: datetime
    content: str


class LogDetailsResult(SQLAlchemyDTO[LogRecord]):
    config = SQLAlchemyDTOConfig(exclude={"project_id"})


class TokenCreate(BaseModel):
    project_id: int
    name: str
    duration_days: int


class TokenCreateResult(BaseModel):
    token: str


class TokenListResultItem(SQLAlchemyDTO[Token]):
    config = SQLAlchemyDTOConfig(include={"id", "name", "created_at", "expires_at"})


class LogQueryController(RateLimitMixin, Controller):
    path = "/log/query"
    dependencies = (
        providers.create_service_dependencies(LogService, "log_service")
        | providers.create_service_dependencies(LogQueryService, "log_query_service")
        | {
            "pagination_filter": Provide(provide_pagination_filter),
            "timestamp_filter": Provide(provide_timestamp_filter),
            "content_filter": Provide(provide_jsonb_filter),
        }
    )
    return_dto = LogDetailsResult

    @get("{id:uuid}")
    async def log_get(self, log_service: LogService, id: UUID) -> LogRecord:
        db_obj = await log_service.get_one_or_none(id=id)
        if db_obj:
            return log_service.to_schema(db_obj)
        raise NotFoundException

    @get()
    async def log_list(
        self,
        log_query_service: LogQueryService,
        project_id: int,
        pagination_filter: LimitOffset,
        timestamp_filter: BeforeAfter,
        content_filter: JSONBFilter,
    ) -> service.OffsetPagination[LogRecord]:
        await self.rate_limit_guard(
            "logquery",
            project_id,
            rate_limit=const.log_query_rate_limit_pre_minute,
            expire_time=(45, 75),
        )
        filters = [pagination_filter, timestamp_filter, content_filter]
        logger.info(filters)
        data, total = await log_query_service.query_jsonb(project_id=project_id, filters=filters)
        return log_query_service.to_schema(data=data, total=total, filters=filters)


class LoggingController(RateLimitMixin, Controller):
    path = "/log"
    dependencies = providers.create_service_dependencies(LogService, "log_service")
    middleware = [LoggingAuthnMiddleware]

    @post(status_code=204)
    async def log_create(
        self,
        request: Request[AuthnProject, AuthnToken, State],
        log_service: LogService,
        data: LogCreate,
    ) -> None:
        await self.rate_limit_guard(
            "logging",
            request.user.project_id,
            amount=1,
            rate_limit=const.logging_rate_limit_pre_minute,
            expire_time=60,
        )
        await log_service.create_in_queue(data, request.user.project_id)

    @post("/batch", status_code=204)
    async def log_create_batch(
        self,
        request: Request[AuthnProject, AuthnToken, State],
        log_service: LogService,
        data: list[LogCreate],
    ) -> None:
        await self.rate_limit_guard(
            "logging",
            request.user.project_id,
            amount=len(data),
            rate_limit=const.logging_rate_limit_pre_minute,
            expire_time=60,
        )
        await log_service.create_many_in_queue(data, request.user.project_id)


class TokenController(RateLimitMixin, Controller):
    path = "/token"
    dependencies = providers.create_service_dependencies(TokenService, "token_service")

    @post()
    async def token_create(
        self,
        token_service: TokenService,
        data: TokenCreate,
    ) -> TokenCreateResult:
        await self.rate_limit_guard(
            "token",
            data.project_id,
            rate_limit=const.token_rate_limit_pre_minute,
            expire_time=60,
        )
        token, _ = await token_service.create_with_plain(data)
        return TokenCreateResult(token=token)

    @get(return_dto=TokenListResultItem)
    async def token_list(
        self, token_service: TokenService, project_id: int
    ) -> service.OffsetPagination[Token]:
        db_objs = await token_service.list(project_id=project_id)
        return token_service.to_schema(db_objs)
