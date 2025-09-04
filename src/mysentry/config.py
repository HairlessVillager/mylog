from __future__ import annotations

import logging
from typing import Any

import redis.asyncio as redis
import structlog
import structlog.dev as sldev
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

__all__ = [
    "const",
    "env_config",
    "password_backend",
    "redis_pool",
    "sqlalchemy_config",
    "struct_logging_config",
]

load_dotenv()


class ConstConfig(BaseSettings):
    token_length: int = Field(default=32)
    token_short_hash_length: int = Field(default=8)
    logging_rate_limit_pre_minute: int = Field(default=60000)
    log_query_rate_limit_pre_minute: int = Field(default=30)
    token_rate_limit_pre_minute: int = Field(default=3)
    http_token_header: str = Field(default="X-API-KEY")
    logging_stream_key: bytes = Field(default=b"logging")
    logging_batch_interval_ms: int = Field(default=1000)
    logging_batch_size: int = Field(default=10000)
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


def _debug_logging_config() -> StructLoggingConfig:
    def truncate_long_value(val: Any) -> str:  # noqa: ANN401
        use_str = isinstance(val, str) and not (
            set(val) & {" ", "\t", "=", "\r", "\n", '"', "'"}
        )
        s = val if use_str else repr(val)
        if len(s) < 100:  # noqa: PLR2004
            return s
        return s[:40] + "......" + s[-40:]

    def private_event_filter(
        _logger: logging.Logger, _name: str, event_dict: structlog.typing.EventDict
    ) -> structlog.typing.EventDict:
        return {k: v for k, v in event_dict.items() if not k.startswith("_")}

    def location_compositer(
        _logger: logging.Logger, _name: str, event_dict: structlog.typing.EventDict
    ) -> structlog.typing.EventDict:
        module = event_dict.pop("module", "???")
        lineno = event_dict.pop("lineno", "???")
        func_name = event_dict.pop("func_name", "???")
        location = f"{func_name}@{module}:{lineno}"
        event_dict["location"] = location
        return event_dict

    level_to_color = sldev.ConsoleRenderer.get_default_level_styles().items()
    level_to_color = {k: v + sldev.BRIGHT for k, v in level_to_color}
    columns = [
        sldev.Column(
            "",
            sldev.KeyValueColumnFormatter(
                key_style=sldev.CYAN,
                value_style=sldev.MAGENTA,
                reset_style=sldev.RESET_ALL,
                value_repr=truncate_long_value,
                width=0,
            ),
        ),
        sldev.Column(
            "timestamp",
            sldev.KeyValueColumnFormatter(
                key_style=None,
                value_style=sldev.DIM,
                reset_style=sldev.RESET_ALL,
                value_repr=str,
            ),
        ),
        sldev.Column(
            "level",
            sldev.LogLevelColumnFormatter(level_to_color, reset_style=sldev.RESET_ALL),
        ),
        sldev.Column(
            "event",
            sldev.KeyValueColumnFormatter(
                key_style=None,
                value_style=sldev.BRIGHT,
                reset_style=sldev.RESET_ALL,
                value_repr=str,
            ),
        ),
        sldev.Column(
            "location",
            sldev.KeyValueColumnFormatter(
                key_style=None,
                value_style=sldev.CYAN,
                reset_style=sldev.RESET_ALL,
                value_repr=str,
            ),
        ),
    ]
    return StructLoggingConfig(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.StackInfoRenderer(),
            sldev.set_exc_info,
            structlog.processors.TimeStamper(fmt="%Y-%m-%d %H:%M:%S", utc=False),
            structlog.processors.CallsiteParameterAdder(
                [
                    structlog.processors.CallsiteParameter.MODULE,
                    structlog.processors.CallsiteParameter.LINENO,
                    structlog.processors.CallsiteParameter.FUNC_NAME,
                ],
                additional_ignores=["config"],
            ),
            private_event_filter,
            location_compositer,
            sldev.ConsoleRenderer(columns=columns),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(logging.NOTSET),
        context_class=dict,  # pyright: ignore[reportArgumentType]
        logger_factory=structlog.PrintLoggerFactory(),
        cache_logger_on_first_use=False,
    )


def _prod_logging_config() -> StructLoggingConfig:
    return StructLoggingConfig(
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


struct_logging_config = _debug_logging_config() if env_config.debug else _prod_logging_config()
