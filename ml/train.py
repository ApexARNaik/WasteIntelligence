"""Lightweight Random Forest and ANN training against threshold-derived labels."""

import argparse
from dataclasses import dataclass
from pathlib import Path
import sys
import time

import joblib
from sklearn.ensemble import RandomForestClassifier
from sklearn.neural_network import MLPClassifier
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from app.config import get_settings, resolve_project_path
from app.database import create_db_engine, create_session_factory
from ml.evaluate import evaluate_models, save_evaluation_report
from ml.export_dataset import export_real_dataset, generate_synthetic_demo_dataset
from ml.preprocessing import InsufficientDataError, chronological_train_test_split


@dataclass(frozen=True)
class TrainingArtifacts:
    """Paths and timings produced by training both classifiers."""

    scope: str
    rf_path: Path
    ann_path: Path
    report_path: Path
    metrics: dict


def build_random_forest(random_state: int = 42) -> RandomForestClassifier:
    """Create a regularized RandomForestClassifier (~100 trees)."""
    return RandomForestClassifier(
        n_estimators=100,
        max_depth=8,
        min_samples_leaf=2,
        random_state=random_state,
    )


def build_ann_pipeline(random_state: int = 42) -> Pipeline:
    """Create a StandardScaler + small 2-layer MLPClassifier pipeline."""
    return Pipeline(
        steps=[
            ("scaler", StandardScaler()),
            (
                "mlp",
                MLPClassifier(
                    hidden_layer_sizes=(16, 8),
                    activation="relu",
                    max_iter=500,
                    random_state=random_state,
                ),
            ),
        ]
    )


def train_and_evaluate(
    bundle,
    *,
    models_dir: str | Path | None = None,
    reports_dir: str | Path | None = None,
    scope: str = "real",
    random_state: int = 42,
) -> TrainingArtifacts:
    """Split chronologically, train RF & ANN, persist via joblib, and evaluate."""
    if getattr(bundle, "is_synthetic_demo", False) and scope == "real":
        raise ValueError(
            "Refusing to save a synthetic demonstration DatasetBundle under scope='real'"
        )
    split = chronological_train_test_split(bundle)

    settings = get_settings()
    base_models = resolve_project_path(models_dir or settings.ml_models_dir) / scope
    base_reports = resolve_project_path(reports_dir or settings.ml_reports_dir) / scope
    base_models.mkdir(parents=True, exist_ok=True)
    base_reports.mkdir(parents=True, exist_ok=True)

    rf = build_random_forest(random_state=random_state)
    t0 = time.perf_counter()
    rf.fit(split.X_train, split.y_train)
    rf_train_s = time.perf_counter() - t0

    ann = build_ann_pipeline(random_state=random_state)
    t1 = time.perf_counter()
    ann.fit(split.X_train, split.y_train)
    ann_train_s = time.perf_counter() - t1

    rf_path = base_models / "random_forest.joblib"
    ann_path = base_models / "ann_mlp.joblib"
    joblib.dump(rf, rf_path)
    joblib.dump(ann, ann_path)

    metrics = evaluate_models(
        models={"random_forest": rf, "ann_mlp": ann},
        train_times_seconds={"random_forest": rf_train_s, "ann_mlp": ann_train_s},
        split=split,
        scope=scope,
    )
    report_path = save_evaluation_report(metrics, base_reports / "metrics.json")

    return TrainingArtifacts(
        scope=scope,
        rf_path=rf_path,
        ann_path=ann_path,
        report_path=report_path,
        metrics=metrics,
    )


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Train lightweight Random Forest and ANN classifiers."
    )
    parser.add_argument(
        "--mode",
        choices=["real", "demo"],
        default="real",
        help="Use 'real' SQLite telemetry or 'demo' synthetic demonstration data.",
    )
    parser.add_argument(
        "--demo-samples",
        type=int,
        default=180,
        help="Number of synthetic demo samples when --mode=demo.",
    )
    args = parser.parse_args()

    settings = get_settings()
    if args.mode == "demo":
        bundle = generate_synthetic_demo_dataset(n_samples=args.demo_samples)
        scope = "demo"
    else:
        eng = create_db_engine(settings.database_url)
        sf = create_session_factory(eng)
        try:
            with sf() as session:
                bundle = export_real_dataset(session)
        finally:
            eng.dispose()
        scope = "real"

    try:
        artifacts = train_and_evaluate(bundle, scope=scope)
    except InsufficientDataError as exc:
        print(f"Training refused ({scope}): {exc}", file=sys.stderr)
        return 2

    print(f"Trained {scope} models successfully:")
    print(f"  Random Forest: {artifacts.rf_path}")
    print(f"  ANN (MLP):     {artifacts.ann_path}")
    print(f"  Metrics JSON:  {artifacts.report_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
