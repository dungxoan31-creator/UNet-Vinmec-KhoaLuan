"""Render a research-use-only ultrasound report draft as an A4 PDF."""

import math
import os
import re
from collections import Counter
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from io import BytesIO
from typing import Any
from xml.sax.saxutils import escape

# ReportLab imports for fallback
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm, mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


@dataclass(frozen=True)
class VerifiedSignoffContext:
    doctor_id: str
    doctor_name: str
    doctor_title: str
    signed_at: str
    signoff_digest: str
    status: str
    conclusion: str
    recommendations: str | None = None
    orads_category: str | None = None
    iota_adnex_risk: float | None = None


class MedicalReportGenerator:
    def __init__(self):
        self._init_unicode_fonts()

    def _init_unicode_fonts(self):
        """Register TrueType Unicode Fonts on Windows for ReportLab fallback to prevent black box glyph errors."""
        self.font_regular = "Helvetica"
        self.font_bold = "Helvetica-Bold"

        font_candidates = [
            ("Arial", r"C:\Windows\Fonts\arial.ttf", "Arial-Bold", r"C:\Windows\Fonts\arialbd.ttf"),
            ("SegoeUI", r"C:\Windows\Fonts\segoeui.ttf", "SegoeUI-Bold", r"C:\Windows\Fonts\segoeuib.ttf"),
            ("Times", r"C:\Windows\Fonts\times.ttf", "Times-Bold", r"C:\Windows\Fonts\timesbd.ttf"),
            (
                "DejaVuSans",
                "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
                "DejaVuSans-Bold",
                "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            ),
        ]

        for reg_name, reg_path, bld_name, bld_path in font_candidates:
            if os.path.exists(reg_path) and os.path.exists(bld_path):
                try:
                    pdfmetrics.registerFont(TTFont(reg_name, reg_path))
                    pdfmetrics.registerFont(TTFont(bld_name, bld_path))
                    self.font_regular = reg_name
                    self.font_bold = bld_name
                    break
                except Exception as e:
                    print(f"Font registration notice for {reg_name}: {e}")

        self.styles = getSampleStyleSheet()
        self.title_style = ParagraphStyle(
            "ReportTitle",
            parent=self.styles["Heading1"],
            fontName=self.font_bold,
            fontSize=13,
            leading=16,
            textColor=colors.HexColor("#0068AB"),
            alignment=1,
        )
        self.subtitle_style = ParagraphStyle(
            "ReportSubtitle",
            parent=self.styles["Normal"],
            fontName=self.font_bold,
            fontSize=9,
            leading=12,
            textColor=colors.HexColor("#008CA8"),
            alignment=1,
        )
        self.section_heading = ParagraphStyle(
            "SectionHeading",
            parent=self.styles["Heading2"],
            fontName=self.font_bold,
            fontSize=9.5,
            leading=12,
            textColor=colors.HexColor("#004D80"),
            spaceBefore=4,
            spaceAfter=2,
        )
        self.body_style = ParagraphStyle(
            "ReportBody",
            parent=self.styles["Normal"],
            fontName=self.font_regular,
            fontSize=8,
            leading=10.5,
            textColor=colors.HexColor("#0F172A"),
        )
        self.bold_body_style = ParagraphStyle(
            "ReportBoldBody",
            parent=self.body_style,
            fontName=self.font_bold,
        )
        self.kieu_thong_bao_ban_nhap = ParagraphStyle(
            "DraftNotice",
            parent=self.bold_body_style,
            fontSize=8.5,
            leading=11,
            textColor=colors.HexColor("#9F1239"),
            alignment=1,
        )

    def _normalize_report_data(
        self,
        raw_data: dict[str, Any],
        verified_signoff: VerifiedSignoffContext | None = None,
    ) -> dict[str, Any]:
        """Normalize supplied case data without inventing clinical fields."""
        if not isinstance(raw_data, dict):
            raise ValueError("Report data must be an object.")
        raw_pid = raw_data.get("patientId") or raw_data.get("anonymized_pid") or raw_data.get("pid")
        # Patientless studies are valid in this project; never invent an identifier.
        pid = str(raw_pid).strip() if raw_pid is not None and str(raw_pid).strip() else "Không cung cấp"

        pname = raw_data.get("patientName") or raw_data.get("full_name") or "Chưa ghi nhận"
        pgender = raw_data.get("patientGender") or "Chưa ghi nhận"
        pdob = raw_data.get("patientDob") or "Chưa ghi nhận"
        order_date = raw_data.get("orderDate") or raw_data.get("study_date") or "Chưa ghi nhận"
        completed_date = raw_data.get("completedDate") or "Chưa ghi nhận"
        vis_type = raw_data.get("visitType") or "Chưa ghi nhận"
        ref_doc = raw_data.get("referringDoctor") or "Chưa ghi nhận"
        service = raw_data.get("serviceName") or "Chưa ghi nhận"
        order_name = raw_data.get("orderName") or "Chưa ghi nhận"
        rpid = raw_data.get("rpid") or "Chưa ghi nhận"
        technique = raw_data.get("technique") or "Chưa ghi nhận"

        danh_sach_phep_do_tho = raw_data.get("measurements")
        meas = danh_sach_phep_do_tho if isinstance(danh_sach_phep_do_tho, dict) else {}
        d1_text, d2_text, area_text = _report_measurement_values(meas)
        d1_str = d1_text or "Chưa ghi nhận"
        d2_str = d2_text or "Chưa ghi nhận"
        area_str = area_text or "Chưa ghi nhận"

        has_measurements = any(value is not None for value in (d1_text, d2_text, area_text))
        measurement_text = (
            f"- Số đo AI đề xuất: D1 = {d1_str}, D2 = {d2_str}, diện tích = {area_str}."
            if has_measurements
            else "- Số đo: chờ ghi nhận."
        )
        image_measurements = []
        rows = raw_data.get("imageMeasurements")
        if isinstance(rows, list):
            side_labels = {"L": "trái", "R": "phải"}
            for index, row in enumerate(rows, 1):
                if not isinstance(row, dict) or not isinstance(row.get("measurements"), dict):
                    continue
                side = row.get("laterality")
                side_label = (
                    side_labels.get(side, "chưa xác định bên") if isinstance(side, str) else "chưa xác định bên"
                )
                d1, d2, area = _report_measurement_values(row["measurements"], saved_review=row.get("reviewed") is True)
                values = (
                    f"D1 = {d1 or 'chưa ghi nhận'}, D2 = {d2 or 'chưa ghi nhận'}, "
                    f"diện tích = {area or 'chưa ghi nhận'}."
                    if any((d1, d2, area))
                    else "Số đo: chờ ghi nhận."
                )
                provenance = "Rà soát" if row.get("reviewed") is True else "AI đề xuất"
                image_measurements.append(f"Ảnh {index} · {side_label} · {provenance} · {values}")
        ruo_clinical_notice = "Mục mô tả được bác sĩ phụ trách hoàn thiện theo hồ sơ rà soát."
        clin_diag = "Phần ghi nhận chuyên môn do bác sĩ phụ trách hoàn thiện."
        ovary_r1 = ruo_clinical_notice
        ovary_r2 = ruo_clinical_notice
        ovary_r3 = "" if isinstance(rows, list) else measurement_text
        ovary_r4 = ruo_clinical_notice
        ovary_l1 = ruo_clinical_notice
        douglas = ruo_clinical_notice

        conc1 = "Mục kết luận do bác sĩ phụ trách hoàn thiện."
        conc2 = "Nội dung đề nghị theo quy trình chuyên môn của cơ sở."
        doc_title = raw_data.get("doctorTitle") or "Chưa ghi nhận"
        doc_name = raw_data.get("doctorName") or raw_data.get("doctor_name") or "Chưa ghi nhận"
        report_title = "BÁO CÁO NGHIÊN CỨU RUO — HỖ TRỢ RÀ SOÁT HÌNH ẢNH"
        footer_approved = "Bản nháp nghiên cứu · bác sĩ phụ trách hoàn thiện."

        if verified_signoff is not None:
            doc_title = verified_signoff.doctor_title or "Bác sĩ"
            doc_name = verified_signoff.doctor_name
            report_title = (
                "PHIẾU KẾT QUẢ NGHIÊN CỨU RUO — RÀ SOÁT SIÊU ÂM PHỤ KHOA"
                if verified_signoff.status == "APPROVED"
                else "BÁO CÁO NGHIÊN CỨU RUO — KÝ DUYỆT SƠ BỘ"
            )
            footer_approved = (
                f"Bác sĩ duyệt: {doc_title} {doc_name} · Ngày duyệt: {verified_signoff.signed_at} "
                f"· WORM: {verified_signoff.signoff_digest[:16]}..."
            )
            conc1 = f"Kết luận chuyên môn: {verified_signoff.conclusion}"
            extra_parts: list[str] = []
            if verified_signoff.recommendations:
                extra_parts.append(f"Đề nghị: {verified_signoff.recommendations}")
            if verified_signoff.orads_category:
                extra_parts.append(f"Phân loại O-RADS: {verified_signoff.orads_category}")
            if verified_signoff.iota_adnex_risk is not None:
                extra_parts.append(f"Nguy cơ ác tính (IOTA): {verified_signoff.iota_adnex_risk:.1f}%")
            if extra_parts:
                conc2 = " | ".join(extra_parts)

        fac_key = raw_data.get("facilityKey") or ""
        hosp_name = raw_data.get("hospitalName") or "Chưa ghi nhận"
        dept_name = raw_data.get("departmentName") or "Chưa ghi nhận"
        hosp_addr = raw_data.get("hospitalAddress") or "Chưa ghi nhận"
        hosp_contact = raw_data.get("hospitalContact") or "Chưa ghi nhận"

        img_before = raw_data.get("imageBefore") or raw_data.get("image_base64")
        img_after = raw_data.get("imageAfter") or raw_data.get("overlay_base64")

        normalized = {
            "facilityKey": fac_key,
            "hospitalName": hosp_name,
            "departmentName": dept_name,
            "hospitalAddress": hosp_addr,
            "hospitalContact": hosp_contact,
            "reportTitle": report_title,
            "patientId": str(pid),
            "patientName": pname,
            "patientGender": pgender,
            "patientDob": pdob,
            "orderDate": order_date,
            "visitType": vis_type,
            "referringDoctor": ref_doc,
            "serviceName": service,
            "orderName": order_name,
            "completedDate": completed_date,
            "rpid": rpid,
            "clinicalDiagnosis": clin_diag,
            "technique": technique,
            "ovary_r1": ovary_r1,
            "ovary_r2": ovary_r2,
            "ovary_r3": ovary_r3,
            "ovary_r4": ovary_r4,
            "ovary_l1": ovary_l1,
            "douglas": douglas,
            "conclusion_l1": conc1,
            "conclusion_l2": conc2,
            "doctorTitle": doc_title,
            "doctorName": doc_name,
            "signingContext": ", ".join(
                str(value).strip()
                for value in (
                    raw_data.get("signingLocation"),
                    verified_signoff.signed_at if verified_signoff is not None else None,
                )
                if value and str(value).strip()
            ),
            # Approval must come from a persisted server-side workflow, never
            # from a caller-supplied report dictionary.
            "footerApprovedBy": footer_approved,
            "cdss_explanation": (
                raw_data.get("cdss_explanation")
                or "Độ tin cậy U-Net đo chất lượng đường viền phân đoạn pixel; không phải xác suất ác tính (malignancy probability)."
            ),
            "imageBefore": img_before,
            "imageAfter": img_after,
            "imageBeforeCaption": raw_data.get("imageBeforeCaption") or "Ảnh siêu âm đầu vào",
            "imageCaliperTag": raw_data.get("imageCaliperTag")
            or (f"D1: {d1_str} • D2: {d2_str} • Diện tích: {area_str}" if has_measurements else "Chờ ghi nhận số đo"),
        }
        for key, value in normalized.items():
            if key not in {"imageBefore", "imageAfter"}:
                normalized[key] = escape(value) if isinstance(value, str) else "Chưa ghi nhận"
        normalized["imageMeasurements"] = [escape(row) for row in image_measurements]
        return normalized

    def sinh_bao_cao_pdf(
        self,
        report_data: dict[str, Any],
        duong_dan_dau_ra: str | None = None,
        verified_signoff: VerifiedSignoffContext | None = None,
    ) -> bytes:
        """
        Generate an RUO report draft or verified report with supplied data and Unicode-capable fonts.
        """
        normalized_data = self._normalize_report_data(report_data, verified_signoff=verified_signoff)
        return self._generate_via_reportlab(normalized_data, duong_dan_dau_ra)

    def _generate_via_reportlab(self, data: dict[str, Any], duong_dan_dau_ra: str | None = None) -> bytes:
        """ReportLab single-page A4 generator using registered TrueType Unicode fonts."""
        buffer = BytesIO()
        doc = SimpleDocTemplate(
            duong_dan_dau_ra if duong_dan_dau_ra else buffer,
            pagesize=A4,
            leftMargin=1.2 * cm,
            rightMargin=1.2 * cm,
            topMargin=1.0 * cm,
            bottomMargin=1.0 * cm,
        )

        story = []

        # 1. Header
        story.append(Paragraph(data["hospitalName"], self.title_style))
        story.append(Paragraph(data["departmentName"], self.subtitle_style))
        facility_details = " · ".join(
            data[field] for field in ("hospitalAddress", "hospitalContact") if data[field] != "Chưa ghi nhận"
        )
        if facility_details:
            story.append(Paragraph(facility_details, self.body_style))
        story.append(Paragraph(escape(REPORT_RUO_DISCLAIMER), self.kieu_thong_bao_ban_nhap))
        story.append(Spacer(1, 2 * mm))

        # 2. Main Title
        main_title_style = ParagraphStyle(
            "MainTitle",
            parent=self.title_style,
            fontSize=11,
            leading=14,
            textColor=colors.HexColor("#004D80"),
        )
        story.append(Paragraph(data["reportTitle"], main_title_style))
        story.append(Paragraph(data["footerApprovedBy"], self.kieu_thong_bao_ban_nhap))
        story.append(Spacer(1, 2 * mm))

        # 3. Patient Info Table
        info_data = [
            [
                Paragraph("<b>Mã BN (PID):</b>", self.body_style),
                Paragraph(data["patientId"], self.body_style),
                Paragraph("<b>Ngày khám:</b>", self.body_style),
                Paragraph(data["orderDate"], self.body_style),
            ],
            [
                Paragraph("<b>Họ và tên:</b>", self.body_style),
                Paragraph(f"<b>{data['patientName']}</b>", self.bold_body_style),
                Paragraph("<b>Giới tính:</b>", self.body_style),
                Paragraph(data["patientGender"], self.body_style),
            ],
            [
                Paragraph("<b>Bác sĩ chỉ định:</b>", self.body_style),
                Paragraph(data["referringDoctor"], self.body_style),
                Paragraph("<b>Ngày sinh:</b>", self.body_style),
                Paragraph(data["patientDob"], self.body_style),
            ],
            [
                Paragraph("<b>Phạm vi chẩn đoán:</b>", self.body_style),
                Paragraph(data["clinicalDiagnosis"], self.body_style),
                Paragraph("<b>Mã RPID:</b>", self.body_style),
                Paragraph(data["rpid"], self.body_style),
            ],
        ]

        t_info = Table(info_data, colWidths=[3.2 * cm, 5.8 * cm, 2.8 * cm, 6.2 * cm])
        t_info.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F8FAFC")),
                    ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
                    ("INNERGRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#E2E8F0")),
                    ("TOPPADDING", (0, 0), (-1, -1), 2),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
                ]
            )
        )
        story.append(t_info)
        story.append(Spacer(1, 2 * mm))

        # 4. Description Findings
        story.append(Paragraph("MÔ TẢ HÌNH ẢNH SIÊU ÂM:", self.section_heading))
        story.append(Paragraph("<b>1. BUỒNG TRỨNG PHẢI:</b>", self.bold_body_style))
        story.append(Paragraph(data["ovary_r1"], self.body_style))
        story.append(Paragraph(data["ovary_r2"], self.body_style))
        if data["ovary_r3"]:
            story.append(Paragraph(data["ovary_r3"], self.body_style))
        story.append(Paragraph(data["ovary_r4"], self.body_style))
        story.append(Paragraph(f"<b>2. BUỒNG TRỨNG TRÁI:</b> {data['ovary_l1']}", self.body_style))
        story.append(Paragraph(f"<b>3. TÚI CÙNG DOUGLAS:</b> {data['douglas']}", self.body_style))
        if data["imageMeasurements"]:
            story.append(Paragraph("SỐ ĐO THEO ẢNH", self.section_heading))
            story.extend(Paragraph(row, self.body_style) for row in data["imageMeasurements"])
        story.append(Spacer(1, 3 * mm))

        # 5. Conclusion
        story.append(Paragraph("GHI NHẬN CHUYÊN MÔN · BÁC SĨ PHỤ TRÁCH HOÀN THIỆN", self.section_heading))
        story.append(Paragraph(f"<b>{data['conclusion_l1']}</b>", self.bold_body_style))
        story.append(Paragraph(data["conclusion_l2"], self.body_style))
        if data.get("cdss_explanation"):
            story.append(Paragraph(data["cdss_explanation"], self.kieu_thong_bao_ban_nhap))
        if data["signingContext"]:
            story.append(Paragraph(data["signingContext"], self.body_style))
        story.append(Spacer(1, 4 * mm))

        doc.build(story)
        if duong_dan_dau_ra:
            with open(duong_dan_dau_ra, "rb") as f:
                return f.read()
        return buffer.getvalue()


