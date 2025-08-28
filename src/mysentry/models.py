from __future__ import annotations

from datetime import datetime, timezone
from textwrap import dedent

from advanced_alchemy import base, types
from advanced_alchemy.types import DateTimeUTC
from sqlalchemy import ForeignKey, SmallInteger, event, text
from sqlalchemy.orm import Mapped, mapped_column


class LogRecord(base.UUIDv7Base):
    __table_args__ = {
        "postgresql_partition_by": "HASH (id)",
    }

    level: Mapped[int] = mapped_column(SmallInteger)
    timestamp: Mapped[datetime] = mapped_column(index=True)
    content: Mapped[str] = mapped_column(types.JsonB)
    project_id: Mapped[int] = mapped_column(ForeignKey("project.id"), index=True)


@event.listens_for(LogRecord.metadata, "after_create")
def create_partitions(target, connection, **kw):
    """Create 16 hash partitions for the log_record table"""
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
    plain_token_prefix: Mapped[str]
    hashed_token: Mapped[str]
    name: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(
        DateTimeUTC(timezone=True), default=lambda: datetime.now(timezone.utc)
    )
    expires_at: Mapped[datetime] = mapped_column(DateTimeUTC(timezone=True))
