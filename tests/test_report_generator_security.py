import pytest

from backend.services.report_generator import MedicalReportGenerator


def test_pdf_measurement_rows_keep_left_right_and_calibration_separate():
    calibrated = {"calibrated": True, "calibration_source": "MANUAL", "pixel_spacing_mm": 0.1}
    normalized = MedicalReportGenerator()._normalize_report_data(
        {
            "imageMeasurements": [
                {"laterality": "L", "measurements": {**calibrated, "max_diameter_mm": 15.0}},
                {"laterality": "R", "measurements": {**calibrated, "max_diameter_mm": 30.0}},
                {"laterality": "R", "measurements": {"max_diameter_mm": 99.0}},
            ],
        }
    )
    left, right, uncalibrated = normalized["imageMeasurements"]
    assert "trái" in left and "15.0 mm" in left
    assert "phải" in right and "30.0 mm" in right
    assert "phải" in uncalibrated and "chờ ghi nhận" in uncalibrated and "99" not in uncalibrated


@pytest.mark.parametrize("source", ["MANUAL", "manual_caliper", "MANUAL_CALIPER", "DICOM"])
def test_reviewed_rows_accept_every_trusted_calibration_source(source):
    # POST /api/cases/{id}/images/{id}/calibrate stores MANUAL_CALIPER; viewer and review save trust it too.
    row = {"laterality": "L", "reviewed": True,
           "measurements": {"calibrated": True, "calibration_source": source, "max_diameter_mm": 15.0}}
    unreviewed = {**row, "reviewed": False, "measurements": {**row["measurements"], "calibration_source": "MANUAL_CALIPER"}}
    reviewed_text, ai_text = MedicalReportGenerator()._normalize_report_data(
        {"imageMeasurements": [row, unreviewed]}
    )["imageMeasurements"]
    assert "15.0 mm" in reviewed_text
    assert "15.0 mm" not in ai_text


def test_untrusted_report_text_cannot_create_pdf_link_annotations():
    bao_cao = MedicalReportGenerator().sinh_bao_cao_pdf(
        {
            "patientId": "PID-TEST",
            "patientName": '<link href="https://attacker.invalid">Patient</link>',
        }
    )

    assert bao_cao.startswith(b"%PDF-")
    assert b"/Annots" not in bao_cao


def test_patientless_ruo_report_does_not_require_or_invent_patient_id():
    generator = MedicalReportGenerator()
    payload = {"studyId": "study-source-001", "study_date": "2026-11-09"}

    normalized = generator._normalize_report_data(payload)
    pdf = generator.sinh_bao_cao_pdf(payload)

    assert normalized["patientId"] == "Không cung cấp"
    assert normalized["patientName"] == "Chưa ghi nhận"
    assert pdf.startswith(b"%PDF-")


def test_malformed_measurements_fail_closed_instead_of_aborting_report():
    bao_cao = MedicalReportGenerator().sinh_bao_cao_pdf({"patientId": "PID-TEST", "measurements": ["invalid"]})

    assert bao_cao.startswith(b"%PDF-")


def test_invalid_measurement_numbers_are_omitted_without_aborting_report():
    generator = MedicalReportGenerator()
    payload = {
        "patientId": "PID-TEST",
        "measurements": {
            "max_diameter_mm": 10**5000,
            "ortho_diameter_mm": float("nan"),
            "total_area_cm2": True,
            "pixel_spacing_mm": 0.1,
            "calibrated": True,
            "calibration_source": "MANUAL",
        },
    }
    normalized = generator._normalize_report_data(payload)
    pdf = generator.sinh_bao_cao_pdf(payload)

    assert pdf.startswith(b"%PDF-")
    assert normalized["ovary_r3"] == "- Số đo: chờ ghi nhận."
    assert normalized["imageCaliperTag"] == "Chờ ghi nhận số đo"


@pytest.mark.parametrize("spacing", [0, -0.1, float("nan"), float("inf"), True, "0.1", None])
def test_pdf_generator_withholds_physical_measurements_without_usable_spacing(spacing):
    normalized = MedicalReportGenerator()._normalize_report_data(
        {
            "patientId": "PID-TEST",
            "measurements": {
                "max_diameter_mm": 24.5,
                "ortho_diameter_mm": 18.0,
                "total_area_cm2": 0.13,
                "pixel_spacing_mm": spacing,
                "calibrated": True,
                "calibration_source": "DICOM",
            },
        }
    )

    assert normalized["ovary_r3"] == "- Số đo: chờ ghi nhận."
    assert normalized["imageCaliperTag"] == "Chờ ghi nhận số đo"


def test_physical_report_measurements_require_usable_calibration_metadata():
    normalized = MedicalReportGenerator()._normalize_report_data(
        {
            "patientId": "PID-TEST",
            "measurements": {
                "max_diameter_mm": 24.5,
                "ortho_diameter_mm": 18.0,
                "total_area_cm2": 0.13,
                "pixel_spacing_mm": None,
                "calibrated": False,
                "calibration_source": "NONE",
            },
        }
    )

    assert normalized["ovary_r3"] == "- Số đo: chờ ghi nhận."
    assert normalized["imageCaliperTag"] == "Chờ ghi nhận số đo"


