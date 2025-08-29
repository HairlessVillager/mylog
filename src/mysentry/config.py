from __future__ import annotations

import redis.asyncio as redis
from advanced_alchemy.extensions.litestar import (
    AsyncSessionConfig,
    EngineConfig,
    SQLAlchemyAsyncConfig,
)
from advanced_alchemy.types.password_hash.pwdlib import PwdlibHasher
from pwdlib.hashers.argon2 import Argon2Hasher as PwdlibArgon2Hasher
from pydantic import ConfigDict, Field
from pydantic_settings import BaseSettings


class ConstConfig(BaseSettings):
    token_length: int = Field(default=32)
    token_prefix: int = Field(default=8)
    logging_rate_limit_pre_minute: int = Field(default=60000)
    http_token_header: str = Field(default="X-API-KEY")
    logging_stream_key: bytes = Field(default=b"logging")
    logging_batch_interval_ms: int = Field(default=1000)
    logging_batch_size: int = Field(default=30000)
    redis_msgpack_field: bytes = Field(default=b"c")

    model_config = ConfigDict(extra="ignore")  # type: ignore


class EnvConfig(BaseSettings):
    jwt_secret: str = Field()
    database_url: str = Field()
    cache_url: str = Field()
    mq_url: str = Field()
    version: str = Field()
    const: ConstConfig = ConstConfig(_env_file=".env")  # type: ignore

    model_config = ConfigDict(extra="ignore")  # type: ignore


env_config = EnvConfig(_env_file=".env")  # type: ignore
const = env_config.const
sqlalchemy_config = SQLAlchemyAsyncConfig(
    connection_string=env_config.database_url,
    before_send_handler="autocommit",
    session_config=AsyncSessionConfig(expire_on_commit=False),
    create_all=True,
    engine_config=EngineConfig(echo=True),
)
redis_pool = redis.ConnectionPool.from_url(env_config.cache_url)
password_backend = PwdlibHasher(hasher=PwdlibArgon2Hasher())
