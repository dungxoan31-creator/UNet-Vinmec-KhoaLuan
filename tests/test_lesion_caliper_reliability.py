"""Lesion caliper reliability flag on the served engine; synthetic probability maps only."""

import cv2
import numpy as np
import pytest
import torch


@pytest.mark.parametrize(("inside_probability", "expected"), [(0.99, "AUTO_CALIPER_ACCEPTABLE"), (0.6, "MANUAL_CALIPER_RECOMMENDED")])
def test_reliability_flag_follows_mask_confidence(monkeypatch, inside_probability, expected):
    from backend.app.config import model_registry

    engine = model_registry.lay_bo_chuyen_doi_chinh().engine
    probs = np.full((512, 512), 0.01, dtype=np.float32)
    cv2.circle(probs, (256, 256), 80, float(inside_probability), -1)
    monkeypatch.setattr(engine, "forward_probabilities", lambda _tensor: probs)
    result = engine.run_inference(torch.zeros((1, 1, 512, 512)), np.zeros((512, 512), dtype=np.uint8))
    assert result["measurements"]["lesion_caliper_reliability"]["status"] == expected
