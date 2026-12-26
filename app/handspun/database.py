"""Database engine and session setup."""

from typing import Any

from sqlalchemy import Connection, Engine, create_engine, event
from sqlalchemy.orm import Session, sessionmaker


def create_database_engine(url: str) -> Engine:
    """Create the SQLite engine; the schema itself is managed by Alembic.

    Python's driver starts transactions late and leaves schema changes out of
    them, so it is switched off and SQLAlchemy opens every transaction itself.
    IMMEDIATE takes the write lock up front: a read followed by a write in one
    transaction can then never be based on data that somebody else has changed.
    """
    engine = create_engine(url)

    @event.listens_for(engine, "connect")
    def _disable_driver_transactions(dbapi_connection: Any, _record: Any) -> None:
        dbapi_connection.isolation_level = None

    @event.listens_for(engine, "begin")
    def _begin(connection: Connection) -> None:
        connection.exec_driver_sql("BEGIN IMMEDIATE")

    return engine


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    """Create sessions whose objects stay readable after commit."""
    return sessionmaker(engine, expire_on_commit=False)
