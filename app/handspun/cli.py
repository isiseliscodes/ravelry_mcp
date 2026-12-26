"""Wiring of the import command."""

from collections.abc import Iterator
from contextlib import contextmanager
from zoneinfo import ZoneInfo

from app.config import Settings
from app.handspun.config import HandspunSettings
from app.handspun.database import (
    create_database_engine,
    create_session_factory,
    upgrade_database,
)
from app.handspun.importer import HandspunImporter
from app.handspun.repository import SqlAlchemyHandspunRepository
from app.handspun.service import HandspunService
from app.ravelry.client import HttpRavelryClient
from app.ravelry.fiber import RavelryFiberService
from app.ravelry.stash import RavelryStashService


@contextmanager
def open_importer(settings: Settings) -> Iterator[HandspunImporter]:
    """Build the importer on an up-to-date database and the real Ravelry API."""
    upgrade_database()
    engine = create_database_engine(HandspunSettings().handspun_database_url)
    service = HandspunService(
        SqlAlchemyHandspunRepository(create_session_factory(engine)),
        ZoneInfo(settings.ravelry_timezone),
    )
    username = settings.ravelry_username
    try:
        with HttpRavelryClient(
            settings.ravelry_access_key, settings.ravelry_personal_key
        ) as client:
            yield HandspunImporter(
                service,
                {
                    "fiber_stash_id": RavelryFiberService(client, username).get_fiber,
                    "stash_id": RavelryStashService(client, username).get_stash,
                },
            )
    finally:
        engine.dispose()
