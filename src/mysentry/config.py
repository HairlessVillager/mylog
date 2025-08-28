from __future__ import annotations

import redis.asyncio as redis
from advanced_alchemy.extensions.litestar import (
    AsyncSessionConfig,
    EngineConfig,
    SQLAlchemyAsyncConfig,
)
from advanced_alchemy.types.password_hash.pwdlib import PwdlibHasher
from pwdlib.hashers.argon2 import Argon2Hasher as PwdlibArgon2Hasher
from pydantic_settings import BaseSettings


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
redis_pool = redis.ConnectionPool.from_url(env_config.cache_url)
password_backend = PwdlibHasher(hasher=PwdlibArgon2Hasher())
