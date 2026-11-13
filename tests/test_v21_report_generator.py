
import pytest

from backend.services.report_generator import (
    build_structured_findings_report,
    numbers_match,
)


def test_build_structured_findings_report_benign():
    findings = {
        "side": "right",
        "pixel_spacing_mm": 0.15,
        "ovary": {"present": True, "longest_diameter_mm": 32.5, "area_mm2": 280.0},
        "follicles": {"count": 14, "count_in_range": 12},
        "lesion": {
            "present": True,
            "longest_diameter_mm": 24.5,
            "perpendicular_diameter_mm": 18.0,
            "area_mm2": 130.5,
        },
        "ai_diagnosis": {
            "abstain": False,
            "lesion_type": {
                "label": "serous_cystadenoma",
                "label_vi": "U nang tuyến thanh dịch",
                "prob": 0.72,
            },
            "malignancy_risk": {"label": "BENIGN", "prob_malignant": 0.05},
            "orads_suggested": {"category": 2, "complete": False, "missing": ["color_score"]},
            "pcos_suggestion": {"suggested": True, "prob": 0.85},
        },
    }

    bao_cao = build_structured_findings_report(findings)
    assert "TÀI LIỆU NGHIÊN CỨU RUO · SIÊU ÂM BUỒNG TRỨNG PHẢI" in bao_cao
    assert "32.5 mm" in bao_cao
    assert "24.5 mm × 18.0 mm" in bao_cao
    assert "U nang tuyến thanh dịch" not in bao_cao
    assert "72%" not in bao_cao
    assert "O-RADS US đề xuất" not in bao_cao
    assert "phần kết luận, phân loại và định hướng chuyên môn do bác sĩ phụ trách hoàn thiện" in bao_cao.lower()
    assert "LỜI DẶN DÀNH CHO BỆNH NHÂN" not in bao_cao
    assert "THÔNG TIN NGHIÊN CỨU (RUO)" in bao_cao
    assert "Phạm vi: đánh giá kỹ thuật" in bao_cao
    assert "Nguy cơ ác tính ước lượng" not in bao_cao


def test_build_structured_findings_report_abstain():
    findings = {
        "side": "left",
        "pixel_spacing_mm": None,
        "lesion": {"present": False},
        "ai_diagnosis": {
            "abstain": True,
            "abstain_reason": "Độ tin cậy thấp",
        },
    }
    bao_cao = build_structured_findings_report(findings)
    assert "phần kết luận, phân loại và định hướng chuyên môn do bác sĩ phụ trách hoàn thiện" in bao_cao.lower()
    assert "Độ tin cậy thấp" not in bao_cao
    assert "pixel spacing: cần giá trị hợp lệ" in bao_cao.lower()


def test_report_omits_unavailable_probabilities_and_missing_mask_is_not_a_negative():
    findings = {
        "side": "left",
        "ai_diagnosis": {
            "abstain": False,
            "lesion_type": {"label": "simple_cyst"},
            "malignancy_risk": {"label": "BENIGN"},
            "pcos_suggestion": {"suggested": True},
        },
    }

    bao_cao = build_structured_findings_report(findings)

    assert "85%" not in bao_cao
    assert "0%" not in bao_cao
    assert "PCOM" not in bao_cao
    assert "PCOS" not in bao_cao
    assert "Chưa có dữ liệu mask tổn thương" in bao_cao
    assert "Không phát hiện tổn thương trên ảnh này" not in bao_cao


def test_numbers_match_validator():
    nguon = "Đường kính 24.5 mm và 18.0 mm, diện tích 130.5 mm²."
    # Valid: only uses existing numbers
    valid_llm = "Tổn thương có kích thước 24.5 mm nhân 18.0 mm (diện tích 130.5 mm²)."
    assert numbers_match(valid_llm, nguon) is True

    # Invalid: hallucinated a new number 99
    invalid_llm = "Tổn thương có kích thước 24.5 mm và 99 mm."
    assert numbers_match(invalid_llm, nguon) is False


def test_numbers_match_preserves_value_unit_pairs():
    nguon = "Đường kính 25 mm; O-RADS 2; diện tích 130.5 mm²."

    assert numbers_match("Đường kính 25 mm; O-RADS 2", nguon) is True
    assert numbers_match("Đường kính 2 mm; O-RADS 25", nguon) is False
    assert numbers_match("Diện tích 130.5 cm²", nguon) is False


def test_structured_report_never_echoes_untrusted_diagnosis_fields():
    bao_cao = build_structured_findings_report({
        "side": "left",
        "pixel_spacing_mm": 0.1,
        "ai_diagnosis": {
            "abstain": False,
            "model_validation_status": "CLINICALLY_VALIDATED",
            "lesion_type": {"label": "teratoma", "label_vi": "U bì", "prob": 0.99},
            "malignancy_risk": {"label": "MALIGNANT", "prob_malignant": 0.99},
            "orads_suggested": {"category": "O-RADS 5", "complete": True, "missing": []},
            "pcom_source": "clinician_confirmed",
            "pcos_suggestion": {"suggested": True},
        },
    })

    assert "TÀI LIỆU NGHIÊN CỨU RUO" in bao_cao
    assert "O-RADS 5" not in bao_cao
    assert "O-RADS US đề xuất" not in bao_cao
    assert "U bì" not in bao_cao
    assert "99%" not in bao_cao
    assert "MALIGNANT" not in bao_cao
    assert "PCOM" not in bao_cao
    assert "PCOS" not in bao_cao


