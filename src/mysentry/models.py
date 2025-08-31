from __future__ import annotations

from datetime import UTC, datetime
from textwrap import dedent

from advanced_alchemy import base
from advanced_alchemy.types import DateTimeUTC
from sqlalchemy import Connection, ForeignKey, Index, MetaData, event, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column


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
