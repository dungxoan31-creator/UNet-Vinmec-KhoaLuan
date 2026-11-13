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
    assert 'data-approve-link' in nguon
    assert 'reset-password' not in nguon
    assert 'temp_password' not in nguon
    assert 'name="password"' not in nguon
    assert 'name="role"' not in nguon


def test_orads_1_copy_requires_physiological_interpretation_not_size_alone():
    nguon = Path("frontend/app/viewer.js").read_text(encoding="utf-8")

    assert "const ORADS1_OPTION_LABEL =" in nguon
    assert "nang noãn < 30 mm" in nguon.casefold()
    assert "nang noãn ≤ 30 mm" not in nguon.casefold()
    assert "đối chiếu nang noãn &lt;30 mm" in nguon.casefold()
    assert "mốc đúng 30 mm chưa được policy dự án tự phân tầng" in nguon.casefold()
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


def test_admin_report_drilldown_has_explicit_load_more_and_complete_csv_copy():
    nguon = Path("frontend/app/admin-reports.js").read_text(encoding="utf-8")

    assert 'params.set("limit", String(DRILLDOWN_PAGE_SIZE + 1));' in nguon
    assert 'params.set("offset", String(append ? state.drilldownCases.length : 0));' in nguon
    assert 'data-action="load-more-cases"' in nguon
    assert '"O-RADS 0": { color: "#64748b", label: "Đánh giá chưa đầy đủ do yếu tố kỹ thuật" }' in nguon
    assert "CSV xuất toàn bộ" in nguon
    assert "Hiển thị toàn bộ ca khám trong cơ sở dữ liệu." not in nguon


def test_dicom_notice_distinguishes_metadata_filter_from_unreviewed_pixels():
    intake_copy = Path("frontend/app/intake.js").read_text(encoding="utf-8").casefold()
    assert "máy chủ lọc một số metadata văn bản và thay uid nguồn" in intake_copy
    assert "nhưng không làm sạch pixel ảnh" in intake_copy
    assert "burnedinannotation không xác nhận ảnh sạch" in intake_copy
    assert "không tải ảnh có chữ định danh" in intake_copy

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
