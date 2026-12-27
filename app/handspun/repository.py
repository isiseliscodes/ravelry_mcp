"""Persistence of handspun projects behind a small interface."""

from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import fields
from typing import Any, Protocol

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.handspun.constants import MAX_INTEGER
from app.handspun.domain import HandspunPage, HandspunProject
from app.handspun.errors import HandspunNotFound, HandspunValidationError
from app.handspun.models import HandspunProjectRow

DecideChanges = Callable[[HandspunProject], Mapping[str, Any]]
_FIELD_NAMES = tuple(field.name for field in fields(HandspunProject))


class HandspunRepository(Protocol):
    """What the service needs from storage."""

    def add(self, values: Mapping[str, Any]) -> HandspunProject: ...

    def add_all(self, projects: Sequence[Mapping[str, Any]]) -> None: ...

    def list_permalinks(self, username: str) -> set[str]: ...

    def get(self, username: str, project_id: int) -> HandspunProject: ...

    def list(self, username: str, *, page: int, page_size: int) -> HandspunPage: ...

    def update(
        self, username: str, project_id: int, decide: DecideChanges
    ) -> HandspunProject: ...


class SqlAlchemyHandspunRepository:
    """Store projects with SQLAlchemy, one session and transaction per call."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def add(self, values: Mapping[str, Any]) -> HandspunProject:
        """Insert a project and return it with its new ID."""
        with _explain_conflicts(), self._sessions.begin() as session:
            row = HandspunProjectRow(**values)
            session.add(row)
            session.flush()
            return _to_domain(row)

    def add_all(self, projects: Sequence[Mapping[str, Any]]) -> None:
        """Insert every project, in order, or none of them."""
        with self._sessions.begin() as session:
            session.add_all([HandspunProjectRow(**values) for values in projects])

    def list_permalinks(self, username: str) -> set[str]:
        """Return the permalinks of the user's imported projects."""
        with self._sessions() as session:
            return set(
                session.scalars(
                    select(HandspunProjectRow.permalink).where(
                        HandspunProjectRow.username == username,
                        HandspunProjectRow.permalink.is_not(None),
                    )
                )
            )

    def get(self, username: str, project_id: int) -> HandspunProject:
        """Return one project of the user, or raise HandspunNotFound."""
        with self._sessions() as session:
            return _to_domain(_find(session, username, project_id))

    def list(self, username: str, *, page: int, page_size: int) -> HandspunPage:
        """Return one page of the user's projects, newest first."""
        owned = HandspunProjectRow.username == username
        with self._sessions() as session:
            rows = session.scalars(
                select(HandspunProjectRow)
                .where(owned)
                .order_by(HandspunProjectRow.id.desc())
                .limit(page_size)
                .offset((page - 1) * page_size)
            ).all()
            total = session.scalar(
                select(func.count()).select_from(HandspunProjectRow).where(owned)
            )
            return HandspunPage([_to_domain(row) for row in rows], total or 0)

    def update(
        self, username: str, project_id: int, decide: DecideChanges
    ) -> HandspunProject:
        """Save the columns that decide returns for the stored project.

        Reading, deciding and writing happen in one transaction, and an error
        raised by decide leaves the project unchanged.
        """
        with _explain_conflicts(), self._sessions.begin() as session:
            row = _find(session, username, project_id)
            for column, value in decide(_to_domain(row)).items():
                setattr(row, column, value)
            session.flush()
            return _to_domain(row)


@contextmanager
def _explain_conflicts() -> Iterator[None]:
    try:
        yield
    except IntegrityError as exc:
        if "handspun_projects.ravelry_id" not in str(exc.orig):
            raise
        raise HandspunValidationError(
            "Another project already has that ravelry_id."
        ) from exc


def _find(session: Session, username: str, project_id: int) -> HandspunProjectRow:
    if not 0 < project_id <= MAX_INTEGER:
        raise HandspunNotFound(f"No handspun project {project_id} for this user.")
    row = session.scalar(
        select(HandspunProjectRow).where(
            HandspunProjectRow.username == username,
            HandspunProjectRow.id == project_id,
        )
    )
    if row is None:
        raise HandspunNotFound(f"No handspun project {project_id} for this user.")
    return row


def _to_domain(row: HandspunProjectRow) -> HandspunProject:
    return HandspunProject(**{name: getattr(row, name) for name in _FIELD_NAMES})
