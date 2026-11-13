from backend.services.report_generator import (
    build_patient_friendly_report_text,
    build_patient_friendly_summary,
    build_structured_findings_report,
)


def test_patient_summary_is_neutral_and_never_uses_case_findings():
    adversarial_findings = {
        "side": "left",
        "has_lesion": True,
        "lesion": {"present": True, "longest_diameter_mm": 18.5},
        "follicles": {"count": 8},
        "ai_diagnosis": {
            "model_validation_status": "CLINICALLY_VALIDATED",
            "orads_suggested": {"category": "O-RADS 1"},
            "malignancy_risk": {"prob_malignant": 0.78},
            "lesion_type": {"label": "dermoid_cyst", "label_vi": "U bì"},
        },
    }

    summary = build_patient_friendly_summary(adversarial_findings)
    bao_cao = build_patient_friendly_report_text(adversarial_findings)

    assert summary["status_color"] == "GRAY"
    assert summary["lifestyle_advice"] == []
    assert "bác sĩ phụ trách" in summary["explanation"].lower()
    assert "không tạo giải thích" not in summary["explanation"].lower()
    assert "RUO" in summary["disclaimer"]
    assert "18.5" not in bao_cao
    assert "78%" not in bao_cao
    assert "O-RADS" not in bao_cao
    assert "lành tính" not in bao_cao.lower()
    assert "tái khám" not in bao_cao.lower()
    assert "thông tin chuyên môn do bác sĩ phụ trách" in bao_cao.lower()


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
