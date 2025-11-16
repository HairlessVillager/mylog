from typing import Self

from redis.asyncio import Redis
from redis.typing import KeyT

from .config import redis_pool


class CacheClient:
    def __init__(self) -> None:
        self.redis = Redis.from_pool(redis_pool)

    async def get_int(self, k: KeyT) -> int | None:
        v = await self.redis.get(k)
        if v is None:
            return v
        return int(v)

    async def get_bytes(self, k: KeyT) -> bytes | None:
        v = await self.redis.get(k)
        if v is None:
            return v
        return bytes(v)

    async def __aenter__(self) -> Self:
        await self.redis.initialize()
        return self

    async def __aexit__(self, exc_type, exc_value, traceback) -> None:  # noqa: ANN001
        await self.redis.aclose()
