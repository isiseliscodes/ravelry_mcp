"""Alembic environment for the local handspun database."""

from alembic import context
from sqlalchemy import Connection

from app.handspun.config import HandspunSettings
from app.handspun.database import create_database_engine
from app.handspun.models import Base


def _run(connection: Connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=Base.metadata,
        render_as_batch=True,  # SQLite cannot alter most columns in place
        transaction_per_migration=True,
        transactional_ddl=True,  # the engine puts schema changes in transactions
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations() -> None:
    """Use the connection given by the caller, or open the configured database."""
    connection = context.config.attributes.get("connection")
    if connection is not None:
        _run(connection)
        return
    engine = create_database_engine(HandspunSettings().handspun_database_url)
    with engine.connect() as new_connection:
        _run(new_connection)
    engine.dispose()


run_migrations()
