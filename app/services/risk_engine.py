"""Deterministic threshold-based decomposition risk classification engine.

NOTE: Classifications are experimental prototype indicators based on configurable
thresholds, not verified biological decomposition or occupational exposure limits.
"""

from datetime import datetime, timezone
from typing import Literal

from app.config import RiskConfig, ThresholdPair
from app.models import Bin, BinCalibration, Telemetry
from app.schemas import RiskAssessmentOut
from app.services.calibration import (
    compute_gas_relative_percent,
    is_calibration_compatible,
    is_confirmed_mq_type,
)

RiskLevel = Literal["LOW", "MEDIUM", "HIGH", "UNKNOWN"]


def parameter_severity(value: float | None, thresholds: ThresholdPair) -> int | None:
    """Map a numeric measurement to severity 0 (normal), 1 (medium), or 2 (high)."""
    if value is None:
        return None
    if value >= thresholds.high:
        return 2
    if value >= thresholds.medium:
        return 1
    return 0


def classify_risk_from_values(
    gas_relative_percent: float | None,
    temperature_c: float | None,
    humidity: float | None,
    risk_config: RiskConfig,
) -> tuple[RiskLevel, int | None, int | None, int | None, list[str]]:
    """Classify decomposition risk from normalized gas, temperature, and humidity."""
    gas_sev = parameter_severity(
        gas_relative_percent, risk_config.thresholds.gas_relative_percent
    )
    temp_sev = parameter_severity(temperature_c, risk_config.thresholds.temperature_c)
    hum_sev = parameter_severity(humidity, risk_config.thresholds.humidity)

    reasons: list[str] = []
    if gas_sev is None:
        reasons.append("Normalized gas response unavailable (missing reading or calibration)")
    if temp_sev is None:
        reasons.append("Temperature reading unavailable")
    if hum_sev is None:
        reasons.append("Humidity reading unavailable")

    if gas_sev is None or temp_sev is None or hum_sev is None:
        return "UNKNOWN", gas_sev, temp_sev, hum_sev, reasons

    if gas_sev == 2:
        reasons.append(
            f"Gas relative response ({gas_relative_percent:.2f}%) >= high threshold "
            f"({risk_config.thresholds.gas_relative_percent.high}%)"
        )
        return "HIGH", gas_sev, temp_sev, hum_sev, reasons

    if gas_sev == 1 and temp_sev >= 1 and hum_sev >= 1:
        reasons.append(
            "Elevated gas response combined with elevated temperature and humidity"
        )
        return "HIGH", gas_sev, temp_sev, hum_sev, reasons

    if gas_sev == 1:
        reasons.append(
            f"Gas relative response ({gas_relative_percent:.2f}%) >= medium threshold "
            f"({risk_config.thresholds.gas_relative_percent.medium}%)"
        )
        return "MEDIUM", gas_sev, temp_sev, hum_sev, reasons

    if gas_sev == 0 and temp_sev == 2 and hum_sev == 2:
        reasons.append(
            "Both temperature and humidity are at high thresholds while gas response is baseline"
        )
        return "MEDIUM", gas_sev, temp_sev, hum_sev, reasons

    reasons.append("Gas, temperature, and humidity are within low-risk prototype thresholds")
    return "LOW", gas_sev, temp_sev, hum_sev, reasons


def evaluate_bin_risk(
    bin_obj: Bin,
    telemetry: Telemetry | None,
    calibration: BinCalibration | None,
    risk_config: RiskConfig,
    *,
    is_stale: bool = False,
    now: datetime | None = None,
) -> RiskAssessmentOut:
    """Evaluate decomposition risk for a bin using its telemetry and calibration."""
    evaluated_at = now or datetime.now(timezone.utc)
    mq_type = (
        telemetry.mq_type
        if telemetry is not None
        else (
            calibration.mq_type
            if calibration is not None and calibration.mq_type is not None
            else bin_obj.mq_type
        )
    )
    mq_confirmed = is_confirmed_mq_type(mq_type)
    if telemetry is not None:
        calibration_available, compat_reason = is_calibration_compatible(
            telemetry.mq_type, calibration
        )
    else:
        calibration_available = (
            calibration is not None
            and calibration.baseline_adc is not None
            and calibration.baseline_adc > 0
            and calibration.mq_type_confirmed
        )
        compat_reason = None

    if telemetry is None:
        return RiskAssessmentOut(
            bin_id=bin_obj.bin_id,
            risk_level="UNKNOWN",
            gas_severity=None,
            temperature_severity=None,
            humidity_severity=None,
            gas_relative_percent=None,
            mq_type=mq_type,
            mq_type_confirmed=mq_confirmed,
            calibration_available=calibration_available,
            reasons=["No telemetry received for this bin yet"],
            config_version=risk_config.version,
            evaluated_at=evaluated_at,
            is_stale=is_stale,
        )

    gas_rel = compute_gas_relative_percent(
        telemetry.gas_raw, calibration, telemetry_mq_type=telemetry.mq_type
    )
    level, gas_sev, temp_sev, hum_sev, reasons = classify_risk_from_values(
        gas_relative_percent=gas_rel,
        temperature_c=telemetry.temperature_c,
        humidity=telemetry.humidity,
        risk_config=risk_config,
    )
    if compat_reason is not None and compat_reason not in reasons:
        reasons.append(compat_reason)
    if not mq_confirmed:
        reasons.append(f"MQ sensor identifier '{mq_type}' is unconfirmed")
    if is_stale:
        reasons.append("Bin is offline; latest reading is stale")

    return RiskAssessmentOut(
        bin_id=bin_obj.bin_id,
        risk_level=level,
        gas_severity=gas_sev,
        temperature_severity=temp_sev,
        humidity_severity=hum_sev,
        gas_relative_percent=gas_rel,
        mq_type=mq_type,
        mq_type_confirmed=mq_confirmed,
        calibration_available=calibration_available,
        reasons=reasons,
        config_version=risk_config.version,
        evaluated_at=evaluated_at,
        is_stale=is_stale,
    )
