from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone
from pathlib import Path
from textwrap import dedent
from typing import Annotated, Any
from uuid import UUID

import msgspec
from advanced_alchemy import base, types
from advanced_alchemy.exceptions import DuplicateKeyError
from advanced_alchemy.extensions.litestar import (
    AsyncSessionConfig,
    EngineConfig,
    SQLAlchemyAsyncConfig,
    SQLAlchemyPlugin,
    providers,
    repository,
    service,
)
from advanced_alchemy.extensions.litestar.dto import SQLAlchemyDTO, SQLAlchemyDTOConfig
from advanced_alchemy.filters import FilterTypes
from advanced_alchemy.service.typing import ModelDictT, schema_dump
from advanced_alchemy.types import DateTimeUTC
from advanced_alchemy.types.password_hash.pwdlib import PwdlibHasher
from advanced_alchemy.utils.fixtures import open_fixture_async
from litestar import Controller, Litestar, Request, get, post
from litestar.connection import ASGIConnection
from litestar.datastructures import State
from litestar.exceptions import NotAuthorizedException
from litestar.logging.config import LoggingConfig
from litestar.middleware import (
    AbstractAuthenticationMiddleware,
    AuthenticationResult,
)
from litestar.openapi.config import OpenAPIConfig
from litestar.openapi.plugins import ScalarRenderPlugin
from litestar.params import Dependency
from pwdlib.hashers.argon2 import Argon2Hasher as PwdlibArgon2Hasher
from pydantic import BaseModel
from pydantic_settings import BaseSettings
from sqlalchemy import ForeignKey, SmallInteger, event, text
from sqlalchemy.orm import Mapped, mapped_column

# ----------------------------------
# region const.py
# ----------------------------------
HTTP_HEADER_TOKEN = "Token"
TOKEN_LENGTH = 32
TOKEN_PREFIX = 8


# ----------------------------------
# region config.py
# ----------------------------------
class EnvConfig(BaseSettings):
    jwt_secret: str
    database_url: str
    cache_url: str
    mq_url: str
    version: str


env_config = EnvConfig()  # type: ignore
sqlalchemy_config = SQLAlchemyAsyncConfig(
    connection_string=env_config.database_url,
    before_send_handler="autocommit",
    session_config=AsyncSessionConfig(expire_on_commit=False),
    create_all=True,
    engine_config=EngineConfig(echo=True),
)
password_backend = PwdlibHasher(hasher=PwdlibArgon2Hasher())


# ----------------------------------
# region models.py
# ----------------------------------
class LogRecord(base.UUIDv7Base):
    __table_args__ = {
        "postgresql_partition_by": "HASH (id)",
    }

    level: Mapped[int] = mapped_column(SmallInteger)
    timestamp: Mapped[datetime] = mapped_column(index=True)
    content: Mapped[str] = mapped_column(types.JsonB)
    project_id: Mapped[int] = mapped_column(ForeignKey("project.id"), index=True)


@event.listens_for(LogRecord.metadata, "after_create")
def create_partitions(target, connection, **kw):
    """Create 16 hash partitions for the log_record table"""
    for i in range(16):
        partition_sql = dedent(f"""\
            CREATE TABLE IF NOT EXISTS log_record_p{i:02d}
            PARTITION OF log_record
            FOR VALUES WITH (MODULUS 16, REMAINDER {i})
        """)
        connection.execute(text(partition_sql))


class Project(base.BigIntBase):
    name: Mapped[str]


class Token(base.BigIntBase):
    project_id: Mapped[int] = mapped_column(ForeignKey("project.id"))
    plain_token_prefix: Mapped[str]
    hashed_token: Mapped[str]
    name: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(
        DateTimeUTC(timezone=True), default=lambda: datetime.now(timezone.utc)
    )
    expires_at: Mapped[datetime] = mapped_column(DateTimeUTC(timezone=True))


# ----------------------------------
# region dto.py
# ----------------------------------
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


# ----------------------------------
# region middlewares.py
# ----------------------------------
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


# ----------------------------------
# region services.py
# ----------------------------------
class ProjectService(service.SQLAlchemyAsyncRepositoryService[Project]):
    class Repo(repository.SQLAlchemyAsyncRepository[Project]):
        model_type = Project

    repository_type = Repo


class TokenService(service.SQLAlchemyAsyncRepositoryService[Token]):
    class Repo(repository.SQLAlchemyAsyncRepository[Token]):
        model_type = Token

    repository_type = Repo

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

    async def create(self, data: ModelDictT[LogRecord], project_id: int, **kwargs) -> LogRecord:
        data = schema_dump(data)
        data["project_id"] = project_id
        return await super().create(data, **kwargs)


# ----------------------------------
# region controllers.py
# ----------------------------------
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
        await log_service.create(data, request.user.project_id)
        return None

    @post("/log/batch")
    async def log_create_batch(self, log_service: LogService, data: list[LogCreate]) -> None:
        await log_service.create_many(data)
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


# ----------------------------------
# region fixture.py
# ----------------------------------
fixtures_path = Path(__file__).parent / "fixtures"


async def seed_database():
    """Seed the database with fixture data."""
    print("Seeding database...")

    filename_model_repo_funcs = [
        ("project", Project, ProjectService.Repo, lambda x: x),
        (
            *("token", Token, TokenService.Repo),
            lambda x: x
            | {
                "created_at": datetime.fromisoformat(x["created_at"]),
                "expires_at": datetime.fromisoformat(x["expires_at"]),
            },
        ),
    ]
    async with sqlalchemy_config.get_session() as db_session:
        for filename, Model, Repo, func in filename_model_repo_funcs:
            repo = Repo(session=db_session)
            try:
                print(f"Attempting to load fixtures from {fixtures_path}/{filename}.json")
                data = await open_fixture_async(fixtures_path, filename)
                print(f"Loaded {len(data)} items from fixture")
                await repo.add_many([Model(**func(item)) for item in data])
                await db_session.commit()
            except DuplicateKeyError:
                print(f"Row exists when loading fixture {fixtures_path}/{filename}.json")
            except FileNotFoundError:
                print(f"Could not find fixture file at {fixtures_path}/{filename}.json")
                raise
            finally:
                await db_session.rollback()


# ----------------------------------
# region app.py
# ----------------------------------
app = Litestar(
    [LogController, TokenController],
    on_startup=[seed_database],
    plugins=[SQLAlchemyPlugin(config=sqlalchemy_config)],
    logging_config=LoggingConfig(configure_root_logger=False),
    openapi_config=OpenAPIConfig(
        title="OpenAPI",
        version="latest",
        # components=[oauth2_project_auth.openapi_components],
        # security=[oauth2_project_auth.security_requirement],
        use_handler_docstrings=True,
        render_plugins=[ScalarRenderPlugin(version="latest")],
    ),
)
