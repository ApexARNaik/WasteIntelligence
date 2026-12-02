"""Per-bin sensor calibration, MQ identifier confirmation, and baseline normalization."""

from datetime import datetime, timezone
import math
from pathlib import Path
import statistics

from sqlalchemy import select
from sqlalchemy.orm import Session
import yaml

from app.config import get_settings, resolve_project_path
from app.models import Bin, BinCalibration

AMBIGUOUS_MQ_TYPES = frozenset({"", "MQ", "UNKNOWN", "GENERIC", "UNCONFIRMED"})


def is_confirmed_mq_type(mq_type: str | None) -> bool:
    """Return True if mq_type identifies a specific MQ model (not ambiguous 'MQ')."""
    if mq_type is None:
        return False
    return mq_type.strip().upper() not in AMBIGUOUS_MQ_TYPES


def load_sensors_yaml(path: str | Path | None = None) -> dict[str, dict]:
    """Load per-bin sensor configuration from sensors.yaml if present."""
    target = resolve_project_path(path or get_settings().sensors_config_path)
    if not target.exists():
        return {}
    with target.open("r", encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    bins_section = data.get("bins")
    return bins_section if isinstance(bins_section, dict) else {}


def sync_calibrations_from_yaml(
    session: Session,
    path: str | Path | None = None,
) -> None:
    """Seed missing bin_calibrations rows from sensors.yaml without overwriting DB state."""
    yaml_bins = load_sensors_yaml(path)
    if not yaml_bins:
        return

    now = datetime.now(timezone.utc)
    for bin_id, cfg in yaml_bins.items():
        if not isinstance(cfg, dict):
            continue
        bin_obj = session.scalar(select(Bin).where(Bin.bin_id == bin_id))
        if bin_obj is None:
            continue
        existing = session.scalar(
            select(BinCalibration).where(BinCalibration.bin_id == bin_id)
        )
        if existing is not None:
            continue

        mq_type = cfg.get("mq_type")
        baseline = cfg.get("baseline_adc")
        direction = cfg.get("direction", 1)
        if direction not in (1, -1):
            direction = 1
        confirmed = is_confirmed_mq_type(mq_type)

        cal = BinCalibration(
            bin_id=bin_id,
            mq_type=mq_type,
            mq_type_confirmed=confirmed,
            baseline_adc=float(baseline) if baseline is not None else None,
            direction=direction,
            empty_distance_cm=cfg.get("empty_distance_cm"),
            full_distance_cm=cfg.get("full_distance_cm"),
            calibrated_at=cfg.get("calibrated_at"),
            updated_at=now,
        )
        session.add(cal)
        if mq_type is not None:
            bin_obj.mq_type = mq_type
            bin_obj.mq_type_confirmed = confirmed
        if cfg.get("empty_distance_cm") is not None:
            bin_obj.empty_distance_cm = cfg.get("empty_distance_cm")
        if cfg.get("full_distance_cm") is not None:
            bin_obj.full_distance_cm = cfg.get("full_distance_cm")

    session.commit()


def get_bin_calibration(session: Session, bin_id: str) -> BinCalibration | None:
    """Fetch calibration record for a bin if present."""
    return session.scalar(
        select(BinCalibration).where(BinCalibration.bin_id == bin_id)
    )


def compute_baseline_from_readings(readings: list[int | float]) -> float:
    """Compute clean-air baseline ADC as the median of valid reference readings."""
    if not readings:
        raise ValueError("At least one clean-air reference reading is required")
    cleaned: list[float] = []
    for val in readings:
        if isinstance(val, bool) or not isinstance(val, (int, float)):
            raise ValueError("Reference readings must be numeric")
        fval = float(val)
        if not math.isfinite(fval) or fval <= 0.0 or fval > 4095.0:
            raise ValueError(
                f"Reference reading {val} must be finite and within (0, 4095]"
            )
        cleaned.append(fval)
    return round(float(statistics.median(cleaned)), 4)


def save_bin_calibration(
    session: Session,
    bin_id: str,
    *,
    mq_type: str | None = None,
    baseline_adc: float | None = None,
    direction: int = 1,
    empty_distance_cm: float | None = None,
    full_distance_cm: float | None = None,
    calibrated_at: datetime | None = None,
) -> BinCalibration:
    """Create or update per-bin sensor calibration without inventing defaults."""
    if direction not in (1, -1):
        raise ValueError("direction must be +1 or -1")
    if baseline_adc is not None:
        if not math.isfinite(baseline_adc) or baseline_adc <= 0.0 or baseline_adc > 4095.0:
            raise ValueError("baseline_adc must be finite and within (0, 4095]")

    bin_obj = session.scalar(select(Bin).where(Bin.bin_id == bin_id))
    if bin_obj is None:
        raise ValueError(f"Unknown bin_id: {bin_id}")

    now = datetime.now(timezone.utc)
    cal = get_bin_calibration(session, bin_id)
    confirmed = is_confirmed_mq_type(mq_type) if mq_type is not None else False

    if cal is None:
        cal = BinCalibration(
            bin_id=bin_id,
            mq_type=mq_type,
            mq_type_confirmed=confirmed,
            baseline_adc=baseline_adc,
            direction=direction,
            empty_distance_cm=empty_distance_cm,
            full_distance_cm=full_distance_cm,
            calibrated_at=calibrated_at or (now if baseline_adc is not None else None),
            updated_at=now,
        )
        session.add(cal)
    else:
        if mq_type is not None:
            cal.mq_type = mq_type
            cal.mq_type_confirmed = confirmed
        cal.baseline_adc = baseline_adc
        cal.direction = direction
        if empty_distance_cm is not None:
            cal.empty_distance_cm = empty_distance_cm
        if full_distance_cm is not None:
            cal.full_distance_cm = full_distance_cm
        cal.calibrated_at = calibrated_at or (now if baseline_adc is not None else cal.calibrated_at)
        cal.updated_at = now

    if mq_type is not None:
        bin_obj.mq_type = mq_type
        bin_obj.mq_type_confirmed = confirmed
    if empty_distance_cm is not None:
        bin_obj.empty_distance_cm = empty_distance_cm
    if full_distance_cm is not None:
        bin_obj.full_distance_cm = full_distance_cm
    bin_obj.updated_at = now

    session.commit()
    session.refresh(cal)
    return cal


def is_calibration_compatible(
    telemetry_mq_type: str | None,
    calibration: BinCalibration | None,
) -> tuple[bool, str | None]:
    """Verify calibration exists, is valid, and matches a confirmed telemetry MQ model."""
    if (
        calibration is None
        or calibration.baseline_adc is None
        or calibration.baseline_adc <= 0
        or calibration.direction not in (1, -1)
    ):
        return False, "No valid clean-air baseline calibration configured"

    if not is_confirmed_mq_type(telemetry_mq_type):
        return False, f"Telemetry MQ model '{telemetry_mq_type}' is unconfirmed"

    if not calibration.mq_type_confirmed or not is_confirmed_mq_type(calibration.mq_type):
        return False, f"Calibrated MQ model '{calibration.mq_type}' is unconfirmed"

    if telemetry_mq_type.strip().upper() != calibration.mq_type.strip().upper():
        return (
            False,
            f"MQ model mismatch: telemetry reports '{telemetry_mq_type}' "
            f"but calibration is for '{calibration.mq_type}'",
        )

    return True, None


def compute_gas_relative_percent(
    gas_raw: int | None,
    calibration: BinCalibration | None,
    *,
    telemetry_mq_type: str | None = None,
) -> float | None:
    """Normalize raw ADC gas reading against clean-air baseline.

    Returns None if calibration is missing, invalid, or incompatible with telemetry_mq_type.
    """
    if gas_raw is None or calibration is None:
        return None
    if calibration.baseline_adc is None or calibration.baseline_adc <= 0:
        return None
    if calibration.direction not in (1, -1):
        return None
    if telemetry_mq_type is not None:
        compatible, _ = is_calibration_compatible(telemetry_mq_type, calibration)
        if not compatible:
            return None

    rel = (
        calibration.direction
        * (float(gas_raw) - calibration.baseline_adc)
        / calibration.baseline_adc
    ) * 100.0
    return round(rel, 2)
