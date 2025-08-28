from __future__ import annotations

from datetime import datetime
from typing import Annotated
from uuid import UUID

from advanced_alchemy.extensions.litestar import (
    providers,
    service,
)
from advanced_alchemy.extensions.litestar.dto import SQLAlchemyDTO, SQLAlchemyDTOConfig
from advanced_alchemy.filters import FilterTypes
from litestar import Controller, Request, get, post
from litestar.datastructures import State
from litestar.params import Dependency
from pydantic import BaseModel

from .middlewares import AuthnProject, AuthnToken, LoggingAuthnMiddleware
from .models import LogRecord, Token
from .services import LogService, TokenService


class LogCreate(BaseModel):
    level: int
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


class LogController(Controller):
    dependencies = providers.create_service_dependencies(
        LogService, "log_service"
    ) | providers.create_filter_dependencies(
        {
            "pagination_type": "limit_offset",
            "pagination_size": 50,
            "sort_field": "timestamp",
            "sort_order": "desc",
        },
    )

    @post("/log", middleware=[LoggingAuthnMiddleware])
    async def log_create(
        self,
        request: Request[AuthnProject, AuthnToken, State],
        log_service: LogService,
        data: LogCreate,
    ) -> None:
        await log_service.create(data, request.user.project_id, auto_refresh=False)
        return None

    @post("/log/batch", middleware=[LoggingAuthnMiddleware])
    async def log_create_batch(
        self,
        request: Request[AuthnProject, AuthnToken, State],
        log_service: LogService,
        data: list[LogCreate],
    ) -> None:
        await log_service.create_many(data, request.user.project_id)
        return None

    @get("/log/{id:uuid}", return_dto=LogDetailsResult)
    async def log_get(self, log_service: LogService, id: UUID) -> None | LogRecord:
        db_obj = await log_service.get_one_or_none(id=id)
        if db_obj:
            return log_service.to_schema(db_obj)
        else:
            return None

    @get("/log", return_dto=LogDetailsResult)
    async def log_list(
        self,
        log_service: LogService,
        filters: Annotated[list[FilterTypes], Dependency(skip_validation=True)],
    ) -> service.OffsetPagination[LogRecord]:
        results, total = await log_service.list_and_count(*filters)
        return log_service.to_schema(data=results, total=total, filters=filters)


class TokenController(Controller):
    dependencies = providers.create_service_dependencies(TokenService, "token_service")

    @post("/token")
    async def token_create(
        self,
        token_service: TokenService,
        data: TokenCreate,
    ) -> TokenCreateResult:
        token, _ = await token_service.create(data)
        return TokenCreateResult(token=token)

    @get("/token", return_dto=TokenListResultItem)
    async def token_list(
        self, token_service: TokenService, project_id: int
    ) -> service.OffsetPagination[Token]:
        db_objs = await token_service.list(project_id=project_id)
        return token_service.to_schema(db_objs)
