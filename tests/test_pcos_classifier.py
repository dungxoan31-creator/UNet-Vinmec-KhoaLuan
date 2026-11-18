"""Unit tests for the PCOS Pattern Classifier service."""

import numpy as np
import pytest

from backend.services.pcos_classifier import PCOSPatternClassifier, tensor_pcos_letterbox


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
