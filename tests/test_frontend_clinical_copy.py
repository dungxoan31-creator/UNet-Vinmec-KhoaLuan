import re
from pathlib import Path


def test_prediction_response_disclaimer_matches_the_ruo_workflow():
    from backend.schemas.schemas import PredictionResponse

    phan_hoi = PredictionResponse.model_validate(
        {
            "image_id": "image-1",
            "filename": "image.png",
            "confidence_score": 0.5,
            "inference_time_ms": 1,
            "iqa": {
                "iqa_score": 0.5,
                "laplacian_variance": 0.0,
                "contrast_std": 0.0,
                "shadow_ratio": 0.0,
                "flags": [],
                "is_acceptable": True,
            },
            "measurements": {
                "has_lesion": False,
                "total_lesions": 0,
                "lesions": [],
                "max_diameter_mm": None,
                "ortho_diameter_mm": None,
                "total_area_cm2": None,
            },
            "rle_mask": {},
            "overlay_base64": "",
            "original_image_base64": "",
        }
    )
    disclaimer = phan_hoi.clinical_disclaimer

    assert "RUO" in disclaimer
    assert "chưa được xác thực lâm sàng" in disclaimer.casefold()
    assert "ký duyệt" not in disclaimer.casefold()
    assert "chẩn đoán" in disclaimer.casefold()


def test_admin_user_ui_uses_google_email_provisioning_without_passwords_or_role_editor():
    nguon = Path("frontend/app/admin-users.js").read_text(encoding="utf-8")

    assert 'name="email" type="email"' in nguon
    assert 'name="facility_id"' in nguon
    assert 'request("/api/admin/google/links"' in nguon
    assert "data-approve-link" in nguon
    assert "reset-password" not in nguon
    assert "temp_password" not in nguon
    assert 'name="password"' not in nguon
    assert 'name="role"' not in nguon


def test_orads_1_copy_requires_physiological_interpretation_not_size_alone():
    nguon = Path("frontend/app/viewer.js").read_text(encoding="utf-8")

    assert "const ORADS1_OPTION_LABEL =" in nguon
    assert "nang noãn/nang đơn giản ≤ 30 mm" in nguon.casefold()
    assert "nang noãn < 30 mm" not in nguon.casefold()
    assert "orads1Option.textContent = ORADS1_OPTION_LABEL;" in nguon

    nguon_quan_tri_vien = Path("frontend/app/admin-reports.js").read_text(encoding="utf-8")
    assert "Nguy cơ thấp (1–<10%)" in nguon_quan_tri_vien
    assert "Nguy cơ trung bình (10–<50%)" in nguon_quan_tri_vien


def test_workstation_offers_orads_0_for_technically_incomplete_evaluation():
    nguon = Path("frontend/app/viewer.js").read_text(encoding="utf-8")

    assert 'new Option(ORADS0_OPTION_LABEL, "O-RADS 0")' in nguon
    assert "đánh giá chưa đầy đủ do yếu tố kỹ thuật" in nguon.casefold()
    assert "chưa phân tầng nguy cơ" in nguon.casefold()


def test_workstation_and_statusbar_show_the_global_ruo_disclaimer():
    report_copy = Path("frontend/app/report-preview.js").read_text(encoding="utf-8").casefold()
    assert "thông tin nghiên cứu ruo" in report_copy
    assert "bác sĩ phụ trách" in report_copy


def test_admin_report_ui_exposes_aggregate_data_without_case_drilldown():
    nguon = Path("frontend/app/admin-reports.js").read_text(encoding="utf-8")

    assert "/api/admin/analytics/summary" in nguon
    assert "Theo lần rà soát mới nhất của mỗi ca trong phạm vi bộ lọc." in nguon
    assert "/api/admin/reports/cases" not in nguon
    assert 'data-action="load-more-cases"' not in nguon
    assert "CSV xuất toàn bộ" not in nguon


def test_dicom_notice_distinguishes_metadata_filter_from_unreviewed_pixels():
    intake_copy = Path("frontend/app/intake.js").read_text(encoding="utf-8").casefold()
    assert "intake-privacy" not in intake_copy

    help_copy = Path("frontend/app/personal.js").read_text(encoding="utf-8").casefold()
    assert "lọc một số metadata dicom và thay uid nguồn" in help_copy
    assert "nội dung hiển thị trong pixel ảnh cần được khử định danh" in help_copy



def test_active_workstation_distinguishes_clinician_orads_from_ai_segmentation():
    nguon = Path("frontend/app/viewer.js").read_text(encoding="utf-8")

    assert "AI đề xuất phân đoạn" in nguon
    # O-RADS is calculated from observed descriptors when possible and stays physician-overridable.
    assert re.search(
        r'<label class="field">(?:<span>)?ACR O-RADS(?:\s*<span class="required-mark"[^>]*>\*</span></span>)?\s*'
        r'<select id="oradsScore" aria-describedby="oradsHelp oradsSelectedDetail">',
        nguon,
    )
    assert 'id="oradsHelp"' in nguon
    assert "Tự tính khi đủ mô tả hình thái (ACR O-RADS US v2022); bác sĩ có thể chọn lại. Để trống khi chưa đủ thông tin." in nguon
    assert "Gợi ý AI" not in nguon


def test_workstation_labels_the_assessment_as_a_clinician_finding():
    nguon = Path("frontend/app/viewer.js").read_text(encoding="utf-8")

    # The generated paragraph lands in the physician-editable findings/impression field.
    assert re.search(
        r'<label class="field"><span>Mô tả và nhận định lâm sàng\s*<span class="required-mark"[^>]*>\*</span></span>\s*'
        r'<textarea id="notes"',
        nguon,
    )
    assert '<h4 id="doctorAssessmentHeading">Chẩn đoán</h4>' in nguon


def test_dashboard_pending_metric_label_matches_its_query():
    # Exam-status dashboard: "Đang chờ khám" is waiting + in-progress, never a review-progress label.
    nguon = Path("frontend/app/cases.js").read_text(encoding="utf-8")
    assert '["Đang chờ khám", (counts.waiting || 0) + (counts.in_progress || 0), ""]' in nguon
    assert '["Đang rà soát", counts.pending' not in nguon
