"""Builds the structured 7-tier ``unified_findings`` payload for inference responses.

Combines verified model/rule outputs without conflating technical availability,
clinical validation status, or physician confirmation. Unassessed tiers remain
explicitly ``NOT_ASSESSED`` or ``MISSING_DATA``—never coerced to negative/normal.
"""

from __future__ import annotations

from typing import Any

from backend.core.label_taxonomy import LABEL_BY_CODE
from backend.services.assessment_suggestion_service import (
    evaluate_clinical_morphology,
    evaluate_suggested_echo_features,
)

_IOTA_TO_TIER4_CODE = {
    "Nang đơn thùy dịch trong": "unilocular",
    "Nang đơn thùy": "unilocular",
    "Nang nhiều thùy": "multilocular",
    "Nang đơn thùy có phần đặc": "unilocular_solid",
    "Nang nhiều thùy có phần đặc": "multilocular_solid",
    "Khối u đặc": "solid",
}

_ECHO_CHIP_TO_TIER5_CODE = {
    "Thành mỏng, nhẵn": "smooth_wall",
    "Thành không đều": "irregular_wall",
    "Có vách": "septation",
    "Phản âm bên trong": "mixed_echogenicity",
    "Bóng cản âm": "acoustic_shadowing",
}


def _entry(code: str, *, detected: bool | None = None, details: dict[str, Any] | None = None) -> dict[str, Any]:
    spec = LABEL_BY_CODE[code]
    return {
        "code": spec.code,
        "name_vi": spec.name_vi,
        "tier": spec.tier,
        "availability_status": spec.availability_status,
        "clinical_validation_status": spec.validation_status,
        "physician_confirmed": False,
        "detected": detected,
        "details": details or {},
    }


