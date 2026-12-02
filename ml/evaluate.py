"""Evaluation metrics, confusion matrix, and timing reports for trained models."""

from datetime import datetime, timezone
import json
from pathlib import Path
import time
from typing import Any

from sklearn.metrics import (
    accuracy_score,
    classification_report,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
)

from ml.preprocessing import SplitDataset

CLASS_ORDER = ["LOW", "MEDIUM", "HIGH"]


def evaluate_models(
    *,
    models: dict[str, Any],
    train_times_seconds: dict[str, float],
    split: SplitDataset,
    scope: str,
) -> dict[str, Any]:
    """Compute accuracy, macro precision/recall/F1, confusion matrix, and timings."""
    results: dict[str, Any] = {}
    present_labels = [
        lbl for lbl in CLASS_ORDER if lbl in set(split.y_train) | set(split.y_test)
    ]

    for name, model in models.items():
        t0 = time.perf_counter()
        preds = model.predict(split.X_test)
        infer_s = time.perf_counter() - t0

        acc = float(accuracy_score(split.y_test, preds))
        prec = float(
            precision_score(split.y_test, preds, average="macro", zero_division=0)
        )
        rec = float(recall_score(split.y_test, preds, average="macro", zero_division=0))
        macro_f1 = float(
            f1_score(split.y_test, preds, average="macro", zero_division=0)
        )
        per_class = classification_report(
            split.y_test,
            preds,
            labels=present_labels,
            output_dict=True,
            zero_division=0,
        )
        cm = confusion_matrix(split.y_test, preds, labels=present_labels).tolist()

        results[name] = {
            "accuracy": round(acc, 4),
            "precision_macro": round(prec, 4),
            "recall_macro": round(rec, 4),
            "macro_f1": round(macro_f1, 4),
            "per_class": per_class,
            "confusion_matrix_labels": present_labels,
            "confusion_matrix": cm,
            "training_time_seconds": round(train_times_seconds.get(name, 0.0), 6),
            "inference_time_seconds": round(infer_s, 6),
        }

    return {
        "scope": scope,
        "evaluated_at": datetime.now(timezone.utc).isoformat(),
        "train_samples": int(len(split.y_train)),
        "test_samples": int(len(split.y_test)),
        "train_distribution": split.train_distribution,
        "test_distribution": split.test_distribution,
        "overall_distribution": split.overall_distribution,
        "models": results,
        "limitation": (
            "Accuracy against threshold-derived labels measures agreement with the "
            "prototype threshold rules, not real-world biological decomposition accuracy."
        ),
    }


def save_evaluation_report(report: dict[str, Any], output_path: Path) -> Path:
    """Persist evaluation metrics to JSON."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
    return output_path
