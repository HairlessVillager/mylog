from __future__ import annotations

from typing import Any

import msgspec
from litestar.connection import ASGIConnection
from litestar.exceptions import NotAuthorizedException
from litestar.middleware import (
    AbstractAuthenticationMiddleware,
    AuthenticationResult,
)

from .config import sqlalchemy_config
from .const import HTTP_HEADER_TOKEN
from .services import TokenService


class BaseStruct(msgspec.Struct):
    def to_dict(self) -> dict[str, Any]:
        return {
            f: getattr(self, f)
            for f in self.__struct_fields__
            if getattr(self, f, None) != msgspec.UNSET
        }


class AuthnToken(BaseStruct):
    plain_token: str


class AuthnProject(BaseStruct):
    project_id: int


class LoggingAuthnMiddleware(AbstractAuthenticationMiddleware):
    async def authenticate_request(self, connection: ASGIConnection) -> AuthenticationResult:
        plain_token = connection.headers.get(HTTP_HEADER_TOKEN)
        if not plain_token:
            raise NotAuthorizedException()
        token = AuthnToken(plain_token=plain_token)
        token_service = TokenService(
            sqlalchemy_config.provide_session(connection.app.state, connection.scope)
        )
        project_id = await token_service.query_project_id(token.plain_token)
        if not project_id:
            raise NotAuthorizedException()
        project = AuthnProject(project_id=project_id)
        return AuthenticationResult(user=project, auth=token)
