from __future__ import annotations

from datetime import datetime  # noqa: TC003
from typing import TYPE_CHECKING, Annotated
from uuid import UUID  # noqa: TC003

from advanced_alchemy.extensions.litestar import (
    providers,
    service,
)
from advanced_alchemy.extensions.litestar.dto import SQLAlchemyDTO, SQLAlchemyDTOConfig
from litestar import Controller, Request, get, post
from litestar.exceptions import TooManyRequestsException, ValidationException
from litestar.params import Dependency
from pydantic import BaseModel
from structlog import get_logger

from .cache import cache_client
from .config import const
from .middlewares import AuthnProject, AuthnToken, LoggingAuthnMiddleware
from .models import LogRecord, Token
from .services import JSONBComparatorEnum, LogQueryService, LogService, TokenService

if TYPE_CHECKING:
    from advanced_alchemy.filters import FilterTypes
    from litestar.datastructures import State

logger = get_logger()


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


class LogQueryController(Controller):
    path = "/log/query"
    dependencies = (
        providers.create_service_dependencies(LogService, "log_service")
        | providers.create_service_dependencies(LogQueryService, "log_query_service")
        | providers.create_filter_dependencies(
            {
                "pagination_type": "limit_offset",
                "pagination_size": 100,
                "sort_field": "timestamp",
                "sort_order": "desc",
            },
        )
    )
    return_dto = LogDetailsResult

    @get("{id:uuid}")
    async def log_get(self, log_service: LogService, id: UUID) -> None | LogRecord:
        db_obj = await log_service.get_one_or_none(id=id)
        if db_obj:
            return log_service.to_schema(db_obj)
        return None

    @get()
    async def log_list(
        self,
        log_query_service: LogQueryService,
        project_id: int,
        filters: Annotated[list[FilterTypes], Dependency(skip_validation=True)],
        comp: JSONBComparatorEnum | None = None,
        argument: str | None = None,
    ) -> service.OffsetPagination[LogRecord]:
        if comp is None and argument is None:
            logger.debug("normal query")
            data, total = await log_query_service.list_and_count(*filters)
            return log_query_service.to_schema(data=data, total=total, filters=filters)
        if comp and argument:
            logger.debug("complex query")
            data, total = await log_query_service.query_jsonb(
                project_id=project_id, filters=filters, comp=comp, argument=argument
            )
            return log_query_service.to_schema(data=data, total=total, filters=filters)
        msg = "both 'comp' and 'argument' should be present or not present at the same time"
        raise ValidationException(msg)


class LoggingController(Controller):
    path = "/log"
    dependencies = providers.create_service_dependencies(LogService, "log_service")
    middleware = [LoggingAuthnMiddleware]

    def get_rate_limit_key(self, project_id: int) -> str:
        return f"ratelimit:logging:{project_id}"

    async def rate_limit_guard(self, project_id: int, amount: int) -> None:
        key = self.get_rate_limit_key(project_id)
        async with cache_client() as client:
            count = await client.get(key)
            logger.debug("rate count of %s: %s", key, count)
            if count is None:
                await client.set(key, amount, ex=60)
                return
            if int(count) + amount >= const.logging_rate_limit_pre_minute:
                raise TooManyRequestsException
            await client.incr(key, amount)
            return

    @post(status_code=204)
    async def log_create(
        self,
        request: Request[AuthnProject, AuthnToken, State],
        log_service: LogService,
        data: LogCreate,
    ) -> None:
        await self.rate_limit_guard(request.user.project_id, 1)
        await log_service.create_in_queue(data, request.user.project_id)

    @post("/batch", status_code=204)
    async def log_create_batch(
        self,
        request: Request[AuthnProject, AuthnToken, State],
        log_service: LogService,
        data: list[LogCreate],
    ) -> None:
        await self.rate_limit_guard(request.user.project_id, len(data))
        await log_service.create_many_in_queue(data, request.user.project_id)


class TokenController(Controller):
    path = "/token"
    dependencies = providers.create_service_dependencies(TokenService, "token_service")

    @post()
    async def token_create(
        self,
        token_service: TokenService,
        data: TokenCreate,
    ) -> TokenCreateResult:
        token, _ = await token_service.create_with_plain(data)
        return TokenCreateResult(token=token)

    @get(return_dto=TokenListResultItem)
    async def token_list(
        self, token_service: TokenService, project_id: int
    ) -> service.OffsetPagination[Token]:
        db_objs = await token_service.list(project_id=project_id)
        return token_service.to_schema(db_objs)