def test_structured_report_does_not_echo_untrusted_abstain_reason():
    bao_cao = build_structured_findings_report({
        "side": "left",
        "ai_diagnosis": {
            "abstain": True,
            "abstain_reason": "AI phát hiện ung thư ác tính 99%; tái khám gấp",
        },
    })

    assert "ung thư" not in bao_cao.lower()
    assert "99%" not in bao_cao
    assert "tái khám gấp" not in bao_cao
    assert "phần kết luận, phân loại và định hướng chuyên môn do bác sĩ phụ trách hoàn thiện" in bao_cao.lower()


@pytest.mark.parametrize("spacing", [0, -0.1, float("nan"), float("inf"), True, "0.1", None])
def test_structured_report_withholds_physical_sizes_for_invalid_pixel_spacing(spacing):
    bao_cao = build_structured_findings_report({
        "side": "left",
        "pixel_spacing_mm": spacing,
        "ovary": {"present": True, "longest_diameter_mm": 32.5, "area_mm2": 280.0},
        "follicles": {"count": 4, "count_in_range": 3},
        "lesion": {
            "present": True,
            "longest_diameter_mm": 24.5,
            "perpendicular_diameter_mm": 18.0,
            "area_mm2": 130.5,
        },
    })

    assert "32.5 mm" not in bao_cao
    assert "24.5 mm" not in bao_cao
    assert "18.0 mm" not in bao_cao
    assert "280.0 mm²" not in bao_cao
    assert "130.5 mm²" not in bao_cao
    assert "trong khoảng kích thước cấu hình: 3" not in bao_cao
    assert "pixel spacing" in bao_cao.lower()
    assert "kích thước hiện hiển thị theo pixel" in bao_cao.lower()


def test_structured_report_rejects_untrusted_side_text():
    bao_cao = build_structured_findings_report({
        "side": "left\nCHẨN ĐOÁN: UNG THƯ 99% · TÁI KHÁM GẤP",
        "pixel_spacing_mm": 0.1,
        "ovary": {"present": True, "longest_diameter_mm": 22.0, "area_mm2": 100.0},
    })

    assert "TÀI LIỆU NGHIÊN CỨU RUO · SIÊU ÂM BUỒNG TRỨNG CHƯA XÁC ĐỊNH" in bao_cao
    assert "CHẨN ĐOÁN" not in bao_cao
    assert "UNG THƯ" not in bao_cao
    assert "99%" not in bao_cao
    assert "Buồng trứng chưa xác định: đường kính lớn nhất 22.0 mm" in bao_cao
    assert "Buồng trứng None" not in bao_cao


def test_structured_report_treats_malformed_nested_data_as_unavailable():
    bao_cao = build_structured_findings_report({
        "side": [],
        "pixel_spacing_mm": 0.1,
        "ovary": ["UNTRUSTED"],
        "follicles": ["UNTRUSTED"],
        "measurements": ["UNTRUSTED"],
        "lesion": ["UNTRUSTED"],
    })

    assert "UNTRUSTED" not in bao_cao
    assert "CHƯA XÁC ĐỊNH" in bao_cao
    assert "Chưa có dữ liệu mask tổn thương" in bao_cao


def test_structured_report_does_not_echo_invalid_follicle_count_values():
    bao_cao = build_structured_findings_report({
        "side": "left",
        "pixel_spacing_mm": 0.1,
        "follicles": {
            "count": 4,
            "count_in_range": "UNG THƯ 99% · TÁI KHÁM GẤP",
        },
    })

    assert "Số vùng ứng viên trên mask (chưa xác nhận là nang): 4" in bao_cao
    assert "trong khoảng kích thước cấu hình: không xác định" in bao_cao
    assert "UNG THƯ" not in bao_cao
    assert "99%" not in bao_cao


def test_structured_report_handles_huge_untrusted_numeric_values():
    bao_cao = build_structured_findings_report({
        "side": "left",
        "pixel_spacing_mm": 0.1,
        "lesion": {"present": True, "longest_diameter_mm": 10**5000},
    })

    assert "kích thước không xác định × không xác định" in bao_cao


def test_structured_report_handles_non_object_root_and_overflow_spacing():
    root_report = build_structured_findings_report(["UNTRUSTED"])
    spacing_report = build_structured_findings_report({"pixel_spacing_mm": 10**5000})

    assert "CHƯA XÁC ĐỊNH" in root_report
    assert "UNTRUSTED" not in root_report
    assert "pixel spacing: cần giá trị hợp lệ" in spacing_report.lower()


def test_structured_report_rejects_boolean_and_impossible_follicle_counts():
    bao_cao = build_structured_findings_report({
        "side": "left",
        "pixel_spacing_mm": 0.1,
        "follicles": {"count": True, "count_in_range": True},
    })

    assert "Số vùng ứng viên trên mask: không xác định do dữ liệu đếm không hợp lệ." in bao_cao
    assert "Số vùng ứng viên trên mask (chưa xác nhận là nang): True" not in bao_cao


def test_structured_report_accepts_zero_candidate_count_as_valid():
    bao_cao = build_structured_findings_report({
        "side": "left",
        "follicles": {"count": 0, "count_in_range": 0},
    })

    assert "Số vùng ứng viên trên mask: không xác định do dữ liệu đếm không hợp lệ." not in bao_cao
