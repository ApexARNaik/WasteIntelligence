"""Persistent rule-based alert evaluation, deduplication, and auto-resolution."""

from datetime import datetime, timezone
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import RiskConfig
from app.models import Alert, Bin, Telemetry
from app.schemas import RiskAssessmentOut
from app.services.bin_service import compute_bin_status

Severity = Literal["LOW", "MEDIUM", "HIGH"]


def _upsert_active_alert(
    session: Session,
    *,
    bin_id: str,
    alert_type: str,
    severity: Severity,
    message: str,
    observed_value: float | None,
    threshold_value: float | None,
    now: datetime,
) -> Alert:
    """Update an existing active alert or create a new one without duplicating."""
    existing = session.scalar(
        select(Alert)
        .where(
            Alert.bin_id == bin_id,
            Alert.alert_type == alert_type,
            Alert.status == "active",
        )
        .limit(1)
    )
    if existing is not None:
        existing.severity = severity
        existing.message = message
        existing.observed_value = observed_value
        existing.threshold_value = threshold_value
        existing.updated_at = now
        return existing

    alert = Alert(
        bin_id=bin_id,
        alert_type=alert_type,
        severity=severity,
        message=message,
        observed_value=observed_value,
        threshold_value=threshold_value,
        status="active",
        created_at=now,
        updated_at=now,
        resolved_at=None,
    )
    session.add(alert)
    return alert


def _resolve_active_alert(
    session: Session,
    *,
    bin_id: str,
    alert_type: str,
    now: datetime,
) -> None:
    """Resolve any active alert of the given type for the bin."""
    active_alerts = session.scalars(
        select(Alert).where(
            Alert.bin_id == bin_id,
            Alert.alert_type == alert_type,
            Alert.status == "active",
        )
    ).all()
    for alert in active_alerts:
        alert.status = "resolved"
        alert.resolved_at = now
        alert.updated_at = now


