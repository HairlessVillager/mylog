from redis.asyncio import Redis

from .config import redis_pool


def cache_client():
    return Redis.from_pool(redis_pool)