# Backward compatibility alias
BoTaoBaoCaoYTe = MedicalReportGenerator


REPORT_RUO_DISCLAIMER = (
    "TÀI LIỆU NGHIÊN CỨU RUO · Phạm vi: đánh giá kỹ thuật · Bác sĩ phụ trách rà soát nội dung · "
    "Xác thực chữ ký số: ngoài phạm vi phiên bản RUO."
)

_SO_VOI_DON_VI = re.compile(
    r"(?P<number>\d+(?:[.,]\d+)?)(?:\s*(?P<unit>mm(?:²|2|³|3)?|cm(?:²|2|³|3)?|ml|px|%)(?![A-Za-z0-9_]))?",
    re.IGNORECASE,
)


def _tokens_don_vi_so(text: str) -> Counter:
    tokens = Counter()
    for match in _SO_VOI_DON_VI.finditer(text):
        raw_number = match.group("number").replace(",", ".")
        try:
            number = Decimal(raw_number).normalize()
        except InvalidOperation:
            continue
        unit = (match.group("unit") or "").lower().replace("²", "2").replace("³", "3")
        tokens[(number, unit)] += 1
    return tokens


def numbers_match(llm_text: str, van_ban_nguon: str) -> bool:
    """Require every summarized numeric value and its unit to exist in the source."""
    if not isinstance(llm_text, str) or not isinstance(van_ban_nguon, str):
        return False
    return _tokens_don_vi_so(llm_text) <= _tokens_don_vi_so(van_ban_nguon)


