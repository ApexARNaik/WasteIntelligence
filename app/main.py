"""FastAPI application factory, lifespan management, and router registration."""

from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI
from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings, get_settings
from app.database import SessionLocal, engine, init_db
from app.mqtt_client import TelemetryMQTTClient
from app.routes import (
    alerts,
    bins,
    collection,
    fleet,
    health,
    intelligence,
    simulation,
    telemetry,
)
from app.services.calibration import sync_calibrations_from_yaml
from app.services.simulation_engine import SimulationEngine


def configure_logging(log_level: str) -> None:
    """Configure structured root logging."""
    level = getattr(logging, log_level.upper(), logging.INFO)
    logging.basicConfig(
        level=level,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )


def create_app(
    settings_override: Settings | None = None,
    engine_override: Engine | None = None,
    session_factory_override: sessionmaker[Session] | None = None,
) -> FastAPI:
    """Create and configure the FastAPI application instance."""
    settings = settings_override or get_settings()
    configure_logging(settings.log_level)

    db_engine = engine_override or engine
    db_session_factory = session_factory_override or SessionLocal

    @asynccontextmanager
    async def lifespan(fastapi_app: FastAPI):
        init_db(db_engine, db_session_factory)
        with db_session_factory() as session:
            sync_calibrations_from_yaml(session, settings.sensors_config_path)
        sim_engine = SimulationEngine(
            settings=settings,
            session_factory=db_session_factory,
        )
        fastapi_app.state.simulation_engine = sim_engine
        sim_engine.start_background_loop()
        mqtt_client = TelemetryMQTTClient(
            settings=settings,
            session_factory=db_session_factory,
        )
        fastapi_app.state.mqtt_client = mqtt_client
        mqtt_client.start()
        try:
            yield
        finally:
            mqtt_client.stop()
            sim_engine.stop_background_loop()

    fastapi_app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description="Local Smart Waste Intelligence backend for MQTT telemetry ingestion and REST queries.",
        lifespan=lifespan,
    )

    fastapi_app.include_router(health.router)
    fastapi_app.include_router(bins.router)
    fastapi_app.include_router(telemetry.router)
    fastapi_app.include_router(alerts.router)
    fastapi_app.include_router(intelligence.router)
    fastapi_app.include_router(simulation.router)
    fastapi_app.include_router(fleet.router)
    fastapi_app.include_router(collection.router)

    return fastapi_app


app = create_app()
