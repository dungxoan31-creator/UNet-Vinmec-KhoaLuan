"""Unit tests for the PCOS Pattern Classifier service."""

import numpy as np
import pytest

from backend.services.pcos_classifier import (
    PCOSPatternClassifier,
    tensor_pcos_letterbox,
    withhold_pcos_suggestion,
)


def test_tensor_pcos_letterbox_shapes():
    gray = np.zeros((300, 400), dtype=np.uint8)
    t_gray = tensor_pcos_letterbox(gray, target_size=256)
    assert t_gray.shape == (1, 3, 256, 256)

    bgr = np.zeros((512, 512, 3), dtype=np.uint8)
    t_bgr = tensor_pcos_letterbox(bgr, target_size=256)
    assert t_bgr.shape == (1, 3, 256, 256)


def test_tensor_pcos_letterbox_invalid():
    with pytest.raises(ValueError, match="Expected nonempty uint8 image"):
        tensor_pcos_letterbox(np.zeros((0, 0), dtype=np.uint8))

    with pytest.raises(ValueError, match="Expected nonempty uint8 image"):
        tensor_pcos_letterbox(np.zeros((100, 100), dtype=np.float32))


def test_pcos_classifier_requires_an_explicit_candidate_checkpoint():
    img = np.random.randint(20, 200, (400, 500, 3), dtype=np.uint8)
    result = PCOSPatternClassifier().predict(img)

    assert result["status"] == "UNAVAILABLE"
    assert result["reason"] == "CHECKPOINT_NOT_CONFIGURED"
    assert result["research_use_only"] is True


def test_serving_singleton_names_verified_checkpoint_for_auto_routing():
    # Regression: an unconfigured singleton silently disabled follicle auto-routing.
    from backend.services.pcos_classifier import pcos_classifier

    assert pcos_classifier.checkpoint_path is not None
    assert pcos_classifier.checkpoint_path.name == "pcos_resnet34_borna_best.pth"
    assert pcos_classifier.checkpoint_path.parent.name == "pcos_classifier_borna_20261127"


def test_withhold_pcos_suggestion_withholds_predicted_pcos_and_normal():
    predicted_pcos = {
        "status": "PREDICTED",
        "suggested_label": "PCOS",
        "pcos_probability": 0.95,
        "normal_probability": 0.05,
    }
    withheld_pcos = withhold_pcos_suggestion(predicted_pcos)
    assert withheld_pcos is not None
    assert withheld_pcos["status"] == "ABSTAIN"
    assert withheld_pcos["suggested_label"] is None
    assert withheld_pcos["reason"] == "PCOM_OUTSIDE_CLINICAL_SCOPE"
    assert withheld_pcos["pcos_probability"] == 0.95

    predicted_normal = {
        "status": "PREDICTED",
        "suggested_label": "Normal",
        "pcos_probability": 0.10,
        "normal_probability": 0.90,
    }
    withheld_norm = withhold_pcos_suggestion(predicted_normal)
    assert withheld_norm is not None
    assert withheld_norm["status"] == "ABSTAIN"
    assert withheld_norm["suggested_label"] is None
    assert withheld_norm["reason"] == "PCOM_OUTSIDE_CLINICAL_SCOPE"

    unavailable = {"status": "UNAVAILABLE", "reason": "CLASSIFIER_BUSY"}
    assert withhold_pcos_suggestion(unavailable) == unavailable
    assert withhold_pcos_suggestion(None) is None
