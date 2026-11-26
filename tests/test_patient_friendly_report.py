from backend.services.report_generator import (
    build_structured_findings_report,
)


def test_untrusted_validation_flag_cannot_unlock_diagnosis_or_malignancy_claims():
    bao_cao = build_structured_findings_report({
        "side": "left",
        "pixel_spacing_mm": 0.1,
        "ai_diagnosis": {
            "model_validation_status": "CLINICALLY_VALIDATED",
            "lesion_type": {"label": "dermoid", "label_vi": "U bì", "prob": 0.99},
            "malignancy_risk": {"prob_malignant": 0.78},
            "orads_suggested": {"category": "O-RADS 5", "complete": True},
        },
    })

    assert "phần kết luận, phân loại và định hướng chuyên môn do bác sĩ phụ trách hoàn thiện" in bao_cao.lower()
    assert "99%" not in bao_cao
    assert "78%" not in bao_cao
    assert "Nguy cơ ác tính ước lượng" not in bao_cao