def build_unified_findings(
    *,
    iqa_report: dict[str, Any] | None = None,
    measurements: dict[str, Any] | None = None,
    ai_diagnosis: dict[str, Any] | None = None,
    pcos_raw: dict[str, Any] | None = None,
    ovary_anatomy: dict[str, Any] | None = None,
    auto_assessment: dict[str, Any] | None = None,
    routed_model_key: str | None = None,
    coexisting_follicles: dict[str, Any] | None = None,
    non_ovarian_check: dict[str, Any] | None = None,
    workbook_check: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Assemble the canonical 7-tier summary for a single inference run."""
    # Tầng 1 — Chất lượng ảnh
    iqa = iqa_report if isinstance(iqa_report, dict) else {}
    non_ov = non_ovarian_check if isinstance(non_ovarian_check, dict) else {}
    if non_ov.get("status") == "AVAILABLE" and non_ov.get("non_ovarian_detected") is True:
        t1_code = "non_ovarian_image"
    elif iqa.get("is_acceptable") is True:
        t1_code = "diagnostic_quality"
    elif iqa.get("is_acceptable") is False:
        t1_code = "poor_quality"
    else:
        t1_code = "uncertain_image"

    non_ov_summary: Any = "NOT_ASSESSED"
    if non_ov.get("status") == "AVAILABLE":
        non_ov_summary = {
            "status": "AVAILABLE",
            "non_ovarian_detected": bool(non_ov.get("non_ovarian_detected")),
            "non_ovarian_probability": non_ov.get("non_ovarian_probability"),
            "warning_only": True,
            "clinical_validation_status": "TECHNICAL_VALIDATION_ONLY",
        }
    elif non_ov.get("status"):
        non_ov_summary = {"status": non_ov.get("status"), "reason": non_ov.get("reason")}

    tier_1 = {
        **_entry(
            t1_code,
            detected=True,
            details={
                "iqa_score": iqa.get("iqa_score"),
                "flags": iqa.get("flags", []),
                "non_ovarian_probability": non_ov.get("non_ovarian_probability"),
            },
        ),
        "non_ovarian_ultrasound_check": non_ov_summary,
    }

    # Tầng 2 — Giải phẫu & sinh lý
    meas = measurements if isinstance(measurements, dict) else {}
    follicles = meas.get("follicles") if isinstance(meas.get("follicles"), dict) else {}
    follicle_count = follicles.get("count") if isinstance(follicles.get("count"), int) else None
    follicle_in_range = follicles.get("count_in_range")
    follicle_source = "primary_or_routed"
    if (
        (follicle_count is None or follicle_count == 0)
        and isinstance(coexisting_follicles, dict)
        and isinstance(coexisting_follicles.get("count"), int)
        and coexisting_follicles.get("count", 0) > 0
    ):
        follicle_count = coexisting_follicles["count"]
        follicle_in_range = coexisting_follicles.get("count_in_range")
        follicle_source = "coexisting_follicle_unet"
    has_lesion = bool(meas.get("has_lesion"))
    total_lesions = int(meas.get("total_lesions") or 0)

    tier_2_structures: list[dict[str, Any]] = []
    if isinstance(ovary_anatomy, dict) and ovary_anatomy.get("status") == "AVAILABLE":
        tier_2_structures.append(
            _entry(
                "ovary",
                detected=bool(ovary_anatomy.get("ovary_detected")),
                details={
                    "ovary_area_px": ovary_anatomy.get("ovary_area_px"),
                    "follicles_inside_ovary_ratio": ovary_anatomy.get("follicles_inside_ovary_ratio"),
                    "lesion_inside_ovary_ratio": ovary_anatomy.get("lesion_inside_ovary_ratio"),
                    "outlier_lesion_warning": ovary_anatomy.get("outlier_lesion_warning"),
                    "shadow_only": True,
                },
            )
        )
    if follicle_count is not None and follicle_count > 0:
        tier_2_structures.append(
            _entry(
                "follicle",
                detected=True,
                details={
                    "count": follicle_count,
                    "detected_region_count": follicle_count,
                    "confirmed_follicle_count": None,
                    "count_in_range_2_9mm": follicle_in_range,
                    "region_semantics": follicles.get("region_semantics", "UNCONFIRMED"),
                    "source": follicle_source,
                },
            )
        )

    # Tầng 3 — Hình thái buồng trứng (không biến lỗi/chưa đánh giá thành bình thường; không xuất PCOS lâm sàng)
    # Bảo toàn an toàn: không để PCOM/bình thường ghi đè tổn thương nghi ác tính hoặc tổn thương khu trú thật sự.
    diag = ai_diagnosis if isinstance(ai_diagnosis, dict) else {}
    diag_label = diag.get("suggested_label") if diag.get("status") == "PREDICTED" else None
    malignant_or_suspicious = diag_label in {
        "high_grade_serous_cystadenocarcinoma",
        "suspected_ovarian_malignancy",
        "serous_carcinoma",
        "mucinous_carcinoma",
        "endometrioid_carcinoma",
        "clear_cell_carcinoma",
        "suspected_borderline_tumor",
        "suspected_serous_borderline_tumor",
        "suspected_mucinous_borderline_tumor",
    }
    pcos_prob = pcos_raw.get("pcos_probability") if isinstance(pcos_raw, dict) else None
    follicle_model_active = routed_model_key == "follicle_unet"
    # When follicle_unet is the routed model, InferenceEngine marks every segmented follicle contour in
    # measurements["has_lesion"]; treat those contours as follicle regions unless a malignant/suspicious
    # diagnosis was predicted.
    true_focal_lesion = malignant_or_suspicious or (has_lesion and not follicle_model_active)
    ovary_inside_count = (
        ovary_anatomy.get("follicles_inside_ovary")
        if isinstance(ovary_anatomy, dict) and ovary_anatomy.get("status") == "AVAILABLE"
        else None
    )

    if true_focal_lesion:
        tier_3 = _entry(
            "ovarian_lesion",
            detected=True,
            details={
                "total_lesions": total_lesions,
                "routed_model": routed_model_key or "primary",
                "malignant_priority_guard": malignant_or_suspicious,
            },
        )
    elif follicle_model_active or (isinstance(pcos_prob, (int, float)) and pcos_prob >= 0.9):
        tier_3 = {
            **_entry(
                "polycystic_ovarian_morphology",
                detected=None,
                details={
                    "internal_routing_signal": True,
                    "pcos_pattern_probability": pcos_prob,
                    "detected_region_count": follicle_count,
                    "confirmed_follicle_count": None,
                    "follicles_inside_ovary": ovary_inside_count,
                    "region_semantics": follicles.get("region_semantics", "UNCONFIRMED"),
                    "withheld_reason": "PCOM_OUTSIDE_CLINICAL_SCOPE",
                },
            ),
            "availability_status": "RESEARCH_ONLY",
        }
    else:
        tier_3 = _entry("indeterminate_morphology", detected=None, details={"reason": "NO_VERIFIED_MORPHOLOGY_CALL"})
    if isinstance(workbook_check, dict) and workbook_check.get("status") == "AVAILABLE":
        tier_3["details"]["workbook_screening"] = {
            "appears_abnormal": workbook_check.get("appears_abnormal"),
            "appears_abnormal_probability": workbook_check.get("appears_abnormal_probability"),
            "morphology_visible": workbook_check.get("morphology_visible"),
            "morphology_visible_probability": workbook_check.get("morphology_visible_probability"),
            "research_use_only": True,
            "model": workbook_check.get("model"),
        }

    # Tầng 4 — Hình thái tổn thương (IOTA)
    morph = evaluate_clinical_morphology(ai_diagnosis)
    iota_val = (auto_assessment or {}).get("suggested_iota") if isinstance(auto_assessment, dict) else None
    iota_val = morph.get("value") or iota_val
    if isinstance(iota_val, str) and iota_val in _IOTA_TO_TIER4_CODE:
        tier_4 = _entry(
            _IOTA_TO_TIER4_CODE[iota_val],
            detected=None,
            details={"iota_label_vi": iota_val, "source": "rule_derived_draft"},
        )
    else:
        tier_4 = _entry("indeterminate_lesion", detected=None, details={"missing": morph.get("missing", [])})

    # Tầng 5 — Đặc điểm siêu âm
    suggested_chips = evaluate_suggested_echo_features(ai_diagnosis)
    tier_5_items = [
        _entry(_ECHO_CHIP_TO_TIER5_CODE[chip], detected=None, details={"chip_vi": chip, "source": "draft_suggestion"})
        for chip in suggested_chips
        if chip in _ECHO_CHIP_TO_TIER5_CODE
    ]

    # Tầng 6 — Tổn thương có hình ảnh điển hình (VINMEC 8-class)
    diag = ai_diagnosis if isinstance(ai_diagnosis, dict) else {}
    diag_label = diag.get("suggested_label")
    if diag.get("status") == "PREDICTED" and isinstance(diag_label, str) and diag_label in LABEL_BY_CODE:
        probs = diag.get("probabilities") or {}
        tier_6 = _entry(
            diag_label,
            detected=True,
            details={
                "probability": probs.get(diag_label),
                "decision_source": diag.get("decision_source"),
            },
        )
    else:
        tier_6 = _entry(
            "indeterminate_pathology",
            detected=None,
            details={"classifier_status": diag.get("status"), "reason": diag.get("reason")},
        )

    # Tầng 7 — Doppler (chỉ có ảnh B-Mode, không suy diễn)
    tier_7 = _entry("doppler_not_assessed", detected=None, details={"reason": "NO_DOPPLER_DATA_IN_BMODE_INPUT"})

    return {
        "taxonomy_version": "2026-11-27",
        "physician_confirmed": False,
        "requires_clinician_confirmation": True,
        "coexisting_findings_allowed": True,
        "tier_1_image_quality": tier_1,
        "tier_2_anatomy_physiology": {
            "structures": tier_2_structures,
            "missing_data_labels": ["dominant_follicle", "corpus_luteum", "extraovarian_structure"],
        },
        "tier_3_ovarian_morphology": tier_3,
        "tier_4_lesion_morphology": tier_4,
        "tier_5_ultrasound_features": {
            "suggested_drafts": tier_5_items,
            "unassessed_features_policy": "NOT_ASSESSED_DO_NOT_INFER_NEGATIVE",
        },
        "tier_6_typical_lesions": tier_6,
        "tier_7_doppler": tier_7,
    }
