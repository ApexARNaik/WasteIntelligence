"""SQLAlchemy 2.x engine, SQLite pragmas, session factory, and initialization."""

from collections.abc import Generator
from datetime import datetime, timezone

from sqlalchemy import Engine, create_engine, event, select
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import Settings, get_settings


class Base(DeclarativeBase):
    """Declarative base for ORM models."""


def _configure_sqlite_connection(dbapi_connection, _connection_record) -> None:
    """Apply SQLite pragmas for concurrency, integrity, and durability."""
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA journal_mode=WAL;")
    cursor.execute("PRAGMA foreign_keys=ON;")
    cursor.execute("PRAGMA busy_timeout=5000;")
    cursor.execute("PRAGMA synchronous=NORMAL;")
    cursor.close()


def create_db_engine(database_url: str | None = None) -> Engine:
    """Create a configured SQLAlchemy engine for the target database URL."""
    url = database_url or get_settings().database_url
    connect_args: dict[str, object] = {}
    if url.startswith("sqlite"):
        connect_args["check_same_thread"] = False

    engine = create_engine(
        url,
        connect_args=connect_args,
        pool_pre_ping=True,
        future=True,
    )

    if url.startswith("sqlite"):
        event.listen(engine, "connect", _configure_sqlite_connection)

    return engine


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    """Create a thread-safe sessionmaker bound to the given engine."""
    return sessionmaker(
        bind=engine,
        autoflush=False,
        autocommit=False,
        expire_on_commit=False,
        class_=Session,
    )


def seed_default_bins(session: Session) -> None:
    """Pre-register physical bins BIN_01 and BIN_02 if missing."""
    from app.models import Bin

    now = datetime.now(timezone.utc)
    default_bins = [
        {
            "bin_id": "BIN_01",
            "name": "Physical Bin 01",
            "location": None,
            "is_physical": True,
        },
        {
            "bin_id": "BIN_02",
            "name": "Physical Bin 02",
            "location": None,
            "is_physical": True,
        },
    ]

    existing_ids = set(
        session.scalars(
            select(Bin.bin_id).where(Bin.bin_id.in_([b["bin_id"] for b in default_bins]))
        ).all()
    )

    created = False
    for bin_data in default_bins:
        if bin_data["bin_id"] not in existing_ids:
            session.add(
                Bin(
                    bin_id=bin_data["bin_id"],
                    name=bin_data["name"],
                    location=bin_data["location"],
                    is_physical=bin_data["is_physical"],
                    created_at=now,
                    updated_at=now,
                )
            )
            created = True

    if created:
        session.commit()


def init_db(engine: Engine, session_factory: sessionmaker[Session]) -> None:
    """Create all tables and seed pre-registered physical bins."""
    import app.models  # noqa: F401  Ensure ORM models are registered on Base.metadata

    Base.metadata.create_all(bind=engine)
    with session_factory() as session:
        seed_default_bins(session)


_default_settings: Settings = get_settings()
engine: Engine = create_db_engine(_default_settings.database_url)
SessionLocal: sessionmaker[Session] = create_session_factory(engine)


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding an isolated SQLAlchemy session per request."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
