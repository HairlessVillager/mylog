from __future__ import annotations

from typing import TYPE_CHECKING

from litestar.exceptions import NotAuthorizedException
from litestar.middleware import (
    AbstractAuthenticationMiddleware,
    AuthenticationResult,
)

from .config import const, sqlalchemy_config
from .dto import BaseStruct
from .services import TokenService

if TYPE_CHECKING:
    from litestar.connection import ASGIConnection


class AuthnToken(BaseStruct):
    plain_token: str


class AuthnProject(BaseStruct):
    project_id: int


class LoggingAuthnMiddleware(AbstractAuthenticationMiddleware):
    async def authenticate_request(self, connection: ASGIConnection) -> AuthenticationResult:
        plain_token = connection.headers.get(const.http_token_header)
        if not plain_token:
            raise NotAuthorizedException
        token = AuthnToken(plain_token=plain_token)
        token_service = TokenService(
            sqlalchemy_config.provide_session(connection.app.state, connection.scope)
        )
        project_id = await token_service.query_project_id(bytes.fromhex(token.plain_token))
        if not project_id:
            raise NotAuthorizedException
        project = AuthnProject(project_id=project_id)
        return AuthenticationResult(user=project, auth=token)
