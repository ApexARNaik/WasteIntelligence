"""Telemetry validation, deduplication, and atomic database ingestion."""

import hashlib
import json
import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Literal

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings, load_risk_config
from app.models import Bin, Telemetry
from app.schemas import TelemetryIn
from app.services.alert_service import evaluate_and_sync_alerts
from app.services.calibration import get_bin_calibration, is_confirmed_mq_type
from app.services.priority_engine import evaluate_bin_priority
from app.services.risk_engine import evaluate_bin_risk

logger = logging.getLogger(__name__)


class UnknownBinError(ValueError):
    """Raised when telemetry references a bin_id that is not registered."""


@dataclass(frozen=True)
class IngestionResult:
    """Outcome of processing a single telemetry message."""

    status: Literal["inserted", "duplicate", "rejected"]
    bin_id: str | None = None
    telemetry_id: int | None = None
    reason: str | None = None


def compute_payload_hash(telemetry: TelemetryIn) -> str:
    """Compute a canonical SHA-256 hash excluding transport metadata, including provenance."""
    provenance = "synthetic" if telemetry.is_synthetic else (telemetry.data_provenance or "real")
    canonical = {
        "bin_id": telemetry.bin_id,
        "packet_id": telemetry.packet_id,
        "uptime_ms": telemetry.uptime_ms,
        "distance_cm": telemetry.distance_cm,
        "fill_percent": telemetry.fill_percent,
        "temperature_c": telemetry.temperature_c,
        "humidity": telemetry.humidity,
        "mq_type": telemetry.mq_type,
        "gas_raw": telemetry.gas_raw,
        "data_provenance": provenance,
    }
    encoded = json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode(
        "utf-8"
    )
    return hashlib.sha256(encoded).hexdigest()


def ingest_telemetry(
    session: Session,
    telemetry: TelemetryIn,
    duplicate_window_seconds: int = 300,
    now: datetime | None = None,
) -> IngestionResult:
    """Validate bin registration, deduplicate conservatively, and persist atomically."""
    ingested_at = now or datetime.now(timezone.utc)
    if ingested_at.tzinfo is None:
        ingested_at = ingested_at.replace(tzinfo=timezone.utc)
    else:
        ingested_at = ingested_at.astimezone(timezone.utc)

    bin_obj = session.scalar(select(Bin).where(Bin.bin_id == telemetry.bin_id))
    if bin_obj is None:
        raise UnknownBinError(f"Unregistered bin_id: {telemetry.bin_id}")

    provenance = "synthetic" if telemetry.is_synthetic else (telemetry.data_provenance or "real")
    payload_hash = compute_payload_hash(telemetry)
    window_start = ingested_at - timedelta(seconds=duplicate_window_seconds)

    existing_id = session.scalar(
        select(Telemetry.id)
        .where(
            Telemetry.bin_id == telemetry.bin_id,
            Telemetry.payload_hash == payload_hash,
            Telemetry.data_provenance == provenance,
            Telemetry.ingested_at >= window_start,
        )
        .limit(1)
    )
    if existing_id is not None:
        logger.info(
            "Duplicate telemetry ignored: bin_id=%s packet_id=%s uptime_ms=%s existing_id=%s",
            telemetry.bin_id,
            telemetry.packet_id,
            telemetry.uptime_ms,
            existing_id,
        )
        return IngestionResult(
            status="duplicate",
            bin_id=telemetry.bin_id,
            telemetry_id=existing_id,
            reason="Duplicate payload within deduplication window",
        )

    mq_confirmed = is_confirmed_mq_type(telemetry.mq_type)
    record = Telemetry(
        bin_id=telemetry.bin_id,
        packet_id=telemetry.packet_id,
        uptime_ms=telemetry.uptime_ms,
        distance_cm=telemetry.distance_cm,
        fill_percent=telemetry.fill_percent,
        temperature_c=telemetry.temperature_c,
        humidity=telemetry.humidity,
        mq_type=telemetry.mq_type,
        gas_raw=telemetry.gas_raw,
        transport=telemetry.transport,
        gateway_id=telemetry.gateway_id,
        gateway_packet_id=telemetry.gateway_packet_id,
        rssi_dbm=telemetry.rssi_dbm,
        snr_db=telemetry.snr_db,
        received_at=telemetry.received_at,
        ingested_at=ingested_at,
        payload_hash=payload_hash,
        is_synthetic=telemetry.is_synthetic,
        data_provenance=provenance,
        mq_type_confirmed=mq_confirmed,
    )

    try:
        session.add(record)
        session.flush()

        # Prevent synthetic telemetry from contaminating physical-bin state or alerts
        if not (telemetry.is_synthetic and bin_obj.is_physical):
            bin_obj.last_seen_at = ingested_at
            bin_obj.last_transport = telemetry.transport
            bin_obj.latest_telemetry_id = record.id
            bin_obj.mq_type = telemetry.mq_type
            bin_obj.mq_type_confirmed = mq_confirmed
            bin_obj.updated_at = ingested_at

            try:
                risk_cfg = load_risk_config()
                calibration = get_bin_calibration(session, bin_obj.bin_id)
                risk = evaluate_bin_risk(
                    bin_obj,
                    record,
                    calibration,
                    risk_cfg,
                    is_stale=False,
                    now=ingested_at,
                )
                priority = evaluate_bin_priority(
                    bin_obj,
                    record,
                    calibration,
                    risk_cfg,
                    is_offline=False,
                    now=ingested_at,
                )
                if risk.calibration_available and calibration is not None:
                    record.calibration_applied = True
                    record.calibration_mq_type = calibration.mq_type
                    record.calibration_baseline_adc = calibration.baseline_adc
                    record.gas_relative_percent = risk.gas_relative_percent
                record.risk_level = risk.risk_level
                record.priority_score = priority.priority_score

                evaluate_and_sync_alerts(
                    session,
                    bin_obj=bin_obj,
                    telemetry=record,
                    risk=risk,
                    risk_config=risk_cfg,
                    now=ingested_at,
                )
            except Exception as exc:
                logger.warning(
                    "Nonfatal intelligence evaluation error during ingestion for %s: %s",
                    bin_obj.bin_id,
                    exc,
                )

        session.commit()
    except SQLAlchemyError:
        session.rollback()
        raise

    logger.info(
        "Ingested telemetry: id=%s bin_id=%s transport=%s packet_id=%s",
        record.id,
        record.bin_id,
        record.transport,
        record.packet_id,
    )
    return IngestionResult(
        status="inserted",
        bin_id=record.bin_id,
        telemetry_id=record.id,
    )


