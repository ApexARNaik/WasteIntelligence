"""Shared pytest fixtures using an isolated temporary SQLite database."""

from collections.abc import Generator
from pathlib import Path

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings, get_settings
from app.database import create_db_engine, create_session_factory, get_db, init_db
from app.main import create_app


@pytest.fixture()
def test_settings(tmp_path: Path) -> Settings:
    """Return isolated settings with MQTT disabled and a temporary SQLite file."""
    db_file = tmp_path / "test_waste.db"
    return Settings(
        app_env="testing",
        database_url=f"sqlite:///{db_file.as_posix()}",
        mqtt_enabled=False,
        bin_offline_timeout_seconds=35,
        overview_fill_threshold_percent=80.0,
        duplicate_window_seconds=300,
        max_query_limit=500,
    )


@pytest.fixture()
def db_engine(test_settings: Settings) -> Generator[Engine, None, None]:
    """Create and dispose an isolated SQLite engine for each test."""
    eng = create_db_engine(test_settings.database_url)
    sf = create_session_factory(eng)
    init_db(eng, sf)
    try:
        yield eng
    finally:
        eng.dispose()


@pytest.fixture()
def session_factory(db_engine: Engine) -> sessionmaker[Session]:
    """Return a sessionmaker bound to the isolated test engine."""
    return create_session_factory(db_engine)


@pytest.fixture()
def db_session(session_factory: sessionmaker[Session]) -> Generator[Session, None, None]:
    """Provide an isolated SQLAlchemy session for unit tests."""
    with session_factory() as session:
        yield session


@pytest.fixture()
def client(
    test_settings: Settings,
    db_engine: Engine,
    session_factory: sessionmaker[Session],
) -> Generator[TestClient, None, None]:
    """Provide a FastAPI TestClient wired to the isolated test database."""
    app = create_app(
        settings_override=test_settings,
        engine_override=db_engine,
        session_factory_override=session_factory,
    )

    def _override_get_db() -> Generator[Session, None, None]:
        with session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[get_settings] = lambda: test_settings

    with TestClient(app) as test_client:
        yield test_client
