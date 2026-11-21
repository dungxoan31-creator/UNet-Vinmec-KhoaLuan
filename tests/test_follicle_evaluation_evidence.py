"""Count agreement cannot establish follicle detection or lesion-mask semantics."""

import numpy as np
import pytest

from scripts.evaluate_follicle_instances import count_instance_matches
from scripts.run_independent_validation import _follicle_evaluation_metrics


def test_instance_matching_penalizes_splits_merges_and_disjoint_masks():
    contiguous = np.array([[1, 1, 1, 1, 0, 0]], dtype=np.uint16)
    split = np.array([[2, 2, 8, 8, 0, 0]], dtype=np.uint16)
    disjoint = np.array([[0, 0, 0, 0, 1, 1]], dtype=np.uint16)
    assert count_instance_matches(split, contiguous) == (1, 2, 1)
    assert count_instance_matches(contiguous, split) == (1, 1, 2)
    assert count_instance_matches(contiguous, disjoint) == (0, 1, 1)
    assert count_instance_matches(np.zeros_like(split), split) == (0, 0, 2)


def test_missing_physician_counts_only_reports_unconfirmed_mask_proxy():
    metrics = _follicle_evaluation_metrics([3, 1], [2, 1], [None, None])
    assert metrics["follicle_count_mae"] is None
    assert metrics["follicle_detection_f1"] is None
    assert metrics["physician_reference_count"] == 0
    assert metrics["physician_reference_coverage"] == 0
    assert metrics["status"] == "INSUFFICIENT_COUNT_REFERENCE_EVIDENCE"
    assert metrics["unconfirmed_mask_region_count_mae"] == 0.5


@pytest.mark.parametrize(
    "invalid", [True, False, np.bool_(True), -1, 1.5, float("nan"), float("inf"), "", "unknown", "-2", "3.2"]
)
def test_invalid_physician_counts_do_not_become_clinical_evidence(invalid):
    metrics = _follicle_evaluation_metrics([2], [2], [invalid])
    assert metrics["follicle_count_mae"] is None
    assert metrics["physician_reference_count"] == 0
    assert metrics["follicle_detection_f1"] is None


def test_count_only_reference_never_fabricates_detection_f1():
    # Equal counts may describe entirely different regions.
    metrics = _follicle_evaluation_metrics([3, 0, 5], [1, 2, 2], ["3", 0.0, np.int64(3)])
    assert metrics["follicle_count_mae"] == pytest.approx(2 / 3)
    assert metrics["physician_reference_count"] == 3
    assert metrics["physician_reference_coverage"] == 1
    assert metrics["status"] == "COUNT_REFERENCE_ONLY"
    assert metrics["follicle_detection_f1"] is None
    assert metrics["detection_evaluation_status"] == "UNAVAILABLE_WITHOUT_INSTANCE_MATCHES"


def test_partial_reference_coverage_is_explicit():
    metrics = _follicle_evaluation_metrics([2, 9], [1, 1], [1, None])
    assert metrics["follicle_count_mae"] == 1
    assert metrics["physician_reference_coverage"] == 0.5
    assert metrics["status"] == "INSUFFICIENT_COUNT_REFERENCE_EVIDENCE"


def test_empty_evaluation_has_no_zero_performance_claim():
    metrics = _follicle_evaluation_metrics([], [], [])
    assert metrics["follicle_count_mae"] is None
    assert metrics["unconfirmed_mask_region_count_mae"] is None
    assert metrics["follicle_detection_f1"] is None