def test_verified_calibration_preserves_valid_report_measurements():
    normalized = MedicalReportGenerator()._normalize_report_data(
        {
            "patientId": "PID-TEST",
            "measurements": {
                "max_diameter_mm": 24.5,
                "ortho_diameter_mm": 18.0,
                "total_area_cm2": 0.13,
                "pixel_spacing_mm": 0.1,
                "calibrated": True,
                "calibration_source": "MANUAL",
            },
        }
    )

    assert "D1 = 24.5 mm, D2 = 18.0 mm, diện tích = 0.13 cm²" in normalized["ovary_r3"]
    assert "D1: 24.5 mm • D2: 18.0 mm • Diện tích: 0.13 cm²" == normalized["imageCaliperTag"]


def test_null_report_payload_is_rejected_as_invalid_object():
    import pytest

    with pytest.raises(ValueError, match="Report data must be an object"):
        MedicalReportGenerator().sinh_bao_cao_pdf(None)


def test_client_payload_cannot_mark_a_report_as_approved():
    normalized = MedicalReportGenerator()._normalize_report_data(
        {
            "patientId": "PID-TEST",
            "approval_status": "APPROVED",
            "approved_by": "Forged Reviewer",
        }
    )

    assert normalized["footerApprovedBy"] == "Bản nháp nghiên cứu · bác sĩ phụ trách hoàn thiện."
    assert "Forged Reviewer" not in normalized["footerApprovedBy"]


def test_unverified_clinical_text_is_not_emitted_in_ruo_report(monkeypatch):
    import backend.services.report_generator as report_generator

    marker = "UNVERIFIED-MALIGNANT-AND-SURGERY-CLAIM"
    rendered_paragraphs = []
    original_paragraph = report_generator.Paragraph

    def capture_paragraph(text, style):
        rendered_paragraphs.append(text)
        return original_paragraph(text, style)

    monkeypatch.setattr(report_generator, "Paragraph", capture_paragraph)
    payload = {
        "patientId": "PID-TEST",
        "clinicalDiagnosis": marker,
        "clinical_notes": marker,
        "ovary_r1": marker,
        "ovary_r2": marker,
        "ovary_r3": marker,
        "ovary_r4": marker,
        "ovary_l1": marker,
        "douglas": marker,
        "conclusion_l1": marker,
        "conclusion_l2": marker,
    }

    pdf = MedicalReportGenerator().sinh_bao_cao_pdf(payload)
    rendered = "\n".join(rendered_paragraphs)

    assert pdf.startswith(b"%PDF-")
    assert marker not in rendered
    assert "Phần ghi nhận chuyên môn do bác sĩ phụ trách hoàn thiện." in rendered
    assert "Mục kết luận do bác sĩ phụ trách hoàn thiện." in rendered
    assert "Nội dung đề nghị theo quy trình chuyên môn của cơ sở." in rendered
    assert "UNVERIFIED-MALIGNANT-AND-SURGERY-CLAIM" not in rendered


def test_generated_pdf_labels_draft_and_omits_unverified_signature(monkeypatch):
    import backend.services.report_generator as report_generator

    rendered_paragraphs = []
    original_paragraph = report_generator.Paragraph

    def capture_paragraph(text, style):
        rendered_paragraphs.append(text)
        return original_paragraph(text, style)

    monkeypatch.setattr(report_generator, "Paragraph", capture_paragraph)
    pdf = MedicalReportGenerator().sinh_bao_cao_pdf(
        {
            "patientId": "PID-TEST",
            "doctorTitle": "Unverified Doctor Title",
            "doctorName": "Unverified Doctor Name",
            "approval_status": "APPROVED",
        }
    )

    rendered_text = "\n".join(rendered_paragraphs)
    assert pdf.startswith(b"%PDF-")
    assert "Bản nháp nghiên cứu · bác sĩ phụ trách hoàn thiện." in rendered_text
    assert "TÀI LIỆU NGHIÊN CỨU RUO" in rendered_text
    assert "Xác thực chữ ký số: ngoài phạm vi phiên bản RUO." in rendered_text
    assert "LỜI DẶN DÀNH CHO BỆNH NHÂN" not in rendered_text
    assert "Quý khách vui lòng mang kết quả này đến Bác sĩ điều trị" not in rendered_text
    assert "Unverified Doctor Title" not in rendered_text
    assert "Unverified Doctor Name" not in rendered_text


def test_linux_unicode_font_is_available_for_pdf_generation(monkeypatch):
    import backend.services.report_generator as report_generator

    registered_fonts = []
    monkeypatch.setattr(
        report_generator.os.path,
        "exists",
        lambda path: path.startswith("/usr/share/fonts/truetype/dejavu/"),
    )
    monkeypatch.setattr(report_generator, "TTFont", lambda name, _path: name)
    monkeypatch.setattr(report_generator.pdfmetrics, "registerFont", registered_fonts.append)

    generator = report_generator.MedicalReportGenerator()

    assert generator.font_regular == "DejaVuSans"
    assert generator.font_bold == "DejaVuSans-Bold"
    assert registered_fonts == ["DejaVuSans", "DejaVuSans-Bold"]
