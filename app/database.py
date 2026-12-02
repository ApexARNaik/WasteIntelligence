"""SQLAlchemy 2.x engine, SQLite pragmas, session factory, and initialization."""

from collections.abc import Generator
from datetime import datetime, timezone

from sqlalchemy import Engine, create_engine, event, select, text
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


def migrate_schema(target_engine: Engine) -> None:
    """Safely add Stage 5-7 columns and indexes to existing SQLite tables without data loss."""
    migrations: dict[str, list[tuple[str, str]]] = {
        "bins": [
            ("mq_type_confirmed", "BOOLEAN NOT NULL DEFAULT 0"),
        ],
        "telemetry": [
            ("is_synthetic", "BOOLEAN NOT NULL DEFAULT 0"),
            ("data_provenance", "VARCHAR(16) NOT NULL DEFAULT 'unknown'"),
            ("mq_type_confirmed", "BOOLEAN NOT NULL DEFAULT 0"),
            ("calibration_applied", "BOOLEAN NOT NULL DEFAULT 0"),
            ("calibration_mq_type", "VARCHAR(32)"),
            ("calibration_baseline_adc", "FLOAT"),
            ("gas_relative_percent", "FLOAT"),
            ("risk_level", "VARCHAR(16)"),
            ("priority_score", "FLOAT"),
        ],
    }

    with target_engine.begin() as conn:
        for table_name, columns in migrations.items():
            existing_cols = {
                row[1]
                for row in conn.execute(text(f"PRAGMA table_info({table_name});")).all()
            }
            if not existing_cols:
                continue
            for col_name, col_ddl in columns:
                if col_name not in existing_cols:
                    conn.execute(
                        text(f"ALTER TABLE {table_name} ADD COLUMN {col_name} {col_ddl};")
                    )

        conn.execute(
            text(
                "CREATE INDEX IF NOT EXISTS ix_telemetry_is_synthetic ON telemetry (is_synthetic);"
            )
        )
        conn.execute(
            text(
                "CREATE INDEX IF NOT EXISTS ix_telemetry_data_provenance ON telemetry (data_provenance);"
            )
        )
        conn.execute(
            text(
                "UPDATE telemetry SET data_provenance = 'synthetic' WHERE is_synthetic = 1 AND data_provenance = 'unknown';"
            )
        )
        conn.execute(
            text(
                "CREATE INDEX IF NOT EXISTS ix_telemetry_risk_level ON telemetry (risk_level);"
            )
        )


def init_db(engine: Engine, session_factory: sessionmaker[Session]) -> None:
    """Create all tables, apply additive migrations, and seed pre-registered physical bins."""
    import app.models  # noqa: F401  Ensure ORM models are registered on Base.metadata

    Base.metadata.create_all(bind=engine)
    if str(engine.url).startswith("sqlite"):
        migrate_schema(engine)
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
