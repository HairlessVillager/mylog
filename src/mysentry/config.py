from __future__ import annotations

import logging

import redis.asyncio as redis
import structlog
from advanced_alchemy.extensions.litestar import (
    AsyncSessionConfig,
    EngineConfig,
    SQLAlchemyAsyncConfig,
)
from advanced_alchemy.types.password_hash.pwdlib import PwdlibHasher
from dotenv import load_dotenv
from litestar.logging.config import StructLoggingConfig
from orjson import dumps as orjson_dumps
from pwdlib.hashers.argon2 import Argon2Hasher as PwdlibArgon2Hasher
from pydantic import Field
from pydantic_settings import BaseSettings

load_dotenv()


class ConstConfig(BaseSettings):
    token_length: int = Field(default=32)
    token_short_hash_length: int = Field(default=8)
    logging_rate_limit_pre_minute: int = Field(default=60000)
    http_token_header: str = Field(default="X-API-KEY")
    logging_stream_key: bytes = Field(default=b"logging")
    logging_batch_interval_ms: int = Field(default=1000)
    logging_batch_size: int = Field(default=30000)
    redis_msgpack_field: bytes = Field(default=b"c")
    token_bf_key: bytes = Field(default=b"tokenbf")


class EnvConfig(BaseSettings):
    debug: bool = Field()
    jwt_secret: str = Field()
    database_url: str = Field()
    cache_url: str = Field()
    mq_url: str = Field()
    version: str = Field()


env_config = EnvConfig()  # pyright: ignore[reportCallIssue]
const = ConstConfig()
sqlalchemy_config = SQLAlchemyAsyncConfig(
    connection_string=env_config.database_url,
    before_send_handler="autocommit",
    session_config=AsyncSessionConfig(expire_on_commit=False),
    create_all=True,
    engine_config=EngineConfig(echo=True),
)
redis_pool = redis.ConnectionPool.from_url(env_config.cache_url)
password_backend = PwdlibHasher(hasher=PwdlibArgon2Hasher())


if env_config.debug:
    struct_logging_config = StructLoggingConfig(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.StackInfoRenderer(),
            structlog.dev.set_exc_info,
            structlog.processors.TimeStamper(fmt="%Y-%m-%d %H:%M:%S", utc=False),
            structlog.processors.CallsiteParameterAdder(
                [
                    structlog.processors.CallsiteParameter.MODULE,
                    structlog.processors.CallsiteParameter.LINENO,
                    structlog.processors.CallsiteParameter.FUNC_NAME,
                ],
            ),
            structlog.dev.ConsoleRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(logging.NOTSET),
        context_class=dict,  # pyright: ignore[reportArgumentType]
        logger_factory=structlog.PrintLoggerFactory(),
        cache_logger_on_first_use=False,
    )
else:
    struct_logging_config = StructLoggingConfig(
        cache_logger_on_first_use=True,
        wrapper_class=structlog.make_filtering_bound_logger(logging.INFO),
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.format_exc_info,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            structlog.processors.JSONRenderer(serializer=orjson_dumps),
        ],
        logger_factory=structlog.BytesLoggerFactory(),
    )
