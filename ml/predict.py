"""Model discovery, status reporting, and supplementary inference."""

import json
import logging
from pathlib import Path
from typing import Any

import joblib
import numpy as np

from app.config import get_settings, resolve_project_path
from app.schemas import MLStatusResponse

logger = logging.getLogger(__name__)


def _scope_paths(scope: str, models_dir: str | Path | None, reports_dir: str | Path | None):
    settings = get_settings()
    m_dir = resolve_project_path(models_dir or settings.ml_models_dir) / scope
    r_dir = resolve_project_path(reports_dir or settings.ml_reports_dir) / scope
    return m_dir, r_dir


def _available_model_names(scope_dir: Path) -> list[str]:
    if not scope_dir.exists():
        return []
    names = []
    if (scope_dir / "random_forest.joblib").exists():
        names.append("random_forest")
    if (scope_dir / "ann_mlp.joblib").exists():
        names.append("ann_mlp")
    return names


def get_ml_status(
    *,
    models_dir: str | Path | None = None,
    reports_dir: str | Path | None = None,
) -> MLStatusResponse:
    """Inspect real and demo model artifacts without failing if none are trained."""
    real_dir, real_reports = _scope_paths("real", models_dir, reports_dir)
    demo_dir, demo_reports = _scope_paths("demo", models_dir, reports_dir)

    real_models = _available_model_names(real_dir)
    demo_models = _available_model_names(demo_dir)

    if real_models:
        active_scope = "real"
        active_models = real_models
        metrics_file = real_reports / "metrics.json"
    elif demo_models:
        active_scope = "demo"
        active_models = demo_models
        metrics_file = demo_reports / "metrics.json"
    else:
        active_scope = "none"
        active_models = []
        metrics_file = None

    metrics_summary: dict[str, Any] | None = None
    if metrics_file is not None and metrics_file.exists():
        try:
            with metrics_file.open("r", encoding="utf-8") as f:
                metrics_summary = json.load(f)
        except Exception:
            metrics_summary = None

    return MLStatusResponse(
        real_models_available=bool(real_models),
        demo_models_available=bool(demo_models),
        active_model_scope=active_scope,
        available_models=active_models,
        metrics_summary=metrics_summary,
    )


def predict_supplementary_risk(
    *,
    gas_relative_percent: float | None,
    temperature_c: float | None,
    humidity: float | None,
    models_dir: str | Path | None = None,
    prefer_model: str = "random_forest",
) -> tuple[str | None, str | None]:
    """Return (prediction, model_label) if a real trained model is available.

    Only uses 'real' models by default for live API predictions so demo models
    are never silently confused with real-data models.
    """
    if gas_relative_percent is None or temperature_c is None or humidity is None:
        return None, None

    real_dir, _ = _scope_paths("real", models_dir, None)
    model_file = real_dir / f"{prefer_model}.joblib"
    if not model_file.exists():
        return None, None

    try:
        model = joblib.load(model_file)
        X = np.array([[float(gas_relative_percent), float(temperature_c), float(humidity)]])
        pred = str(model.predict(X)[0])
        return pred, f"real:{prefer_model}"
    except Exception as exc:
        logger.warning(
            "Failed to load or run supplementary ML model %s (nonfatal): %s",
            model_file,
            exc,
        )
        return None, None
