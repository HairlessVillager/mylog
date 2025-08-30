from __future__ import annotations

from pathlib import Path

from advanced_alchemy.exceptions import DuplicateKeyError
from advanced_alchemy.utils.fixtures import open_fixture_async
from structlog import get_logger

from .config import sqlalchemy_config
from .models import Project
from .services import ProjectService

logger = get_logger(module=__name__)


async def seed_database() -> None:
    """Seed the database with fixture data."""
    logger.info("Seeding database...")

    fixtures_path = Path(__file__).parent.parent.parent / "fixtures"
    filename_model_repo_funcs = [
        ("project", Project, ProjectService.Repo, lambda x: x),
    ]
    async with sqlalchemy_config.get_session() as db_session:
        for filename, Model, Repo, func in filename_model_repo_funcs:  # noqa: N806
            repo = Repo(session=db_session)
            try:
                logger.info(
                    "Attempting to load fixtures from %s/%s.json", fixtures_path, filename
                )
                data = await open_fixture_async(fixtures_path, filename)
                logger.info("Loaded %s items from fixture", len(data))
                await repo.add_many([Model(**func(item)) for item in data])
                await db_session.commit()
            except DuplicateKeyError:
                logger.info("Row exists, ignored")
            finally:
                await db_session.rollback()
