from __future__ import annotations

import hashlib
import logging
from pathlib import Path

from advanced_alchemy.utils.fixtures import open_fixture_async
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError as DuplicateKeyError
from structlog import get_logger

from .cache import cache_client
from .config import const, sqlalchemy_config
from .models import Project, Token

logger = get_logger(module=__name__)


def unify_logging() -> None:
    all_logger_names = [
        *logging.root.manager.loggerDict.keys(),
    ]
    has_handler_logger_names = [
        "uvicorn.access",
        "uvicorn",
        "sqlalchemy.engine.Engine",
    ]

    for logger_name in all_logger_names + has_handler_logger_names:
        logger = logging.getLogger(logger_name)
        logger.handlers.clear()
        logger.propagate = True

    def patched_addHandler(*_args, **_kwargs) -> None:  # noqa: ANN002, N802
        return None

    for logger_name in has_handler_logger_names:
        logger = logging.getLogger(logger_name)
        logger.addHandler = patched_addHandler


async def seed_database() -> None:
    logger.info("Seeding database...")
    fixtures_path = Path(__file__).parent.parent.parent / "fixtures"
    filename_models = [
        ("project", Project),
    ]
    async with sqlalchemy_config.get_session() as db_session:
        for filename, Model in filename_models:  # noqa: N806
            try:
                logger.info(
                    "Attempting to load fixtures from %s/%s.json", fixtures_path, filename
                )
                data = await open_fixture_async(fixtures_path, filename)
                logger.info("Loaded %s items from fixture", len(data))
                db_session.add_all(Model(**item) for item in data)
                await db_session.commit()
            except DuplicateKeyError:
                logger.info("Row exists, ignored")
            finally:
                await db_session.rollback()


async def seed_redis_bf() -> None:
    logger.info("Seeding redis bloom filter...")
    key = const.token_bf_key
    async with cache_client() as client, sqlalchemy_config.get_session() as db_session:
        stmt = select(Token.short_hash)
        result = await db_session.scalars(stmt)
        await client.bf().insert(key=key, items=result.all())


def token_short_hash(plain_token: bytes) -> bytes:
    return hashlib.sha256(plain_token).digest()[: const.token_short_hash_length]


__all__ = ["seed_database", "unify_logging"]