def evaluate_and_sync_alerts(
    session: Session,
    *,
    bin_obj: Bin,
    telemetry: Telemetry,
    risk: RiskAssessmentOut,
    risk_config: RiskConfig,
    now: datetime | None = None,
) -> None:
    """Evaluate all alert rules for incoming telemetry and sync persistent alert state."""
    eval_time = now or datetime.now(timezone.utc)
    margin = risk_config.alerts.hysteresis_margin
    t = risk_config.thresholds

    # Bin just reported live telemetry -> resolve BIN_OFFLINE if active
    _resolve_active_alert(session, bin_id=bin_obj.bin_id, alert_type="BIN_OFFLINE", now=eval_time)

    # 1. Fill level >= high threshold
    if telemetry.fill_percent is not None:
        if telemetry.fill_percent >= t.fill_percent.high:
            _upsert_active_alert(
                session,
                bin_id=bin_obj.bin_id,
                alert_type="BIN_FILL_HIGH",
                severity="HIGH",
                message=f"Bin fill level is {telemetry.fill_percent:.1f}% (>= {t.fill_percent.high}%)",
                observed_value=telemetry.fill_percent,
                threshold_value=t.fill_percent.high,
                now=eval_time,
            )
        elif telemetry.fill_percent < (t.fill_percent.high - margin):
            _resolve_active_alert(
                session, bin_id=bin_obj.bin_id, alert_type="BIN_FILL_HIGH", now=eval_time
            )

    # 2. Elevated gas sensor response
    if risk.gas_relative_percent is not None:
        if risk.gas_relative_percent >= t.gas_relative_percent.high:
            _upsert_active_alert(
                session,
                bin_id=bin_obj.bin_id,
                alert_type="GAS_ELEVATED",
                severity="HIGH",
                message=(
                    f"Gas relative response is {risk.gas_relative_percent:.1f}% "
                    f"(>= {t.gas_relative_percent.high}%)"
                ),
                observed_value=risk.gas_relative_percent,
                threshold_value=t.gas_relative_percent.high,
                now=eval_time,
            )
        elif risk.gas_relative_percent >= t.gas_relative_percent.medium:
            _upsert_active_alert(
                session,
                bin_id=bin_obj.bin_id,
                alert_type="GAS_ELEVATED",
                severity="MEDIUM",
                message=(
                    f"Gas relative response is {risk.gas_relative_percent:.1f}% "
                    f"(>= {t.gas_relative_percent.medium}%)"
                ),
                observed_value=risk.gas_relative_percent,
                threshold_value=t.gas_relative_percent.medium,
                now=eval_time,
            )
        elif risk.gas_relative_percent < (t.gas_relative_percent.medium - margin):
            _resolve_active_alert(
                session, bin_id=bin_obj.bin_id, alert_type="GAS_ELEVATED", now=eval_time
            )

    # 3. High temperature
    if telemetry.temperature_c is not None:
        if telemetry.temperature_c >= t.temperature_c.high:
            _upsert_active_alert(
                session,
                bin_id=bin_obj.bin_id,
                alert_type="TEMPERATURE_HIGH",
                severity="HIGH",
                message=f"Temperature is {telemetry.temperature_c:.1f} C (>= {t.temperature_c.high} C)",
                observed_value=telemetry.temperature_c,
                threshold_value=t.temperature_c.high,
                now=eval_time,
            )
        elif telemetry.temperature_c < (t.temperature_c.high - margin):
            _resolve_active_alert(
                session, bin_id=bin_obj.bin_id, alert_type="TEMPERATURE_HIGH", now=eval_time
            )

    # 4. High humidity
    if telemetry.humidity is not None:
        if telemetry.humidity >= t.humidity.high:
            _upsert_active_alert(
                session,
                bin_id=bin_obj.bin_id,
                alert_type="HUMIDITY_HIGH",
                severity="HIGH",
                message=f"Humidity is {telemetry.humidity:.1f}% (>= {t.humidity.high}%)",
                observed_value=telemetry.humidity,
                threshold_value=t.humidity.high,
                now=eval_time,
            )
        elif telemetry.humidity < (t.humidity.high - margin):
            _resolve_active_alert(
                session, bin_id=bin_obj.bin_id, alert_type="HUMIDITY_HIGH", now=eval_time
            )

    # 5. HIGH indicative decomposition risk
    if risk.risk_level == "HIGH":
        _upsert_active_alert(
            session,
            bin_id=bin_obj.bin_id,
            alert_type="DECOMPOSITION_RISK_HIGH",
            severity="HIGH",
            message="Indicative decomposition risk is HIGH based on prototype threshold rules",
            observed_value=risk.gas_relative_percent,
            threshold_value=None,
            now=eval_time,
        )
    elif risk.risk_level in ("LOW", "MEDIUM"):
        _resolve_active_alert(
            session, bin_id=bin_obj.bin_id, alert_type="DECOMPOSITION_RISK_HIGH", now=eval_time
        )

    # 6. Sensor readings unavailable
    missing_sensors = [
        name
        for name, val in (
            ("distance_cm", telemetry.distance_cm),
            ("fill_percent", telemetry.fill_percent),
            ("temperature_c", telemetry.temperature_c),
            ("humidity", telemetry.humidity),
        )
        if val is None
    ]
    if missing_sensors:
        _upsert_active_alert(
            session,
            bin_id=bin_obj.bin_id,
            alert_type="SENSOR_UNAVAILABLE",
            severity="MEDIUM",
            message=f"Unavailable sensor readings: {', '.join(missing_sensors)}",
            observed_value=float(len(missing_sensors)),
            threshold_value=0.0,
            now=eval_time,
        )
    else:
        _resolve_active_alert(
            session, bin_id=bin_obj.bin_id, alert_type="SENSOR_UNAVAILABLE", now=eval_time
        )

    # 7. Missing calibration
    if not risk.calibration_available:
        _upsert_active_alert(
            session,
            bin_id=bin_obj.bin_id,
            alert_type="MISSING_CALIBRATION",
            severity="MEDIUM",
            message=f"No clean-air baseline calibration configured for {bin_obj.bin_id}",
            observed_value=None,
            threshold_value=None,
            now=eval_time,
        )
    else:
        _resolve_active_alert(
            session, bin_id=bin_obj.bin_id, alert_type="MISSING_CALIBRATION", now=eval_time
        )


def sync_offline_alerts(
    session: Session,
    offline_timeout_seconds: int,
    now: datetime | None = None,
) -> None:
    """Create or resolve BIN_OFFLINE alerts for all physical bins."""
    eval_time = now or datetime.now(timezone.utc)
    bins = session.scalars(select(Bin).where(Bin.is_physical.is_(True))).all()
    changed = False
    for b in bins:
        status = compute_bin_status(b.last_seen_at, offline_timeout_seconds, now=eval_time)
        if status == "offline":
            _upsert_active_alert(
                session,
                bin_id=b.bin_id,
                alert_type="BIN_OFFLINE",
                severity="HIGH",
                message=f"Bin {b.bin_id} is offline (no recent telemetry within {offline_timeout_seconds}s)",
                observed_value=None,
                threshold_value=float(offline_timeout_seconds),
                now=eval_time,
            )
            changed = True
        else:
            _resolve_active_alert(
                session, bin_id=b.bin_id, alert_type="BIN_OFFLINE", now=eval_time
            )
            changed = True
    if changed:
        session.commit()


def query_alerts(
    session: Session,
    *,
    bin_id: str | None = None,
    status: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> list[Alert]:
    """Query persistent alerts ordered by most recently updated."""
    stmt = select(Alert)
    if bin_id is not None:
        stmt = stmt.where(Alert.bin_id == bin_id)
    if status is not None:
        stmt = stmt.where(Alert.status == status)
    stmt = stmt.order_by(Alert.updated_at.desc(), Alert.id.desc()).limit(limit).offset(offset)
    return list(session.scalars(stmt).all())
