"""Health check endpoint."""

import logging

from fastapi import APIRouter, Depends, Request
from sqlalchemy import func, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.database import get_db
from app.models import Telemetry
from app.schemas import HealthResponse

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api", tags=["health"])


@router.get("/health", response_model=HealthResponse)
def health_check(
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> HealthResponse:
    """Return application, database, and MQTT connectivity status."""
    db_connected = False
    latest_ingested_at = None

    try:
        db.execute(text("SELECT 1"))
        db_connected = True
        latest_ingested_at = db.scalar(select(func.max(Telemetry.ingested_at)))
    except SQLAlchemyError as exc:
        logger.error("Health check database query failed: %s", exc)

    mqtt_client = getattr(request.app.state, "mqtt_client", None)
    mqtt_connected = bool(mqtt_client.is_connected) if mqtt_client is not None else False

    if not db_connected:
        overall_status = "degraded"
    elif settings.mqtt_enabled and not mqtt_connected:
        overall_status = "degraded"
    else:
        overall_status = "ok"

    return HealthResponse(
        status=overall_status,
        database_connected=db_connected,
        mqtt_connected=mqtt_connected,
        mqtt_enabled=settings.mqtt_enabled,
        latest_ingested_at=latest_ingested_at,
        version=settings.app_version,
    )
