"""Tables of the import journal."""

from datetime import date, datetime
from enum import StrEnum

from sqlalchemy import DateTime, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from marketplace_analytics.core.orm import Base


class OperationStatus(StrEnum):
    """What happened to a received operation."""

    APPLIED = "applied"
    REJECTED = "rejected"


class RunStatus(StrEnum):
    """How an import ended."""

    OK = "ok"
    ATTENTION = "attention"
    FAILED = "failed"


class SyncRun(Base):
    """One import from one marketplace, with the numbers that prove its completeness."""

    __tablename__ = "sync_runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    marketplace_code: Mapped[str] = mapped_column(ForeignKey("marketplaces.code"))
    started_at: Mapped[datetime] = mapped_column(DateTime)
    date_from: Mapped[date]
    date_to: Mapped[date]
    status: Mapped[str] = mapped_column(String(20))
    received: Mapped[int] = mapped_column(default=0)
    created: Mapped[int] = mapped_column(default=0)
    updated: Mapped[int] = mapped_column(default=0)
    unchanged: Mapped[int] = mapped_column(default=0)
    rejected: Mapped[int] = mapped_column(default=0)
    message: Mapped[str] = mapped_column(Text, default="")


class RawOperation(Base):
    """An operation exactly as the marketplace sent it.

    A changed operation is added as the next version and never overwrites the previous one, so it is always possible
    to see what the marketplace reported before.
    """

    __tablename__ = "raw_operations"
    __table_args__ = (UniqueConstraint("marketplace_code", "external_id", "version"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    sync_run_id: Mapped[int] = mapped_column(ForeignKey("sync_runs.id"))
    marketplace_code: Mapped[str] = mapped_column(ForeignKey("marketplaces.code"))
    external_id: Mapped[str] = mapped_column(String(100))
    version: Mapped[int]
    payload_hash: Mapped[str] = mapped_column(String(64))
    payload: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20))
    error: Mapped[str | None] = mapped_column(Text)
    received_at: Mapped[datetime] = mapped_column(DateTime)
