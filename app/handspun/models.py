"""SQLAlchemy models for the local handspun database."""

from datetime import UTC, date, datetime

from sqlalchemy import JSON, CheckConstraint, Dialect, Index, String, Text, false
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy.types import DateTime, TypeDecorator

from app.handspun.constants import MAX_NAME_LENGTH


class UtcDateTime(TypeDecorator[datetime]):
    """Store aware datetimes in UTC; SQLite itself drops the timezone."""

    impl = DateTime
    cache_ok = True

    def process_bind_param(
        self, value: datetime | None, dialect: Dialect
    ) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            raise ValueError("Datetimes must be timezone-aware")
        return value.astimezone(UTC).replace(tzinfo=None)

    def process_result_value(
        self, value: datetime | None, dialect: Dialect
    ) -> datetime | None:
        return None if value is None else value.replace(tzinfo=UTC)


class Base(DeclarativeBase):
    """Base class for the add-on's tables."""


class HandspunProjectRow(Base):
    """A row of handspun_projects. Constraints repeat the service's rules."""

    __tablename__ = "handspun_projects"
    __table_args__ = (
        CheckConstraint("trim(name) <> ''", name="ck_handspun_name_not_blank"),
        CheckConstraint("project_status_id BETWEEN 1 AND 4", name="ck_handspun_status"),
        CheckConstraint("progress BETWEEN 0 AND 100", name="ck_handspun_progress"),
        CheckConstraint("completed >= started", name="ck_handspun_date_order"),
        CheckConstraint("grist > 0", name="ck_handspun_grist"),
        CheckConstraint("wpi > 0", name="ck_handspun_wpi"),
        CheckConstraint("plies > 0", name="ck_handspun_plies"),
        CheckConstraint("twist_direction IN ('S', 'Z')", name="ck_handspun_twist"),
        CheckConstraint("fiber_stash_id > 0", name="ck_handspun_fiber_stash_id"),
        CheckConstraint("stash_id > 0", name="ck_handspun_stash_id"),
        Index("ix_handspun_projects_username_id", "username", "id"),
        Index(
            "ix_handspun_projects_username_permalink",
            "username",
            "permalink",
            unique=True,
        ),
        Index(
            "ix_handspun_projects_username_ravelry_id",
            "username",
            "ravelry_id",
            unique=True,
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(255, collation="NOCASE"))
    name: Mapped[str] = mapped_column(String(MAX_NAME_LENGTH))
    project_status_id: Mapped[int]
    progress: Mapped[int]
    started: Mapped[date | None]
    completed: Mapped[date | None]
    notes: Mapped[str | None] = mapped_column(Text)
    grist: Mapped[float | None]
    wpi: Mapped[int | None]
    twist_direction: Mapped[str | None] = mapped_column(String(1))
    plies: Mapped[int | None]
    tools: Mapped[list[str]] = mapped_column(JSON)
    skein_names: Mapped[list[str]] = mapped_column(JSON)
    fiber_stash_id: Mapped[int | None]
    stash_id: Mapped[int | None]
    permalink: Mapped[str | None] = mapped_column(String(255))
    ravelry_id: Mapped[int | None]
    synchronized: Mapped[bool] = mapped_column(server_default=false())
    created_at: Mapped[datetime] = mapped_column(UtcDateTime)
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime)
