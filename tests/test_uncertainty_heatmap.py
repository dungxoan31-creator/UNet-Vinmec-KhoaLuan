import numpy as np


def test_run_inference_keeps_uncertainty_metadata_without_heatmap(monkeypatch):
    from backend.services.inference_engine import InferenceEngine

    engine = object.__new__(InferenceEngine)
    engine.threshold = 0.5
    engine.device = "cpu"
    engine.model_checksum = None
    probabilities = np.full((512, 512), 0.1, dtype=np.float32)
    mat_na_rong = np.zeros((512, 512), dtype=np.uint8)

    monkeypatch.setattr(InferenceEngine, "forward_probabilities", lambda self, _tensor: probabilities)
    monkeypatch.setattr(InferenceEngine, "post_process_mask", lambda self, _probs: mat_na_rong)
    monkeypatch.setattr(
        InferenceEngine,
        "tinh_do_bat_dinh",
        lambda self, _probs, _mask: {
            "entropy_score": 0.0,
            "uncertainty_level": "LOW",
            "is_uncertain": False,
        },
    )
    monkeypatch.setattr(InferenceEngine, "_chuan_hoa_khoang_cach_diem_anh", staticmethod(lambda _spacing: None))
    monkeypatch.setattr(
        InferenceEngine,
        "trich_xuat_danh_sach_caliper_va_danh_sach_phep_do",
        lambda self, _mask, pixel_spacing_mm=None, **_kwargs: {"has_lesion": False, "lesions": []},
    )
    monkeypatch.setattr(InferenceEngine, "mask_to_rle", lambda self, _mask: {"counts": [512 * 512]})
    monkeypatch.setattr(InferenceEngine, "sinh_base64_lop_phu", lambda self, *_args: None)

    result = engine.run_inference(None, np.zeros((512, 512), dtype=np.uint8))

    assert result["uncertainty"]["uncertainty_level"] == "LOW"
    assert "uncertainty_map_png" not in result
