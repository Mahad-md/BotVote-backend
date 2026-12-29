"""Prepares the database. Runs at every start and changes only what is missing."""

from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

import models  # noqa: F401  (registers the tables)
from core.config import settings
from core.database import Base
from seed import add_starter_polls
from services.bot_service import replace_fake_votes

LOCK_ID = 7_268_683  # any fixed number


def prepare(engine: Engine) -> None:
    with engine.begin() as connection:
        postgres = connection.dialect.name == "postgresql"
        if postgres:
            # Copies of the app that start together take turns.
            connection.execute(text("select pg_advisory_xact_lock(:id)"), {"id": LOCK_ID})
        Base.metadata.create_all(connection)
        if postgres:
            _close_public_api(connection)
        with Session(bind=connection) as db:
            if settings.seed_polls:
                add_starter_polls(db)
            replace_fake_votes(db)
            db.flush()


def _close_public_api(connection) -> None:
    """Supabase publishes tables without row level security through its own API.

    With it on and no policies, that API returns nothing. This app connects as the
    tables' owner, so it is not affected.
    """
    open_tables = connection.scalars(
        text(
            "select relname from pg_class where relnamespace = 'public'::regnamespace"
            " and relkind = 'r' and not relrowsecurity and relname = any(:names)"
        ),
        {"names": list(Base.metadata.tables)},
    ).all()
    for name in open_tables:
        connection.execute(text(f'alter table public."{name}" enable row level security'))
