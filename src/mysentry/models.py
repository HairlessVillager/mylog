from __future__ import annotations

import time
from datetime import UTC, datetime
from textwrap import dedent
from typing import TYPE_CHECKING

from advanced_alchemy import base
from advanced_alchemy.types import DateTimeUTC
from sqlalchemy import (
    Connection,
    Engine,
    ExecutionContext,
    ForeignKey,
    Index,
    MetaData,
    event,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from structlog import get_logger

from .config import env_config

if TYPE_CHECKING:
    from sqlalchemy.connectors.asyncio import AsyncAdapt_dbapi_cursor

logger = get_logger()


class LogRecord(base.UUIDv7Base):
    timestamp: Mapped[datetime] = mapped_column(index=True)
    content: Mapped[str] = mapped_column(JSONB)
    project_id: Mapped[int] = mapped_column(ForeignKey("project.id"), index=True)

    __table_args__ = (
        Index("ix_log_record_content", content, postgresql_using="gin"),
        {
            "postgresql_partition_by": "HASH (id)",
        },
    )


@event.listens_for(LogRecord.metadata, "after_create")
def create_partitions(_target: MetaData, connection: Connection, **_kwargs) -> None:
    """Create 16 hash partitions for the log_record table."""
    for i in range(16):
        partition_sql = dedent(f"""\
            CREATE TABLE IF NOT EXISTS log_record_p{i:02d}
            PARTITION OF log_record
            FOR VALUES WITH (MODULUS 16, REMAINDER {i})
        """)
        connection.execute(text(partition_sql))


if env_config.debug:

    @event.listens_for(Engine, "before_cursor_execute")
    def before_cursor_execute(
        conn: Connection,
        _cursor: AsyncAdapt_dbapi_cursor,
        _statement: str,
        _parameters: tuple,
        _context: ExecutionContext,
        _executemany: bool,  # noqa: FBT001
    ) -> None:
        conn.info.setdefault("query_start_time", []).append(time.time())

    @event.listens_for(Engine, "after_cursor_execute")
    def after_cursor_execute(
        conn: Connection,
        _cursor: AsyncAdapt_dbapi_cursor,
        _statement: str,
        _parameters: tuple,
        _context: ExecutionContext,
        _executemany: bool,  # noqa: FBT001
    ) -> None:
        total = time.time() - conn.info["query_start_time"].pop(-1)
        logger.debug("cost %fs", total, sqlalchemy_cost=total)


class Project(base.BigIntBase):
    name: Mapped[str]


class Token(base.BigIntBase):
    project_id: Mapped[int] = mapped_column(ForeignKey("project.id"))
    short_hash: Mapped[bytes]
    hashed_token: Mapped[str]
    name: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(
        DateTimeUTC(timezone=True), default=lambda: datetime.now(UTC)
    )
    expires_at: Mapped[datetime] = mapped_column(DateTimeUTC(timezone=True))
