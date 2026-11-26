"""Render a research-use-only ultrasound report draft as an A4 PDF."""

import logging
import math
import os
import re
from dataclasses import dataclass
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
from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from backend.services.measurement_safety import TRUSTED_CALIBRATION_SOURCES

logger = logging.getLogger(__name__)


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


class SavedCaseReportData(dict[str, Any]):
    """Report data assembled by the case router from persisted records."""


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
                    logger.debug("Font %s unavailable: %s", reg_name, e)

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
        def display_date(value):
            match = re.match(r"^(\d{4})-(\d{2})-(\d{2})", str(value or ""))
            return "/".join(reversed(match.groups())) if match else value or "Chưa ghi nhận"

        order_date = display_date(raw_data.get("orderDate") or raw_data.get("study_date"))
        completed_date = display_date(raw_data.get("completedDate"))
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
        saved_case = isinstance(raw_data, SavedCaseReportData)
        side_findings = {"R": [], "L": [], "U": []}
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
                if saved_case:
                    if row.get("reviewed") is not True or row.get("draft") is True:
                        continue
                    findings = []
                    for key, label in (
                        ("morphology", "Mô tả"), ("notes", "Ghi chú bác sĩ"),
                        ("doppler", "Điểm Doppler"), ("follicle_count", "Số nang đã xác nhận"),
                    ):
                        value = row.get(key)
                        if key == "notes" and value == row.get("morphology"):
                            continue
                        if isinstance(value, (str, int)) and not isinstance(value, bool) and str(value).strip():
                            findings.append(f"{label}: {value}")
                    findings.extend(f"{label} {value}" for label, value in (("D1", d1), ("D2", d2)) if value)
                    orads = re.fullmatch(r"(?:O[- ]?RADS\s*)?([0-5])", str(row.get("orads", "")).strip(), re.IGNORECASE)
                    if orads:
                        findings.append(f"O-RADS {orads[1]}")
                    if findings:
                        side_findings[side if side in ("R", "L") else "U"].append(" · ".join(findings))
                    continue
                values = (
                    f"D1 = {d1 or 'chưa ghi nhận'}, D2 = {d2 or 'chưa ghi nhận'}, "
                    f"diện tích = {area or 'chưa ghi nhận'}."
                    if any((d1, d2, area))
                    else "Số đo: chờ ghi nhận."
                )
                provenance = "Rà soát" if row.get("reviewed") is True else "AI đề xuất"
                image_measurements.append(f"Ảnh {index} · {side_label} · {provenance} · {values}")
        ruo_clinical_notice = "Mục mô tả được bác sĩ phụ trách hoàn thiện theo hồ sơ rà soát."
        clin_diag = raw_data.get("clinicalDiagnosis") if saved_case else "Phần ghi nhận chuyên môn do bác sĩ phụ trách hoàn thiện."
        clin_diag = clin_diag or "Chưa ghi nhận"
        ovary_r1 = ruo_clinical_notice
        ovary_r2 = ruo_clinical_notice
        ovary_r3 = "" if isinstance(rows, list) else measurement_text
        ovary_r4 = ruo_clinical_notice
        ovary_l1 = ruo_clinical_notice
        douglas = ruo_clinical_notice

        conc1 = "" if saved_case else "Mục kết luận do bác sĩ phụ trách hoàn thiện."
        conc2 = "" if saved_case else "Nội dung đề nghị theo quy trình chuyên môn của cơ sở."
        doc_title = raw_data.get("doctorTitle") or "Chưa ghi nhận"
        doc_name = (
            raw_data.get("doctorName")
            or raw_data.get("assigned_physician_name")
            or raw_data.get("doctor_name")
            or "Chưa ghi nhận"
        )
        report_title = "BÁO CÁO NGHIÊN CỨU RUO — HỖ TRỢ RÀ SOÁT HÌNH ẢNH"
        footer_approved = "Bản nháp nghiên cứu · bác sĩ phụ trách hoàn thiện."

        if verified_signoff is not None:
            doc_title = verified_signoff.doctor_title or "Bác sĩ"
            doc_name = verified_signoff.doctor_name
            report_title = (
                "PHIẾU KẾT QUẢ SIÊU ÂM BUỒNG TRỨNG"
                if verified_signoff.status == "APPROVED"
                else "PHIẾU KẾT QUẢ SIÊU ÂM BUỒNG TRỨNG — KÝ DUYỆT SƠ BỘ"
            )
            footer_approved = f"Bác sĩ ký: {doc_name} · Ngày ký: {verified_signoff.signed_at} (UTC)"
            conc1 = f"Kết luận chuyên môn: {verified_signoff.conclusion}"
            extra_parts: list[str] = []
            if verified_signoff.recommendations:
                extra_parts.append(f"Đề nghị: {verified_signoff.recommendations}")
            if not saved_case and verified_signoff.orads_category:
                extra_parts.append(f"Phân loại O-RADS: {verified_signoff.orads_category}")
            if not saved_case and verified_signoff.iota_adnex_risk is not None:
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
            "patientDob": display_date(pdob),
            "patientAge": raw_data.get("patientAge") or "",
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
            "signingContext": raw_data.get("signingLocation") or "" if verified_signoff is not None else "",
            # Approval must come from a persisted server-side workflow, never
            # from a caller-supplied report dictionary.
            "footerApprovedBy": footer_approved,
            "researchDisclosure": ("DỮ LIỆU TỔNG HỢP · " if raw_data.get("syntheticData") else "")
            + "CHỈ DÙNG CHO NGHIÊN CỨU · KHÔNG PHÁT HÀNH LÂM SÀNG",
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
        for key in ("conclusion_l1", "conclusion_l2"):
            normalized[key] = normalized[key].replace("\r\n", "\n").replace("\n", "<br/>")
        normalized["imageMeasurements"] = [
            escape(row).replace("\r\n", "\n").replace("\n", "<br/>") for row in image_measurements
        ]
        normalized["sideNotes"] = [escape(note) for note in raw_data.get("sideNotes", [])] if saved_case else []
        normalized["savedCase"] = saved_case
        normalized["menopause"] = escape(raw_data.get("menopause") or "") if saved_case else ""
        normalized["sideFindings"] = {
            side: [escape(row).replace("\r\n", "\n").replace("\n", "<br/>") for row in findings]
            for side, findings in side_findings.items()
        }
        normalized["reportImages"] = raw_data.get("reportImages") or [] if saved_case else []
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
        """Generate an A4 PDF with registered TrueType Unicode fonts."""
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
        if data["departmentName"] != "Chưa ghi nhận":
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
        story.append(Spacer(1, 2 * mm))

        # 3. Patient Info Table
        info_data = [
            [
                Paragraph("<b>Mã BN (PID):</b>", self.body_style),
                Paragraph(data["patientId"], self.body_style),
                Paragraph("<b>Ngày siêu âm:</b>", self.body_style),
                Paragraph(data["orderDate"], self.body_style),
            ],
            [
                Paragraph("<b>Họ và tên:</b>", self.body_style),
                Paragraph(f"<b>{data['patientName']}</b>", self.bold_body_style),
                Paragraph("<b>Giới tính:</b>", self.body_style),
                Paragraph(data["patientGender"], self.body_style),
            ],
            [
                Paragraph("<b>Tuổi lúc khám:</b>", self.body_style),
                Paragraph(data["patientAge"] or "Chưa ghi nhận", self.body_style),
                Paragraph("<b>Ngày sinh:</b>", self.body_style),
                Paragraph(data["patientDob"], self.body_style),
            ],
            [
                Paragraph("<b>Ngày hoàn tất:</b>", self.body_style),
                Paragraph(data["completedDate"], self.body_style),
                Paragraph("<b>Mã RPID:</b>", self.body_style),
                Paragraph(data["rpid"], self.body_style),
            ],
        ]
        if data["savedCase"]:
            info_data[2:] = [[
                Paragraph("<b>Ngày sinh:</b>", self.body_style),
                Paragraph(data["patientDob"], self.body_style),
                Paragraph("<b>Mã ca khám:</b>", self.body_style),
                Paragraph(data["rpid"], self.body_style),
            ]]
            if data["menopause"]:
                info_data.append([
                    Paragraph("<b>Mãn kinh:</b>", self.body_style),
                    Paragraph(data["menopause"], self.body_style), "", "",
                ])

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

        side_labels = {"R": "Buồng trứng phải", "L": "Buồng trứng trái", "U": "Chưa xác định bên"}
        if data["savedCase"]:
            story.append(Paragraph("I. Mô tả siêu âm", self.section_heading))
            for side, label in side_labels.items():
                findings = data["sideFindings"][side]
                status = [note.split(" · ", 1)[1] for note in data["sideNotes"] if note.startswith(f"{label} · ")]
                if side == "U" and not findings:
                    continue
                story.append(Paragraph(label, self.bold_body_style))
                story.extend(Paragraph(row, self.body_style) for row in status + findings or ["Chưa ghi nhận kết quả"])
        else:
            for field, label in (("clinicalDiagnosis", "Chỉ định lâm sàng"), ("technique", "Kỹ thuật")):
                if data[field] != "Chưa ghi nhận":
                    story.append(Paragraph(f"<b>{label}:</b> {data[field]}", self.body_style))
            if data["ovary_r3"]:
                story.append(Paragraph(data["ovary_r3"], self.body_style))
            if data["imageMeasurements"]:
                story.append(Paragraph("GHI NHẬN THEO ẢNH", self.section_heading))
                story.extend(Paragraph(row, self.body_style) for row in data["imageMeasurements"])
        if data["reportImages"]:
            story.append(Paragraph("II. Hình ảnh siêu âm", self.section_heading))
            labels, pictures = [], []
            for index, item in enumerate(data["reportImages"], 1):
                side = side_labels.get(item["laterality"], "Chưa xác định bên")
                labels.append(Paragraph(f"{side} · Ảnh số {index:02} · Ảnh gốc", self.body_style))
                pictures.append(Image(BytesIO(item["raw"]), width=88 * mm, height=46 * mm, kind="proportional"))
            story.append(Table([labels, pictures], colWidths=[92 * mm] * len(pictures), splitByRow=False))
        story.append(Spacer(1, 3 * mm))

        # 5. Conclusion
        if data["savedCase"] or data["conclusion_l1"] or data["conclusion_l2"]:
            story.append(Paragraph("III. Kết luận" if data["savedCase"] else "KẾT LUẬN", self.section_heading))
        if data["conclusion_l1"]:
            story.append(Paragraph(f"<b>{data['conclusion_l1']}</b>", self.bold_body_style))
        if data["conclusion_l2"]:
            story.append(Paragraph(data["conclusion_l2"], self.body_style))
        if data["savedCase"] and not data["conclusion_l1"]:
            story.append(Paragraph("Chưa có kết luận được bác sĩ xác nhận.", self.body_style))
        if data["signingContext"]:
            story.append(Paragraph(data["signingContext"], self.body_style))
        story.append(Paragraph(data["footerApprovedBy"], self.kieu_thong_bao_ban_nhap))
        if data["savedCase"]:
            signature = [
                [Paragraph("<b>BÁC SĨ PHỤ TRÁCH</b>", self.body_style)],
                [Paragraph("(Ký, ghi rõ họ tên)", self.body_style)],
                [Spacer(1, 18 * mm)],
                [Paragraph(data["doctorName"] if data["doctorName"] != "Chưa ghi nhận" else "", self.bold_body_style)],
            ]
            story.append(Table(signature, colWidths=[70 * mm], hAlign="RIGHT", splitByRow=False))

        def draw_research_disclosure(canvas, _document):
            canvas.saveState()
            canvas.setFont(self.body_style.fontName, 8)
            canvas.drawCentredString(A4[0] / 2, 5 * mm, data["researchDisclosure"])
            canvas.restoreState()

        doc.build(story, onFirstPage=draw_research_disclosure, onLaterPages=draw_research_disclosure)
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
        or measurements.get("calibration_source") not in (TRUSTED_CALIBRATION_SOURCES if saved_review else ("DICOM", "MANUAL"))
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
    follicle_review = findings.get("follicle_review") if isinstance(findings.get("follicle_review"), dict) else {}
    confirmed = fo.get("confirmed") is True or follicle_review.get("confirmed") is True or findings.get("confirm_follicles") is True

    if fo.get("analysis_status") == "FAILED":
        lines.append("- Không thể phân tích các vùng trên mask; cần bác sĩ kiểm tra.")
    elif confirmed:
        if type(fo.get("count")) is int and fo["count"] == 0:
            pass
        elif type(fo.get("count")) is int and 0 < fo["count"] <= 25_000_000:
            count = fo["count"]
            in_range = fo.get("count_in_range")
            if (
                not pixel_spacing_valid
                or type(in_range) is not int
                or not 0 <= in_range <= count
            ):
                in_range = None
            lines.append(
                f"- Số vùng ứng viên trên mask: {count} "
                f"(trong khoảng kích thước cấu hình: {in_range if in_range is not None else 'không xác định'})."
            )
        elif fo.get("count") is not None:
            lines.append("- Số vùng ứng viên trên mask: không xác định do dữ liệu đếm không hợp lệ.")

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

# Backward compatibility alias
xay_dung_bao_cao_dau_hieu_co_cau_truc = build_structured_findings_report
