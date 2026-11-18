"""Test suite for R8 (P2): 30 mm boundary condition in CDSS and report/inference context."""

import numpy as np
import pytest
import torch

from backend.services.cdss_engine import CDSSReasoningEngine
from backend.services.inference_engine import InferenceEngine
from backend.services.report_generator import MedicalReportGenerator, build_structured_findings_report


def _ca_benh_nang_noan(duong_kinh_mm: float) -> dict:
    return {
        "assessment_source": "clinician",
        "modality": "ultrasound_2d",
        "ultrasound_exam_complete": True,
        "max_diameter_mm": duong_kinh_mm,
        "locules_count": 1,
        "has_solid_component": False,
        "papillary_projections_count": 0,
        "fluid_echogenicity": "anechoic",
        "acoustic_shadowing": False,
        "wall_irregular": False,
        "color_score": 1,
        "has_ascites": False,
        "has_peritoneal_nodules": False,
        "physiologic_lesion_type": "follicle",
        "physiologic_morphology_confirmed": True,
    }


def _ca_benh_nang_don_gian(duong_kinh_mm: float) -> dict:
    return {
        "assessment_source": "clinician",
        "modality": "ultrasound_2d",
        "ultrasound_exam_complete": True,
        "max_diameter_mm": duong_kinh_mm,
        "locules_count": 1,
        "has_solid_component": False,
        "papillary_projections_count": 0,
        "fluid_echogenicity": "anechoic",
        "acoustic_shadowing": False,
        "wall_irregular": False,
        "color_score": 1,
        "has_ascites": False,
        "has_peritoneal_nodules": False,
    }


def test_follicle_boundary_29_9mm_matches_orads_1():
    engine = CDSSReasoningEngine()
    result = engine.danh_gia_ca_benh(_ca_benh_nang_noan(29.9), {"is_premenopausal": True})
    assert result["status"] == "RULE_MATCHED"
    assert result["orads_stratification"]["category"] == "O-RADS 1"


def test_follicle_boundary_30_0mm_matches_orads_1_per_acr():
    engine = CDSSReasoningEngine()
    result = engine.danh_gia_ca_benh(_ca_benh_nang_noan(30.0), {"is_premenopausal": True})
    assert result["status"] == "RULE_MATCHED"
    assert result["orads_stratification"]["category"] == "O-RADS 1"
    assert result["implementation_policy"]["version"] == "acr-follicle-le30-v4"
    assert result["implementation_policy"]["diameter_rule_mm"] == "0 < diameter <= 30"


def test_boundary_30_1mm_evaluates_simple_cyst_without_dead_zone():
    engine = CDSSReasoningEngine()
    # At 30.1 mm, simple cyst descriptors should match O-RADS 2
    result = engine.danh_gia_ca_benh(_ca_benh_nang_don_gian(30.1), {"is_premenopausal": True})
    assert result["status"] == "RULE_MATCHED"
    assert result["orads_stratification"]["category"] == "O-RADS 2"


@pytest.mark.parametrize(
    "duong_kinh,tien_man_kinh,expected",
    [
        (30.0, True, "O-RADS 1"),
        (12.0, True, "O-RADS 1"),
        (30.0, False, "O-RADS 2"),
        (12.0, False, "O-RADS 2"),
        (30.1, False, "O-RADS 2"),
        (99.9, False, "O-RADS 2"),
        (100.0, True, "O-RADS 3"),
        (100.0, False, "O-RADS 3"),
    ],
)
def test_simple_cyst_follows_acr_menopausal_branches(duong_kinh, tien_man_kinh, expected):
    result = CDSSReasoningEngine().danh_gia_ca_benh(
        _ca_benh_nang_don_gian(duong_kinh), {"is_premenopausal": tien_man_kinh}
    )
    assert result["status"] == "RULE_MATCHED"
    assert result["orads_stratification"]["category"] == expected


@pytest.mark.parametrize("context", [None, {}, {"is_premenopausal": None}, {"is_premenopausal": "yes"}])
def test_simple_cyst_le_30mm_without_menopausal_status_is_insufficient(context):
    result = CDSSReasoningEngine().danh_gia_ca_benh(_ca_benh_nang_don_gian(30.0), context)
    assert result["status"] == "INSUFFICIENT_DATA"
    assert result["orads_stratification"]["category"] is None
    assert result["orads_stratification"]["missing_fields"] == ["patient_context.is_premenopausal"]


def test_simple_cyst_between_30_and_100mm_needs_no_menopausal_status():
    result = CDSSReasoningEngine().danh_gia_ca_benh(_ca_benh_nang_don_gian(45.0), None)
    assert result["orads_stratification"]["category"] == "O-RADS 2"


class _DummyModel(torch.nn.Module):
    def __init__(self, logits_val: float = 0.0):
        super().__init__()
        self.logits_val = logits_val

    def forward(self, x):
        return torch.full((x.shape[0], 1, 512, 512), self.logits_val, dtype=torch.float32, device=x.device)


def test_inference_engine_predict_output_includes_mask_confidence_semantics():
    engine = InferenceEngine(architecture="standard_unet", device="cpu")
    engine.model = _DummyModel(logits_val=2.0)
    engine.la_mo_hinh_san_sang = True
    dummy_input = torch.zeros((1, 1, 512, 512), dtype=torch.float32)
    dummy_gray = np.zeros((512, 512), dtype=np.uint8)

    output = engine.predict(dummy_input, dummy_gray)
    assert "mask_pixel_confidence" in output
    assert "confidence_score" in output
    assert output["mask_pixel_confidence"] == output["confidence_score"]
    assert output.get("score_type") == "mean_mask_pixel_probability_uncalibrated"


def test_report_generator_contains_mask_confidence_clarification():
    # Verify structured report text includes the clarification
    report_text = build_structured_findings_report({})
    expected_clause = "Độ tin cậy U-Net đo chất lượng đường viền phân đoạn pixel; không phải xác suất ác tính (malignancy probability)."
    assert expected_clause in report_text

    # Verify PDF generator normalized data includes the clarification
    generator = MedicalReportGenerator()
    norm = generator._normalize_report_data({"patientId": "PID-TEST"})
    assert norm.get("cdss_explanation") == expected_clause
