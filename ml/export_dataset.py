"""Export real calibrated telemetry from SQLite or generate optional demo fixtures."""

import argparse
import csv
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import RiskConfig, get_settings, load_risk_config, resolve_project_path
from app.database import create_db_engine, create_session_factory
from app.models import Bin, Telemetry
from app.services.risk_engine import classify_risk_from_values

FEATURE_COLUMNS = ["gas_relative_percent", "temperature_c", "humidity"]


@dataclass(frozen=True)
class DatasetBundle:
    """In-memory feature matrix, threshold-derived labels, and provenance metadata."""

    features: np.ndarray
    labels: np.ndarray
    timestamps: list[str]
    is_synthetic_demo: bool
    excluded_counts: dict[str, int]


def export_real_dataset(
    session: Session,
    risk_config: RiskConfig | None = None,
) -> DatasetBundle:
    """Export real, confirmed-MQ, calibrated telemetry ordered chronologically.

    Excludes synthetic records, unconfirmed MQ types, missing calibrations,
    and rows with missing temperature/humidity/gas readings.
    """
    cfg = risk_config or load_risk_config()
    physical_bin_ids = set(
        session.scalars(select(Bin.bin_id).where(Bin.is_physical.is_(True))).all()
    )

    rows = session.scalars(
        select(Telemetry).order_by(Telemetry.ingested_at.asc(), Telemetry.id.asc())
    ).all()

    excluded = {
        "synthetic": 0,
        "unknown_provenance": 0,
        "non_physical_bin": 0,
        "unconfirmed_mq": 0,
        "missing_calibration": 0,
        "incompatible_calibration": 0,
        "missing_features": 0,
    }
    feats: list[list[float]] = []
    labels: list[str] = []
    timestamps: list[str] = []

    for r in rows:
        if r.is_synthetic or r.data_provenance == "synthetic":
            excluded["synthetic"] += 1
            continue
        if r.data_provenance != "real":
            excluded["unknown_provenance"] += 1
            continue
        if r.bin_id not in physical_bin_ids:
            excluded["non_physical_bin"] += 1
            continue
        if not r.mq_type_confirmed:
            excluded["unconfirmed_mq"] += 1
            continue
        if not r.calibration_applied or r.gas_relative_percent is None:
            excluded["missing_calibration"] += 1
            continue
        if (
            not r.calibration_mq_type
            or r.calibration_mq_type.strip().upper() != r.mq_type.strip().upper()
        ):
            excluded["incompatible_calibration"] += 1
            continue
        if r.temperature_c is None or r.humidity is None:
            excluded["missing_features"] += 1
            continue

        gas_rel = r.gas_relative_percent
        risk_level, _, _, _, _ = classify_risk_from_values(
            gas_relative_percent=gas_rel,
            temperature_c=r.temperature_c,
            humidity=r.humidity,
            risk_config=cfg,
        )
        if risk_level not in ("LOW", "MEDIUM", "HIGH"):
            excluded["missing_features"] += 1
            continue

        feats.append([float(gas_rel), float(r.temperature_c), float(r.humidity)])
        labels.append(risk_level)
        timestamps.append(r.ingested_at.isoformat())

    X = np.array(feats, dtype=float) if feats else np.empty((0, 3), dtype=float)
    y = np.array(labels, dtype=str) if labels else np.empty((0,), dtype=str)
    return DatasetBundle(
        features=X,
        labels=y,
        timestamps=timestamps,
        is_synthetic_demo=False,
        excluded_counts=excluded,
    )


def generate_synthetic_demo_dataset(
    n_samples: int = 180,
    seed: int = 42,
    risk_config: RiskConfig | None = None,
) -> DatasetBundle:
    """Generate explicitly identified synthetic demonstration feature combinations."""
    cfg = risk_config or load_risk_config()
    rng = np.random.default_rng(seed)

    # Sample across low, medium, and high prototype threshold regions
    gas = np.concatenate(
        [
            rng.uniform(-5.0, 19.0, size=n_samples // 3),
            rng.uniform(20.0, 49.0, size=n_samples // 3),
            rng.uniform(50.0, 120.0, size=n_samples - 2 * (n_samples // 3)),
        ]
    )
    temp = rng.uniform(20.0, 40.0, size=n_samples)
    hum = rng.uniform(35.0, 95.0, size=n_samples)

    # Shuffle deterministically to represent chronological demo stream
    perm = rng.permutation(n_samples)
    gas, temp, hum = gas[perm], temp[perm], hum[perm]

    feats: list[list[float]] = []
    labels: list[str] = []
    timestamps: list[str] = []

    for idx in range(n_samples):
        g = round(float(gas[idx]), 2)
        t = round(float(temp[idx]), 2)
        h = round(float(hum[idx]), 2)
        risk_level, _, _, _, _ = classify_risk_from_values(g, t, h, cfg)
        feats.append([g, t, h])
        labels.append(risk_level)
        timestamps.append(f"demo-step-{idx:04d}")

    return DatasetBundle(
        features=np.array(feats, dtype=float),
        labels=np.array(labels, dtype=str),
        timestamps=timestamps,
        is_synthetic_demo=True,
        excluded_counts={},
    )


def save_dataset_csv(bundle: DatasetBundle, output_path: str | Path) -> Path:
    """Write exported dataset to CSV for inspection."""
    out = resolve_project_path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["timestamp", *FEATURE_COLUMNS, "risk_label", "is_synthetic_demo"])
        for ts, row, label in zip(bundle.timestamps, bundle.features, bundle.labels):
            writer.writerow([ts, row[0], row[1], row[2], label, bundle.is_synthetic_demo])
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description="Export calibrated real telemetry dataset.")
    parser.add_argument(
        "--output",
        default="data/ml_real_dataset.csv",
        help="Destination CSV path",
    )
    args = parser.parse_args()

    settings = get_settings()
    eng = create_db_engine(settings.database_url)
    sf = create_session_factory(eng)
    try:
        with sf() as session:
            bundle = export_real_dataset(session)
        path = save_dataset_csv(bundle, args.output)
        print(
            f"Exported {len(bundle.labels)} real calibrated samples to {path} "
            f"(excluded={bundle.excluded_counts})"
        )
    finally:
        eng.dispose()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
