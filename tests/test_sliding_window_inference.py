"""
Tests for high-resolution patch-based / sliding-window inference and preprocessing.
Validates multi-scale inference, overlapping patch blending, and inverse letterbox coordinate recovery.
"""

import numpy as np
import pytest
import torch
import torch.nn as nn

from backend.services.inference_engine import InferenceEngine
from backend.services.preprocessor import UltrasoundPreprocessor


class DummyTinyModel(nn.Module):
    """Minimal dummy conv model for testing sliding-window spatial pipeline without downloading full weights."""

    def __init__(self):
        super().__init__()
        self.conv = nn.Conv2d(1, 1, kernel_size=3, padding=1)
        nn.init.constant_(self.conv.weight, 0.05)
        nn.init.constant_(self.conv.bias, 0.0)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.conv(x)


@pytest.fixture(name="dummy_engine")
def fixture_dummy_engine():
    engine = InferenceEngine(architecture="standard_unet")
    engine.model = DummyTinyModel().to("cpu")
    engine.device = "cpu"
    engine.la_mo_hinh_san_sang = True
    return engine


def test_preprocessor_supports_custom_high_resolution_target_size():
    """
    UltrasoundPreprocessor allows high-resolution targets (e.g. 1024x1024)
    and perfectly restores coordinates via inverse_letterbox_mask.
    """
    pre = UltrasoundPreprocessor(target_size=(512, 512))

    orig_h, orig_w = 600, 800
    dummy_img = (np.random.rand(orig_h, orig_w) * 255).astype(np.uint8)

    # 1. Standard 512x512
    tensor_512, pad_512, params_512, _ = pre.preprocess_for_inference(dummy_img)
    assert tensor_512.shape == (1, 1, 512, 512)
    assert pad_512.shape == (512, 512)

    # 2. High-res 1024x1024
    tensor_1024, pad_1024, params_1024, _ = pre.preprocess_for_inference(dummy_img, target_size=(1024, 1024))
    assert tensor_1024.shape == (1, 1, 1024, 1024)
    assert pad_1024.shape == (1024, 1024)

    # 3. Inverse mask coordinate recovery
    mask_1024 = np.zeros((1024, 1024), dtype=np.uint8)
    # Put a synthetic lesion in the center of the padded canvas
    mask_1024[400:600, 400:600] = 1

    restored = pre.inverse_letterbox_mask(mask_1024, params_1024)
    assert restored.shape == (orig_h, orig_w)
    assert restored.dtype == np.uint8
    assert restored.max() == 1


def test_forward_probabilities_sliding_window_output_shape_and_bounds(dummy_engine: InferenceEngine):
    """
    Sliding-window inference on 768x768 input using 512x512 patches with 25% overlap
    produces a smoothly blended 768x768 probability map with finite [0, 1] range.
    """
    # Create input of size (1, 1, 768, 768)
    input_tensor = torch.rand((1, 1, 768, 768), dtype=torch.float32)

    probs = dummy_engine.forward_probabilities_sliding_window(
        input_tensor,
        roi_size=(512, 512),
        overlap=0.25,
        blend_mode="gaussian",
    )

    assert isinstance(probs, np.ndarray)
    assert probs.shape == (768, 768)
    assert np.isfinite(probs).all()
    assert (probs >= 0.0).all() and (probs <= 1.0).all()


def test_run_inference_sliding_window_pipeline(dummy_engine: InferenceEngine):
    """
    End-to-end run_inference with sliding_window=True executes without errors
    and generates compliant measurements and RLE mask.
    """
    pre = UltrasoundPreprocessor()
    dummy_img = (np.random.rand(600, 800) * 200).astype(np.uint8)

    # Preprocess at 768x768
    tensor_768, padded_768, _, _ = pre.preprocess_for_inference(dummy_img, target_size=(768, 768))

    res = dummy_engine.run_inference(
        tensor_512=tensor_768,
        padded_gray=padded_768,
        pixel_spacing_mm=0.1,
        sliding_window=True,
        sliding_overlap=0.25,
        sliding_roi_size=(512, 512),
    )

    assert "rle_mask" in res
    assert "measurements" in res
    assert "confidence_score" in res
    assert res["binary_mask_np"].shape == (768, 768)