def _probability_percent(value: Any) -> int | None:
    number = _so_huu_han(value)
    if number is None or not 0.0 <= number <= 1.0:
        return None
    return int(round(number * 100))


def _so_huu_han(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        normalized = float(value)
    except (OverflowError, TypeError, ValueError):
        return None
    return normalized if math.isfinite(normalized) else None


def _van_ban_phep_do_bao_cao(value: Any, unit: str) -> str | None:
    normalized = _so_huu_han(value)
    if normalized is None or normalized <= 0.0:
        return None
    try:
        raw_text = str(value)
    except (OverflowError, ValueError):
        return None
    return f"{raw_text} {unit}"


def _report_measurement_values(
    measurements: dict, *, saved_review: bool = False
) -> tuple[str | None, str | None, str | None]:
    if (
        measurements.get("calibrated") is not True
        or measurements.get("calibration_source") not in {"DICOM", "MANUAL"}
        or (not saved_review and not _co_khoang_cach_diem_anh_hop_le(measurements.get("pixel_spacing_mm")))
    ):
        return None, None, None
    return (
        _van_ban_phep_do_bao_cao(measurements.get("max_diameter_mm"), "mm"),
        _van_ban_phep_do_bao_cao(measurements.get("ortho_diameter_mm"), "mm"),
        _van_ban_phep_do_bao_cao(measurements.get("total_area_cm2"), "cm²"),
    )


def _fmt(val, unit="", nd=1):
    normalized = _so_huu_han(val)
    if normalized is None or normalized < 0:
        return "không xác định"
    return f"{normalized:.{nd}f} {unit}".strip()


def _co_khoang_cach_diem_anh_hop_le(value: Any) -> bool:
    normalized = _so_huu_han(value)
    return normalized is not None and normalized > 0.0


def build_structured_findings_report(f: dict) -> str:
    """Báo cáo theo khuôn mẫu. Mọi con số lấy từ JSON findings, không sinh bằng LLM."""
    findings = f if isinstance(f, dict) else {}
    side_raw = findings.get("side")
    side_vi = {"left": "trái", "right": "phải"}.get(side_raw) if isinstance(side_raw, str) else None
    side_title = side_vi.upper() if side_vi else "CHƯA XÁC ĐỊNH"
    side_label = side_vi or "chưa xác định"

    lines = [f"TÀI LIỆU NGHIÊN CỨU RUO · SIÊU ÂM BUỒNG TRỨNG {side_title}"]
    pixel_spacing_valid = _co_khoang_cach_diem_anh_hop_le(findings.get("pixel_spacing_mm"))

    ov = findings.get("ovary")
    if isinstance(ov, dict) and ov.get("present") is True:
        if pixel_spacing_valid:
            d_ov = _fmt(ov.get("longest_diameter_mm"), "mm")
            area_ov = _fmt(ov.get("area_mm2"), "mm²")
            lines.append(f"- Buồng trứng {side_label}: đường kính lớn nhất {d_ov}, diện tích {area_ov}.")
        else:
            lines.append(f"- Buồng trứng {side_label}: kích thước vật lý không khả dụng.")

    fo = findings.get("follicles")
    if not isinstance(fo, dict):
        danh_sach_phep_do = findings.get("measurements")
        fo = danh_sach_phep_do.get("follicles") if isinstance(danh_sach_phep_do, dict) else None
    if not isinstance(fo, dict):
        fo = {}
    if fo.get("analysis_status") == "FAILED":
        lines.append("- Không thể phân tích các vùng trên mask; cần bác sĩ kiểm tra.")

    le = findings.get("lesion")
    if isinstance(le, dict) and le.get("present") is True:
        if pixel_spacing_valid:
            d1 = _fmt(le.get("longest_diameter_mm"), "mm")
            d2 = _fmt(le.get("perpendicular_diameter_mm"), "mm")
            area_le = _fmt(le.get("area_mm2"), "mm²")
            lines.append(f"- Tổn thương: kích thước {d1} × {d2}, diện tích {area_le}.")
        else:
            lines.append("- Tổn thương: kích thước vật lý không khả dụng.")
    elif isinstance(le, dict) and le.get("present") is False:
        lines.append("- Không có tổn thương được ghi nhận trên mask hiện tại.")
    else:
        lines.append("- Chưa có dữ liệu mask tổn thương để báo cáo.")

    if not pixel_spacing_valid:
        lines.append("- Pixel spacing: cần giá trị hợp lệ; kích thước hiện hiển thị theo pixel.")

    lines.append("")
    lines.append("THÔNG TIN NGHIÊN CỨU (RUO):")
    lines.append(
        "- Phạm vi nghiên cứu RUO; phần kết luận, phân loại và định hướng chuyên môn do bác sĩ phụ trách hoàn thiện."
    )
    lines.append(
        "- Độ tin cậy U-Net đo chất lượng đường viền phân đoạn pixel; không phải xác suất ác tính (malignancy probability)."
    )

    lines.append("")
    lines.append(REPORT_RUO_DISCLAIMER)
    return "\n".join(lines)


def build_patient_friendly_summary(_findings: dict) -> dict:
    """Return a neutral RUO notice; patient-facing clinical summaries are disabled."""
    return {
        "summary_title": "THÔNG TIN NGHIÊN CỨU RUO",
        "side": "chưa xác định",
        "status_color": "GRAY",
        "status_label": "Nội dung trao đổi cùng bác sĩ",
        "explanation": ("Bác sĩ phụ trách giải thích thông tin hình ảnh trong buổi trao đổi kết quả."),
        "size_description": "Thông tin kích thước được bác sĩ trình bày theo phép đo và thông số hiệu chuẩn của ảnh.",
        "follicles_note": "Số nang được bác sĩ đánh giá theo toàn bộ hình ảnh và bối cảnh chuyên môn.",
        "lifestyle_advice": [],
        "disclaimer": ("Tài liệu nghiên cứu RUO · Thông tin chuyên môn do bác sĩ phụ trách đánh giá và xác nhận."),
    }


def build_patient_friendly_report_text(f: dict) -> str:
    """Return a fail-safe RUO notice without patient-directed advice or case-derived claims."""
    s = build_patient_friendly_summary(f)
    lines = [
        f"=== {s['summary_title']} ===",
        s["explanation"],
        s["disclaimer"],
    ]
    return "\n".join(lines)


# Backward compatibility aliases
khop_gia_tri_so = numbers_match
xay_dung_bao_cao_dau_hieu_co_cau_truc = build_structured_findings_report
xay_dung_tom_tat_than_thien_cho_benh_nhan = build_patient_friendly_summary
xay_dung_van_ban_bao_cao_than_thien_cho_benh_nhan = build_patient_friendly_report_text
