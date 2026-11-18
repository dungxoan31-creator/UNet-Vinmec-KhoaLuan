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
    assert "sau mãn kinh → o-rads 2" in nguon.casefold()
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

    patient_copy = Path("frontend/app/patients.js").read_text(encoding="utf-8").casefold()
    assert "dicom chưa được khử định danh đầy đủ" in patient_copy
    assert "không lưu mã nguồn dạng văn bản" in patient_copy
    assert "không làm sạch pixel ảnh" in patient_copy


def test_patient_history_explains_when_legacy_link_cannot_be_grouped_safely():
    nguon = Path("frontend/app/patients.js").read_text(encoding="utf-8").casefold()

    assert "mã định danh chưa thể hiển thị" in nguon
    assert "lịch sử chưa được gộp tự động" in nguon


def test_active_workstation_distinguishes_clinician_orads_from_ai_segmentation():
    nguon = Path("frontend/app/viewer.js").read_text(encoding="utf-8")

    assert "AI đề xuất phân đoạn" in nguon
    assert re.search(
        r'<label class="field">Phân tầng ACR O-RADS do bác sĩ chọn\s*'
        r'<select id="oradsScore" aria-describedby="oradsHelp">',
        nguon,
    )
    assert 'id="oradsHelp"' in nguon
    assert "Lựa chọn này do bác sĩ nhập; hệ thống không tự suy luận O-RADS. Để trống khi chưa đủ thông tin." in nguon


def test_signoff_summary_never_labels_a_manual_mask_as_ai():
    nguon = Path("frontend/app/review.js").read_text(encoding="utf-8")
    assert '"Mask vẽ tay · không có kết quả AI"' in nguon
    assert 'i.manualReview || !i.prediction?.prediction_id ? "Mask vẽ tay' in nguon


def test_dashboard_pending_metric_label_matches_its_query():
    # counts.pending = PENDING + ANALYZED + PARTIALLY_REVIEWED, including cases not yet segmented.
    nguon = Path("frontend/app/cases.js").read_text(encoding="utf-8")
    assert '["Chưa hoàn tất rà soát", counts.pending,' in nguon
    assert '["Đang rà soát", counts.pending' not in nguon
