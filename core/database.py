from collections.abc import Iterator

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from core.config import settings


def build_engine(database_url: str) -> Engine:
    # Supabase may give "postgres://", which SQLAlchemy does not accept.
    if database_url.startswith("postgres://"):
        database_url = database_url.replace("postgres://", "postgresql://", 1)
    url = make_url(database_url)

    if url.get_backend_name() == "sqlite":
        return create_engine(url, connect_args={"check_same_thread": False, "timeout": 15})

    if url.host not in ("localhost", "127.0.0.1") and "sslmode" not in url.query:
        url = url.update_query_dict({"sslmode": "require"})
    return create_engine(
        url.set(drivername="postgresql+psycopg"),
        pool_pre_ping=True,  # replace connections the server has closed
        # Small, because Vercel may run several copies of the app at once.
        pool_size=2,
        max_overflow=6,
        # Supabase's transaction pooler does not support prepared statements.
        connect_args={"prepare_threshold": None},
    )


class Base(DeclarativeBase):
    pass


engine = build_engine(settings.database_url)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


def get_db() -> Iterator[Session]:
    with SessionLocal() as session:
        yield session
