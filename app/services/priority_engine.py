"""Weighted collection priority scoring and physical-bin ranking engine."""

from datetime import datetime, timezone
from typing import Literal

from app.config import RiskConfig
from app.models import Bin, BinCalibration, Telemetry
from app.schemas import CollectionPrioritiesResponse, PriorityScoreOut
from app.services.calibration import compute_gas_relative_percent

PriorityLevel = Literal["LOW", "MEDIUM", "HIGH", "UNAVAILABLE"]


def clamp(value: float, low: float = 0.0, high: float = 100.0) -> float:
    """Clamp numeric value to [low, high]."""
    return max(low, min(high, value))


def evaluate_bin_priority(
    bin_obj: Bin,
    telemetry: Telemetry | None,
    calibration: BinCalibration | None,
    risk_config: RiskConfig,
    *,
    is_offline: bool,
    now: datetime | None = None,
) -> PriorityScoreOut:
    """Compute weighted collection priority score without substituting zero for missing data."""
    evaluated_at = now or datetime.now(timezone.utc)
    is_stale = is_offline

    if telemetry is None:
        return PriorityScoreOut(
            bin_id=bin_obj.bin_id,
            priority_level="UNAVAILABLE",
            priority_score=None,
            is_complete=False,
            is_offline=is_offline,
            is_stale=is_stale,
            fill_score=None,
            gas_score=None,
            temperature_score=None,
            humidity_score=None,
            missing_fields=["telemetry"],
            config_version=risk_config.version,
            evaluated_at=evaluated_at,
        )

    gas_rel = compute_gas_relative_percent(
        telemetry.gas_raw, calibration, telemetry_mq_type=telemetry.mq_type
    )

    missing: list[str] = []
    fill_score: float | None = None
    gas_score: float | None = None
    temp_score: float | None = None
    hum_score: float | None = None

    if telemetry.fill_percent is None:
        missing.append("fill_percent")
    else:
        fill_score = round(clamp(telemetry.fill_percent, 0.0, 100.0), 2)

    if gas_rel is None:
        missing.append("gas_relative_percent")
    else:
        gas_score = round(clamp(gas_rel * 2.0, 0.0, 100.0), 2)

    if telemetry.temperature_c is None:
        missing.append("temperature_c")
    else:
        temp_score = round(clamp((telemetry.temperature_c - 20.0) * 5.0, 0.0, 100.0), 2)

    if telemetry.humidity is None:
        missing.append("humidity")
    else:
        hum_score = round(clamp(telemetry.humidity, 0.0, 100.0), 2)

    is_complete = len(missing) == 0
    if not is_complete:
        return PriorityScoreOut(
            bin_id=bin_obj.bin_id,
            priority_level="UNAVAILABLE",
            priority_score=None,
            is_complete=False,
            is_offline=is_offline,
            is_stale=is_stale,
            fill_score=fill_score,
            gas_score=gas_score,
            temperature_score=temp_score,
            humidity_score=hum_score,
            missing_fields=missing,
            config_version=risk_config.version,
            evaluated_at=evaluated_at,
        )

    w = risk_config.priority_weights
    score = round(
        w.fill * fill_score
        + w.gas * gas_score
        + w.temperature * temp_score
        + w.humidity * hum_score,
        2,
    )

    if score >= risk_config.priority_thresholds.high:
        level: PriorityLevel = "HIGH"
    elif score >= risk_config.priority_thresholds.medium:
        level = "MEDIUM"
    else:
        level = "LOW"

    return PriorityScoreOut(
        bin_id=bin_obj.bin_id,
        priority_level=level,
        priority_score=score,
        is_complete=True,
        is_offline=is_offline,
        is_stale=is_stale,
        fill_score=fill_score,
        gas_score=gas_score,
        temperature_score=temp_score,
        humidity_score=hum_score,
        missing_fields=[],
        config_version=risk_config.version,
        evaluated_at=evaluated_at,
    )


def rank_collection_priorities(
    items: list[PriorityScoreOut],
    evaluated_at: datetime | None = None,
) -> CollectionPrioritiesResponse:
    """Separate offline/unavailable bins and rank online complete bins descending."""
    ref_now = evaluated_at or datetime.now(timezone.utc)
    ranked = [
        item
        for item in items
        if not item.is_offline and item.is_complete and item.priority_score is not None
    ]
    ranked.sort(key=lambda x: x.priority_score or 0.0, reverse=True)

    offline = [item for item in items if item.is_offline]
    unavailable = [
        item for item in items if not item.is_offline and not item.is_complete
    ]

    return CollectionPrioritiesResponse(
        ranked_bins=ranked,
        offline_bins=offline,
        unavailable_bins=unavailable,
        evaluated_at=ref_now,
    )
