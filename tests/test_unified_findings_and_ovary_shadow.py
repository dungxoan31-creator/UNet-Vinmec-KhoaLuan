"""Tests for the 7-tier label taxonomy, unified_findings, and ovary anatomy shadow."""

from __future__ import annotations

import numpy as np

from backend.core.label_taxonomy import LABEL_BY_CODE, LABEL_TAXONOMY, taxonomy_summary
from backend.services.ovary_anatomy_service import OvaryAnatomyShadow, compare_ovary_anatomy
from backend.services.unified_findings_service import build_unified_findings


def test_label_taxonomy_has_unique_codes_and_seven_tiers():
    summary = taxonomy_summary()
    codes = [item.code for item in LABEL_TAXONOMY]
    assert len(codes) == len(set(codes))
    assert len(summary["tiers"]) == 7
    assert "chocolate_cyst" in LABEL_BY_CODE
    assert "teratoma" in LABEL_BY_CODE
    assert LABEL_BY_CODE["doppler_not_assessed"].availability_status == "NOT_ASSESSED"
    assert LABEL_BY_CODE["ovary"].availability_status == "RESEARCH_ONLY"


def test_compare_ovary_anatomy_computes_containment_without_cropping():
    ovary_mask = np.zeros((512, 512), dtype=np.uint8)
    ovary_mask[100:300, 100:300] = 1

    inside_lesion = np.zeros((512, 512), dtype=np.uint8)
    inside_lesion[150:250, 150:250] = 1
    follicles = [{"center": [120, 120]}, {"center": [450, 450]}]

    res_in = compare_ovary_anatomy(ovary_mask, inside_lesion, follicles, pixel_spacing_mm=0.2)
    assert res_in["ovary_detected"] is True
    assert res_in["lesion_inside_ovary_ratio"] == 1.0
    assert res_in["outlier_lesion_warning"] is False
    assert res_in["follicles_total"] == 2
    assert res_in["follicles_inside_ovary"] == 1
    assert res_in["follicles_inside_ovary_ratio"] == 0.5
    assert res_in["ovary_d1_mm"] is not None

    outside_lesion = np.zeros((512, 512), dtype=np.uint8)
    outside_lesion[400:460, 400:460] = 1
    res_out = compare_ovary_anatomy(ovary_mask, outside_lesion, [])
    assert res_out["lesion_inside_ovary_ratio"] == 0.0
    assert res_out["outlier_lesion_warning"] is True


def test_ovary_shadow_with_engine_and_missing_checkpoint(tmp_path):
    import torch

    shadow = OvaryAnatomyShadow(checkpoint_path=tmp_path / "missing.pth")
    tensor = torch.zeros((1, 1, 512, 512), dtype=torch.float32)
    res_missing = shadow.analyze(tensor, np.zeros((512, 512), dtype=np.uint8))
    assert res_missing["status"] == "UNAVAILABLE"
    assert res_missing["shadow_only"] is True

    class _DummyEngine:
        def run_inference(self, *_args, **_kwargs):
            mask = np.zeros((512, 512), dtype=np.uint8)
            mask[120:320, 120:320] = 1
            return {"binary_mask_np": mask}

    shadow.engine = _DummyEngine()
    lesion_mask = np.zeros((512, 512), dtype=np.uint8)
    lesion_mask[160:240, 160:240] = 1
    res_ok = shadow.analyze(
        tensor,
        np.full((512, 512), 80, dtype=np.uint8),
        primary_mask=lesion_mask,
        follicle_items=[{"center": [200, 200]}, {"center": [480, 480]}],
        pixel_spacing_mm=0.1,
    )
    assert res_ok["status"] == "AVAILABLE"
    assert res_ok["ovary_detected"] is True
    assert res_ok["lesion_inside_ovary_ratio"] == 1.0
    assert res_ok["follicles_inside_ovary"] == 1
    assert res_ok["follicles_total"] == 2


def test_unified_findings_preserves_scope_withholding_and_unassessed_state():
    uf = build_unified_findings(
        iqa_report={"is_acceptable": True, "iqa_score": 0.9, "flags": []},
        measurements={"has_lesion": False, "total_lesions": 0, "follicles": {"count": 4, "count_in_range": None}},
        ai_diagnosis={"status": "ABSTAIN", "suggested_label": None, "reason": "LOW_CONFIDENCE_OR_MARGIN"},
        pcos_raw={"status": "PREDICTED", "suggested_label": "PCOS", "pcos_probability": 0.95},
        ovary_anatomy={"status": "AVAILABLE", "ovary_detected": True, "ovary_area_px": 12000},
        routed_model_key="follicle_unet",
    )
    assert uf["physician_confirmed"] is False
    assert uf["tier_1_image_quality"]["code"] == "diagnostic_quality"
    assert [s["code"] for s in uf["tier_2_anatomy_physiology"]["structures"]] == ["ovary", "follicle"]
    assert uf["tier_3_ovarian_morphology"]["code"] == "polycystic_ovarian_morphology"
    assert uf["tier_3_ovarian_morphology"]["details"]["withheld_reason"] == "PCOM_OUTSIDE_CLINICAL_SCOPE"
    assert uf["tier_6_typical_lesions"]["code"] == "indeterminate_pathology"
    assert uf["tier_7_doppler"]["code"] == "doppler_not_assessed"
