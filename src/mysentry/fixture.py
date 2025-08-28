from __future__ import annotations

import logging
from pathlib import Path

from advanced_alchemy.exceptions import DuplicateKeyError
from advanced_alchemy.utils.fixtures import open_fixture_async

from .config import sqlalchemy_config
from .models import Project
from .services import ProjectService

fixtures_path = Path(__file__).parent.parent.parent / "fixtures"


async def seed_database():
    """Seed the database with fixture data."""
    print("Seeding database...")

    filename_model_repo_funcs = [
        ("project", Project, ProjectService.Repo, lambda x: x),
    ]
    async with sqlalchemy_config.get_session() as db_session:
        for filename, Model, Repo, func in filename_model_repo_funcs:
            repo = Repo(session=db_session)
            try:
                logging.info(f"Attempting to load fixtures from {fixtures_path}/{filename}.json")
                data = await open_fixture_async(fixtures_path, filename)
                logging.info(f"Loaded {len(data)} items from fixture")
                await repo.add_many([Model(**func(item)) for item in data])
                await db_session.commit()
            except DuplicateKeyError:
                logging.info(f"Row exists when loading fixture {fixtures_path}/{filename}.json")
            except FileNotFoundError:
                logging.error(f"Could not find fixture file at {fixtures_path}/{filename}.json")
                raise
            finally:
                await db_session.rollback()