def ingest_raw_message(
    raw_payload: bytes | str,
    session_factory: sessionmaker[Session],
    settings: Settings,
) -> IngestionResult:
    """Safely parse, validate, and ingest a raw MQTT message using an isolated DB session."""
    try:
        text = (
            raw_payload.decode("utf-8")
            if isinstance(raw_payload, (bytes, bytearray))
            else raw_payload
        )
    except UnicodeDecodeError as exc:
        logger.warning("Rejected non-UTF8 MQTT payload: %s", exc)
        return IngestionResult(status="rejected", reason="Invalid UTF-8 payload")

    try:
        parsed = json.loads(text)
    except json.JSONDecodeError as exc:
        logger.warning("Rejected malformed JSON MQTT payload: %s", exc)
        return IngestionResult(status="rejected", reason="Malformed JSON")

    if not isinstance(parsed, dict):
        logger.warning("Rejected non-object JSON MQTT payload: type=%s", type(parsed).__name__)
        return IngestionResult(status="rejected", reason="JSON payload must be an object")

    try:
        telemetry = TelemetryIn.model_validate(parsed)
    except ValidationError as exc:
        logger.warning(
            "Rejected invalid telemetry payload: bin_id=%s errors=%s",
            parsed.get("bin_id"),
            exc.errors(include_url=False),
        )
        return IngestionResult(
            status="rejected",
            bin_id=str(parsed.get("bin_id")) if parsed.get("bin_id") is not None else None,
            reason="Validation error",
        )

    with session_factory() as session:
        try:
            return ingest_telemetry(
                session=session,
                telemetry=telemetry,
                duplicate_window_seconds=settings.duplicate_window_seconds,
            )
        except UnknownBinError as exc:
            logger.warning("Rejected telemetry for unknown bin: %s", exc)
            return IngestionResult(
                status="rejected",
                bin_id=telemetry.bin_id,
                reason=str(exc),
            )
        except SQLAlchemyError as exc:
            logger.exception("Database error during telemetry ingestion: %s", exc)
            return IngestionResult(
                status="rejected",
                bin_id=telemetry.bin_id,
                reason="Database error",
            )
