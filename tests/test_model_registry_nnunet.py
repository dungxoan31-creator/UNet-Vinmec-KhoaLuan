"""Test suite for P2: NNUNetAdapter in backend/services/model_service.py."""

import os

import numpy as np
import pytest
import torch

from backend.services.model_service import NNUNetAdapter, SoDangKyMoHinh


def test_nnunet_adapter_init():
    adapter = NNUNetAdapter()
    assert adapter.name == "nnU-Net 2D PlainConvUNet"
    assert adapter.version == "2.0.0"
    assert "PlainConvUNet 2D" in adapter.architecture
    assert adapter.is_loaded is False


def test_model_registry_registers_nnunet_and_keeps_primary():
    registry = SoDangKyMoHinh.__new__(SoDangKyMoHinh)
    registry.adapters = {}
    registry.khoa_mo_hinh_chinh = "attention_unet"
    registry.register_adapter("nnunet", NNUNetAdapter())

    assert "nnunet" in registry.adapters
    adapter = registry.get_adapter("nnunet")
    assert isinstance(adapter, NNUNetAdapter)
    assert adapter.is_loaded is False


def test_nnunet_load_weights_missing_path():
    adapter = NNUNetAdapter()
    loaded = adapter.tai_trong_so("/path/does/not/exist/model.safetensors")
    assert loaded is False
    assert adapter.is_loaded is False
    assert adapter.CHE_DO_BO_CHUYEN_DOI == "FALLBACK_TO_PRIMARY_MODEL"


def test_nnunet_load_weights_and_predict_real_checkpoint():
    adapter = NNUNetAdapter(device="cpu")
    checkpoint_path = adapter.duong_dan_trong_so_mac_dinh

    if not os.path.isfile(checkpoint_path):
        pytest.skip(f"Checkpoint not found at {checkpoint_path}")

    # Load weights
    loaded = adapter.tai_trong_so(checkpoint_path, device="cpu")
    assert loaded is True
    assert adapter.is_loaded is True
    assert adapter.checksum is not None
    assert len(adapter.checksum) == 64

    info = adapter.get_info()
    assert info["is_loaded"] is True
    assert info["checksum"] == adapter.checksum
    assert info["threshold"] == 0.5

    # Run inference
    dummy_tensor = torch.zeros(1, 1, 512, 512, dtype=torch.float32)
    dummy_gray = np.zeros((512, 512), dtype=np.uint8)

    result = adapter.predict(
        tensor_512=dummy_tensor,
        padded_gray=dummy_gray,
        pixel_spacing_mm=0.1,
    )

    assert "mask" in result
    assert "confidence" in result
    assert "processing_time_ms" in result
    assert result["model_name"] == "nnunet_2d"

    mat_na = result["mask"]
    assert isinstance(mat_na, np.ndarray)
    assert mat_na.shape == (512, 512)
    assert mat_na.dtype == np.uint8
    assert set(np.unique(mat_na)).issubset({0, 1})
    assert isinstance(result["confidence"], float)
    assert 0.0 <= result["confidence"] <= 1.0
    assert result["processing_time_ms"] >= 0


def test_nnunet_fallback_when_not_loaded():
    class DummyFallbackEngine:
        def run_inference(self, *args, **kwargs):
            return {
                "provenance": {},
                "confidence_score": 0.95,
                "rle_mask": {"counts": [512 * 512], "shape": [512, 512]},
            }

    adapter = NNUNetAdapter(fallback_engine=DummyFallbackEngine())
    assert adapter.is_loaded is False

    dummy_tensor = torch.zeros(1, 1, 512, 512, dtype=torch.float32)
    dummy_gray = np.zeros((512, 512), dtype=np.uint8)

    res = adapter.predict(dummy_tensor, dummy_gray)
    assert res["provenance"]["requested_model_name"] == adapter.name
    assert res["provenance"]["adapter_mode"] == "FALLBACK_TO_PRIMARY_MODEL"
