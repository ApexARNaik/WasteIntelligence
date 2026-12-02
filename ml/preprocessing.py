"""Chronological splitting, class distribution reporting, and sufficiency checks."""

from collections import Counter
from dataclasses import dataclass

import numpy as np

from ml.export_dataset import DatasetBundle

MIN_SAMPLES_FOR_TRAINING = 30
MIN_TEST_SAMPLES = 6
MIN_DISTINCT_CLASSES = 2


class InsufficientDataError(ValueError):
    """Raised when real data is too small or lacks class diversity for model training."""


@dataclass(frozen=True)
class SplitDataset:
    """Chronological train/test split with class distribution summaries."""

    X_train: np.ndarray
    X_test: np.ndarray
    y_train: np.ndarray
    y_test: np.ndarray
    train_distribution: dict[str, int]
    test_distribution: dict[str, int]
    overall_distribution: dict[str, int]


def chronological_train_test_split(
    bundle: DatasetBundle,
    *,
    train_ratio: float = 0.8,
    min_samples: int = MIN_SAMPLES_FOR_TRAINING,
) -> SplitDataset:
    """Split dataset chronologically and validate sample count and class diversity."""
    n_total = len(bundle.labels)
    overall_dist = dict(Counter(bundle.labels.tolist()))

    if n_total < min_samples:
        raise InsufficientDataError(
            f"Insufficient calibrated samples for training: {n_total} < {min_samples}"
        )

    if len(overall_dist) < MIN_DISTINCT_CLASSES:
        raise InsufficientDataError(
            f"Insufficient class diversity: found classes {list(overall_dist.keys())}, "
            f"need at least {MIN_DISTINCT_CLASSES}"
        )

    split_idx = int(n_total * train_ratio)
    if split_idx < 1 or (n_total - split_idx) < MIN_TEST_SAMPLES:
        raise InsufficientDataError(
            f"Chronological split produced too few test samples ({n_total - split_idx})"
        )

    X_train = bundle.features[:split_idx]
    X_test = bundle.features[split_idx:]
    y_train = bundle.labels[:split_idx]
    y_test = bundle.labels[split_idx:]

    train_dist = dict(Counter(y_train.tolist()))
    test_dist = dict(Counter(y_test.tolist()))

    if len(train_dist) < MIN_DISTINCT_CLASSES:
        raise InsufficientDataError(
            f"Training split lacks class diversity: {train_dist}"
        )

    return SplitDataset(
        X_train=X_train,
        X_test=X_test,
        y_train=y_train,
        y_test=y_test,
        train_distribution=train_dist,
        test_distribution=test_dist,
        overall_distribution=overall_dist,
    )
