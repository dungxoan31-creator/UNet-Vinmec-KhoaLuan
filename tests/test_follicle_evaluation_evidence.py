"""Count agreement cannot establish follicle detection or lesion-mask semantics."""

import hashlib

import cv2
import numpy as np
import pytest

from scripts.evaluate_follicle_instances import count_instance_matches
from scripts.run_follicle_shadow import (
    audit_split,
    has_disjoint_manifest_ids,
    validate_independent_intake,
    validate_independent_ovary_assessment,
)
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


def test_shadow_manifest_audit_rejects_duplicates_and_missing_patient_ids(tmp_path):
    image = tmp_path / "image.png"
    assert cv2.imwrite(str(image), np.arange(100, dtype=np.uint8).reshape(10, 10))
    left = {"image_path": str(image), "patient_id": ""}
    right = {**left, "patient_id": "pseudonym-a"}
    audit = audit_split([left], [right])
    assert audit["test_images_with_byte_match"] == 1
    assert audit["test_images_with_decoded_pixel_match"] == 1
    assert audit["test_rows_without_patient_id"] == 1
    assert not has_disjoint_manifest_ids([audit])


def test_independent_intake_requires_attestations_and_checks_instance_count(tmp_path):
    image = tmp_path / "image.png"
    mask = tmp_path / "instances.png"
    assert cv2.imwrite(str(image), np.zeros((16, 16), dtype=np.uint8))
    labels = np.zeros((16, 16), dtype=np.uint16)
    labels[2:5, 2:5] = 1
    assert cv2.imwrite(str(mask), labels)
    row = {
        "case_id": "synthetic-case",
        "patient_id": "synthetic-participant",
        "patient_identity_status": "VERIFIED",
        "encounter_id": "synthetic-encounter",
        "laterality": "L",
        "source_collection": "synthetic-fixture",
        "physician_review_ref": "test-attestation",
        "image_path": str(image),
        "image_sha256": hashlib.sha256(image.read_bytes()).hexdigest(),
        "instance_path": str(mask),
        "instance_mask_sha256": hashlib.sha256(mask.read_bytes()).hexdigest(),
        "follicle_count": "1",
    }
    assert validate_independent_intake([row]) == 1
    with pytest.raises(ValueError, match="required source or review metadata"):
        validate_independent_intake([{**row, "physician_review_ref": ""}])
    with pytest.raises(ValueError, match="reference count"):
        validate_independent_intake([{**row, "follicle_count": "0"}])
    with pytest.raises(ValueError, match="have been supplied"):
        validate_independent_intake([])


def test_independent_ovary_assessment_intake_validates_fields_and_reference(tmp_path):
    image = tmp_path / "ovary_img.png"
    assert cv2.imwrite(str(image), np.zeros((32, 32), dtype=np.uint8))
    row = {
        "patient_id": "PID-TEST-001",
        "patient_identity_status": "VERIFIED",
        "encounter_id": "ENC-001",
        "laterality": "L",
        "source_collection": "vinmec_independent_cohort",
        "ultrasound_route": "transvaginal",
        "image_path": str(image),
        "image_sha256": hashlib.sha256(image.read_bytes()).hexdigest(),
        "reference_normal_status": "NORMAL",
        "reference_pcom_status": "NOT_PCOM",
        "adjudicated_review_ref": "DOC-REV-001",
    }
    assert validate_independent_ovary_assessment([row]) == 1
    # Also dispatches via validate_independent_intake when headers match
    assert validate_independent_intake([row]) == 1

    with pytest.raises(ValueError, match="No independently sourced ovary assessment records"):
        validate_independent_ovary_assessment([])

    with pytest.raises(ValueError, match="required clinical or reference metadata is missing"):
        validate_independent_ovary_assessment([{**row, "reference_pcom_status": ""}])

    with pytest.raises(ValueError, match="patient_identity_status must be VERIFIED"):
        validate_independent_ovary_assessment([{**row, "patient_identity_status": "UNVERIFIED"}])

    with pytest.raises(ValueError, match="laterality must be explicit"):
        validate_independent_ovary_assessment([{**row, "laterality": "UNKNOWN"}])
