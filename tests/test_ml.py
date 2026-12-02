"""Tests for lightweight ML export, insufficiency refusal, training, and inference."""

from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
import pytest
from sqlalchemy.orm import Session, sessionmaker

from app.schemas import TelemetryIn
from app.services.calibration import save_bin_calibration
from app.services.ingestion import ingest_telemetry
from ml.export_dataset import export_real_dataset, generate_synthetic_demo_dataset
from ml.predict import get_ml_status, predict_supplementary_risk
from ml.preprocessing import InsufficientDataError, chronological_train_test_split
from ml.train import train_and_evaluate


def test_real_dataset_export_excludes_unconfirmed_uncalibrated_and_synthetic(
    session_factory: sessionmaker[Session],
) -> None:
    t0 = datetime(2026, 12, 2, 10, 0, 0, tzinfo=timezone.utc)
    with session_factory() as session:
        # BIN_01: calibrated with confirmed MQ135
        save_bin_calibration(
            session, "BIN_01", mq_type="MQ135", baseline_adc=500.0, direction=1
        )
        # Valid real record
        ingest_telemetry(
            session,
            TelemetryIn.model_validate(
                {
                    "bin_id": "BIN_01",
                    "packet_id": 1,
                    "uptime_ms": 10000,
                    "temperature_c": 26.0,
                    "humidity": 55.0,
                    "mq_type": "MQ135",
                    "gas_raw": 520,
                }
            ),
            now=t0,
        )
        # Unconfirmed MQ record
        ingest_telemetry(
            session,
            TelemetryIn.model_validate(
                {
                    "bin_id": "BIN_01",
                    "packet_id": 2,
                    "uptime_ms": 20000,
                    "temperature_c": 26.0,
                    "humidity": 55.0,
                    "mq_type": "MQ",
                    "gas_raw": 530,
                }
            ),
            now=t0 + timedelta(seconds=10),
        )
        # Synthetic record
        ingest_telemetry(
            session,
            TelemetryIn.model_validate(
                {
                    "bin_id": "BIN_01",
                    "packet_id": 3,
                    "uptime_ms": 30000,
                    "temperature_c": 26.0,
                    "humidity": 55.0,
                    "mq_type": "MQ135",
                    "gas_raw": 540,
                    "is_synthetic": True,
                }
            ),
            now=t0 + timedelta(seconds=20),
        )
        # BIN_02: uncalibrated
        ingest_telemetry(
            session,
            TelemetryIn.model_validate(
                {
                    "bin_id": "BIN_02",
                    "packet_id": 1,
                    "uptime_ms": 10000,
                    "temperature_c": 27.0,
                    "humidity": 56.0,
                    "mq_type": "MQ135",
                    "gas_raw": 600,
                }
            ),
            now=t0 + timedelta(seconds=30),
        )

        bundle = export_real_dataset(session)
        assert len(bundle.labels) == 1
        assert bundle.excluded_counts["unconfirmed_mq"] == 1
        assert bundle.excluded_counts["synthetic"] == 1
        assert bundle.excluded_counts["missing_calibration"] == 1


def test_ml_refuses_insufficient_data(session_factory: sessionmaker[Session]) -> None:
    with session_factory() as session:
        bundle = export_real_dataset(session)
    with pytest.raises(InsufficientDataError):
        chronological_train_test_split(bundle)


def test_ml_training_persistence_and_inference(tmp_path) -> None:
    bundle = generate_synthetic_demo_dataset(n_samples=120, seed=42)
    models_dir = tmp_path / "models"
    reports_dir = tmp_path / "reports"

    artifacts = train_and_evaluate(
        bundle,
        models_dir=models_dir,
        reports_dir=reports_dir,
        scope="real",
        random_state=42,
    )
    assert artifacts.rf_path.exists()
    assert artifacts.ann_path.exists()
    assert artifacts.report_path.exists()
    assert "random_forest" in artifacts.metrics["models"]
    assert "ann_mlp" in artifacts.metrics["models"]

    status = get_ml_status(models_dir=models_dir, reports_dir=reports_dir)
    assert status.real_models_available is True
    assert status.active_model_scope == "real"

    pred, model_label = predict_supplementary_risk(
        gas_relative_percent=75.0,
        temperature_c=32.0,
        humidity=70.0,
        models_dir=models_dir,
    )
    assert pred in ("LOW", "MEDIUM", "HIGH")
    assert model_label == "real:random_forest"


def test_ml_status_endpoint_when_no_models_trained(client: TestClient) -> None:
    resp = client.get("/api/ml/status")
    assert resp.status_code == 200
    body = resp.json()
    assert "real_models_available" in body
    assert "limitation_note" in body
