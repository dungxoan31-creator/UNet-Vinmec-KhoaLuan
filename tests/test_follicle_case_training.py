"""Input/provenance checks for the isolated research trainer; no GPU training."""

import json

import cv2
import numpy as np
import pytest

from ai_training.finetune_follicle_case import load_confirmed_pair, load_initial_metadata, score_mask, sha256


def make_pair(tmp_path, mask):
    image_path, mask_path = tmp_path / "image.png", tmp_path / "mask.png"
    cv2.imwrite(str(image_path), np.zeros((24, 36, 3), np.uint8))
    cv2.imwrite(str(mask_path), mask)
    confirmation_path = tmp_path / "confirmation.json"
    confirmation_path.write_text(
        json.dumps(
            {
                "status": "CLINICIAN_CONFIRMED_AS_REPORTED_BY_USER",
                "image_sha256": sha256(image_path),
                "mask_sha256": sha256(mask_path),
            }
        )
    )
    return image_path, mask_path, confirmation_path


def test_confirmed_pair_requires_exact_semantic_encoding_and_hash_binding(tmp_path):
    mask = np.zeros((24, 36), np.uint8)
    mask[3:12, 5:15] = 255
    paths = make_pair(tmp_path, mask)
    _, actual, _ = load_confirmed_pair(*paths)
    assert np.array_equal(mask, actual)
    cv2.imwrite(str(paths[0]), np.ones((24, 36, 3), np.uint8))
    with pytest.raises(ValueError, match="bound"):
        load_confirmed_pair(*paths)


@pytest.mark.parametrize(
    "bad_mask",
    [
        np.ones((24, 36), np.uint8),
        np.full((24, 36), 128, np.uint8),
        np.zeros((24, 36), np.uint8),
        np.full((24, 36), 255, np.uint16),
        np.full((24, 36, 3), 255, np.uint8),
        np.full((23, 36), 255, np.uint8),
    ],
)
def test_rejects_nonconforming_source_masks(tmp_path, bad_mask):
    with pytest.raises(ValueError):
        load_confirmed_pair(*make_pair(tmp_path, bad_mask))


def test_pending_review_is_not_research_confirmation(tmp_path):
    paths = make_pair(tmp_path, np.full((24, 36), 255, np.uint8))
    confirmation = json.loads(paths[2].read_text())
    confirmation["status"] = "PENDING_EXPERT_REVIEW"
    paths[2].write_text(json.dumps(confirmation))
    with pytest.raises(ValueError, match="confirmation"):
        load_confirmed_pair(*paths)


def test_initialization_metadata_checks_hash_and_scse(tmp_path):
    checkpoint = tmp_path / "weights.pth"
    checkpoint.write_bytes(b"test checkpoint bytes")
    metadata = {
        "architecture": "U-Net++ ResNet34 scSE",
        "best_checkpoint": "Z:\\previous\\weights.pth",
        "best_checkpoint_sha256": sha256(checkpoint),
        "gray_normalization": {"mean": 0.449, "std": 0.226},
        "threshold": 0.4,
    }
    metadata_path = tmp_path / "run_config.json"
    metadata_path.write_text(json.dumps(metadata))
    resolved, _, mean, std, threshold = load_initial_metadata(metadata_path)
    assert resolved == checkpoint
    assert (mean, std, threshold) == (0.449, 0.226, 0.4)
    checkpoint.write_bytes(b"modified")
    with pytest.raises(ValueError, match="checksum"):
        load_initial_metadata(metadata_path)
    metadata["architecture"] = "U-Net++ ResNet34"
    metadata_path.write_text(json.dumps(metadata))
    with pytest.raises(ValueError, match="scSE"):
        load_initial_metadata(metadata_path)


def test_reference_count_is_derived_from_pixels():
    mask = np.zeros((60, 90), np.uint8)
    cv2.circle(mask, (15, 25), 8, 255, -1)
    cv2.circle(mask, (60, 25), 8, 255, -1)
    result = score_mask(mask, mask)
    assert result["reference_region_count"] == result["predicted_region_count"] == 2
    assert result["dice"] == result["iou"] == 1
