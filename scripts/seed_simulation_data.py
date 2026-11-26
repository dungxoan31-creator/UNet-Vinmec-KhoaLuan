"""
Comprehensive Clinical Simulation & Synthetic Data Generator for Ovarian Ultrasound AI Workstation.
Populates rich, natural, clinically accurate data across all application screens:
- Admin Dashboard, Executive Reports & Doctor Productivity
- Worklist (Cases list with pagination, search, status & date filters)
- Case Detail & Timeline (Longitudinal patient visits)
- Workstation Viewer (dual-sided images, simulated U-Net++ masks, calipers, notes)
- Admin Reports (6 BI KPI charts: O-RADS, Lesions, Trend, HITL actions, IQA, Demographics)
- Notifications & WORM Audit Trail (FDA 21 CFR Part 11 / ISO 27799)
- Verified Sign-off and Exportable RUO Clinical PDF Reports

Strict Compliance:
- 2 Actors Model: DOCTOR and ADMIN only (no technician).
- Patient Identity: HMAC-SHA256 hashed National IDs (APP_PATIENT_PID_HMAC_SECRET).
- Image Constraint: Maximum TWO ultrasound images per examination case.
- Model: U-Net++ ResNet34 scSE Letterbox Resize 512x512.
- Local SQLite WAL Database.
- RUO (Research Use Only) compliance notices on all simulated records.

Author: Senior Healthcare Data Engineer & Clinical Informatics Specialist
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
import shutil
import sqlite3
import sys
from datetime import UTC, date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import numpy as np

# Resolve project root
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Python 3.12 sqlite3 datetime adapter registration
sqlite3.register_adapter(datetime, lambda dt: dt.isoformat(sep=" "))
sqlite3.register_adapter(date, lambda d: d.isoformat())

from backend.core.patient_identity import (
    bi_mat_pid_benh_nhan,
    ma_bam_ma_benh_nhan,
    ma_khoa_pid_benh_nhan,
)
from backend.services.inference_engine import InferenceEngine

REPORT_TIMEZONE = timezone(timedelta(hours=7))

# -----------------------------------------------------------------------------
# AUTHENTIC VIETNAMESE NAME REPOSITORIES
# -----------------------------------------------------------------------------
HO_VIET_NAM: list[str] = [
    "Nguyễn", "Trần", "Lê", "Phạm", "Hoàng", "Huỳnh", "Phan", "Vũ", "Võ", "Đặng",
    "Bùi", "Đỗ", "Hồ", "Ngô", "Dương", "Lý", "Đinh", "Đoàn", "Trịnh", "Mai",
    "Lương", "Lâm", "Trương", "Chu", "Tạ", "Phùng", "Quách", "Cao", "Hà", "Đào",
]

DEM_NU: list[str] = [
    "Thị", "Thu", "Thanh", "Ngọc", "Phương", "Quỳnh", "Bích", "Mỹ", "Kim", "Diệu",
    "Thảo", "Hải", "Lan", "Ánh", "Hồng", "Mai", "Cẩm", "Thúy", "Minh", "Tuyết",
    "Trúc", "Hoàng", "Thục", "Hà", "Gia",
]

TEN_NU: list[str] = [
    "Hương", "Phương", "Thảo", "Chi", "Linh", "Ngân", "Yến", "Châu", "Ngọc", "Dương",
    "My", "Oanh", "Hà", "Trang", "Hằng", "Mai", "Ly", "Trâm", "Anh", "Tiên",
    "Duyên", "Hạnh", "Uyên", "Quyên", "Hợp", "Vi", "Quỳnh", "Dung", "Tuyết", "Trúc",
    "Đoan", "Nga", "Nhung", "Vy", "Vân", "Hiền", "Phượng", "Tâm", "Thủy", "Huyền",
]

# -----------------------------------------------------------------------------
# AUTHENTIC CLINICAL INDICATIONS (VIETNAMESE HOSPITALS)
# -----------------------------------------------------------------------------
CLINICAL_INDICATIONS_TEMPLATES: list[str] = [
    "Đau tức hạ vị âm ỉ kéo dài 3 tuần lệch trái, tiểu buốt nhẹ, siêu âm phát hiện nang buồng trứng trái phản âm hỗn hợp.",
    "Kiểm tra sức khỏe phụ khoa định kỳ, ghi nhận khối dạng nang buồng trứng phải kích thước ~42x35mm.",
    "Đau bụng cấp vùng hố chậu phải kèm buồn nôn sau vận động mạnh, siêu âm cấp cứu theo dõi xoắn cuống u buồng trứng.",
    "Tầm soát ung thư phụ khoa định kỳ; gia đình có tiền sử K buồng trứng; xét nghiệm CA-125 = 48.5 U/mL, HE4 = 62.1 pmol/L.",
    "Rong kinh kéo dài 2 chu kỳ, thống kinh nặng tăng dần, siêu âm nghi ngờ nang lạc nội mạc tử cung (Chocolate cyst).",
    "Khám tiền hôn nhân, phát hiện u bì buồng trứng (Dermoid cyst) kích thước 46x38mm có vách mỏng và nốt Rokitansky.",
    "Đau trằn nặng vùng tiểu khung, tiền sử mổ bóc u buồng trứng 1 năm trước, siêu âm đánh giá tái phát.",
    "Phụ nữ sau mãn kinh 5 năm, ra huyết âm đạo bất thường, siêu âm thấy buồng trứng trái có khối đặc tăng sinh mạch.",
    "Theo dõi tiến triển nang cơ năng buồng trứng phải kích thước 32mm sau 2 tháng điều trị nội khoa.",
    "Đau buốt hố chậu trái khi quan hệ tình dục, siêu âm theo dõi nang hoàng thể xuất huyết.",
    "Khám hiếm muộn 2 năm, siêu âm đếm nang thứ cấp (AFC) và phát hiện khối u nang tuyến thanh dịch buồng trứng phải.",
    "Bụng chướng to dần 2 tháng, sụt 2kg, siêu âm phát hiện khối u buồng trứng đa thùy kích thước lớn kèm ít dịch túi cùng Douglas.",
    "Rối loạn kinh nguyệt 4 tháng, kinh thưa, siêu âm hình ảnh buồng trứng đa nang hai bên (PCOS) kèm nang hoàng thể bên phải.",
    "Đau bụng âm ỉ vùng hố chậu phải trước kỳ kinh, siêu âm phát hiện u nang tuyến nhầy kích thước ~58mm.",
    "Khám thai 8 tuần, tình cờ phát hiện u nang hoàng thể thai kỳ buồng trứng trái kích thước ~36mm bờ đều rõ.",
    "Theo dõi định kỳ u lạc nội mạc tử cung buồng trứng sau điều trị ức chế GnRH 3 tháng.",
    "Khám phụ khoa sau mãn kinh, phát hiện khối u đặc buồng trứng trái kích thước 38mm nghi Thecoma.",
    "Chướng bụng kèm cảm giác nặng bụng dưới, xét nghiệm chỉ số ROMA nguy cơ cao, siêu âm đánh giá u buồng trứng.",
    "Đau âm ỉ hố chậu trái chu kỳ thứ 3 liên tiếp, siêu âm thấy nang đơn thùy dịch trong d=28mm.",
    "Kiểm tra định kỳ sau phẫu thuật nội soi bóc u quái buồng trứng 6 tháng.",
    "Chậm kinh 12 ngày kèm đau nhói hạ vị, siêu âm loại trừ thai ngoài tử cung và u buồng trứng biến chứng.",
    "Khám sàng lọc gói Vinmec Tiền mãn kinh, siêu âm phân loại IOTA/O-RADS hai buồng trứng.",
    "Rong huyết bất thường sau chu kỳ kinh, siêu âm đầu dò âm đạo kiểm tra nội mạc tử cung và hai phần phụ.",
    "Đau tức vùng hạ vị khi đi lại, tiền sử nang đơn thuần buồng trứng trái d=34mm, siêu âm kiểm tra tiến triển.",
    "Kiểm tra định kỳ nhân viên văn phòng, siêu âm phát hiện u nang tuyến thanh dịch buồng trứng trái d=40mm.",
]

# -----------------------------------------------------------------------------
# 16 DETAILED CANONICAL CLINICAL PATHOLOGY PROFILES (O-RADS 0-5 & IOTA)
# -----------------------------------------------------------------------------
PATHOLOGY_PROFILES: list[dict[str, Any]] = [
    {
        "lesion_type": "U quái (Dermoid cyst)",
        "orads": "O-RADS 2",
        "category": "U quái (Dermoid cyst)",
        "morphology": "Khối u bì có nốt Rokitansky, phản âm dày dạng bóng cản, vách mỏng nhẵn, không tăng sinh mạch.",
        "notes": "Điển hình u bì buồng trứng lành tính (Dermoid cyst). Khuyến nghị theo dõi định kỳ hoặc bóc u nội soi bảo tồn mô buồng trứng lành.",
        "recommendation": "Theo dõi siêu âm định kỳ sau 6 tháng hoặc hội chẩn phẫu thuật nội soi bảo tồn mô lành.",
        "max_d": 46.5,
        "ortho_d": 35.2,
        "color_score": 1,
    },
    {
        "lesion_type": "Nang lạc nội mạc tử cung (Chocolate cyst)",
        "orads": "O-RADS 3",
        "category": "Nang lạc nội mạc tử cung (Chocolate cyst)",
        "morphology": "Nang phản âm kém dạng kính mờ đồng nhất, không có chồi hay thành phần đặc, viền tăng âm nhẹ.",
        "notes": "Nang lạc nội mạc tử cung (Endometrioma), kích thước trung bình. Khuyến nghị kiểm tra định kỳ 3 tháng hoặc điều trị nội khoa.",
        "recommendation": "Tái khám kiểm tra sau 3 tháng hoặc đánh giá chỉ định phẫu thuật nếu đau hạ vị tăng dần.",
        "max_d": 52.8,
        "ortho_d": 41.0,
        "color_score": 1,
    },
    {
        "lesion_type": "U nang tuyến thanh dịch",
        "orads": "O-RADS 3",
        "category": "U nang tuyến thanh dịch",
        "morphology": "Nang đơn thùy, dịch trong đồng nhất, thành mỏng nhẵn <3mm, không có nụ sùi nội nang.",
        "notes": "U nang tuyến thanh dịch lành tính, bờ đều rõ nét. Bác sĩ hiệu chỉnh thước đo D1/D2 theo lát cắt chuẩn. Theo dõi sau 3 tháng.",
        "recommendation": "Tái khám siêu âm chuyên khoa Phụ sản Vinmec sau 3 tháng.",
        "max_d": 38.4,
        "ortho_d": 30.1,
        "color_score": 1,
    },
    {
        "lesion_type": "Nang đơn giản",
        "orads": "O-RADS 2",
        "category": "Nang đơn giản",
        "morphology": "Nang trống âm hoàn toàn, thành mỏng trơn láng, tăng âm thành sau, không vách, không chồi.",
        "notes": "Nang đơn giản lành tính, hình thái nang cơ năng buồng trứng. Hẹn tái khám sau sạch kinh 1 chu kỳ để đánh giá thoái lui.",
        "recommendation": "Tái khám sau sạch kinh 1 chu kỳ kinh tiếp theo.",
        "max_d": 29.5,
        "ortho_d": 24.2,
        "color_score": 1,
    },
    {
        "lesion_type": "U nang tuyến nhầy",
        "orads": "O-RADS 4",
        "category": "U nang tuyến nhầy",
        "morphology": "Khối u đa thùy kích thước lớn, dịch phản âm lợn cợn nhẹ, có nhiều vách mỏng ngăn cách rõ, Doppler điểm 2.",
        "notes": "U nang tuyến nhầy buồng trứng, kích thước >50mm, O-RADS 4 nguy cơ ác tính trung bình. Đề nghị hội chẩn chuyên khoa Phụ sản Vinmec.",
        "recommendation": "Hội chẩn chuyên khoa Phụ sản Vinmec, xét nghiệm bộ dấu ấn ung thư HE4 và CA-125.",
        "max_d": 68.2,
        "ortho_d": 54.6,
        "color_score": 2,
    },
    {
        "lesion_type": "Ung thư buồng trứng ác tính (Carcinoma)",
        "orads": "O-RADS 5",
        "category": "Ung thư / ác tính",
        "morphology": "Khối u đặc không đều, tăng sinh mạch mạnh Doppler điểm 4, có nhiều chồi sùi bờ nham nhở và ít dịch túi cùng Douglas.",
        "notes": "CẢNH BÁO: Khối u buồng trứng nghi ngờ ác tính cao (O-RADS 5). Đề nghị chụp MRI tiểu khung và xét nghiệm bộ dấu ấn HE4 + CA-125 (ROMA) khẩn.",
        "recommendation": "Chỉ định chụp MRI tiểu khung có tiêm thuốc đối quang từ và hội chẩn Ung bướu phụ khoa khẩn cấp.",
        "max_d": 74.0,
        "ortho_d": 58.5,
        "color_score": 4,
    },
    {
        "lesion_type": "Buồng trứng bình thường",
        "orads": "O-RADS 1",
        "category": "Buồng trứng bình thường",
        "morphology": "Nhu mô buồng trứng kích thước bình thường, có vài nang noãn kích thước nhỏ <10mm rải rác ở ngoại vi, không khối khu trú.",
        "notes": "Hình thái buồng trứng bình thường phù hợp lứa tuổi và giai đoạn chu kỳ kinh nguyệt. Kết luận O-RADS 1 sinh lý.",
        "recommendation": "Khám sức khỏe phụ khoa định kỳ hàng năm.",
        "max_d": 18.5,
        "ortho_d": 14.0,
        "color_score": 1,
    },
    {
        "lesion_type": "U tế bào vỏ (Thecoma)",
        "orads": "O-RADS 3",
        "category": "U tế bào vỏ (Thecoma)",
        "morphology": "Khối u đặc phản âm kém đồng nhất, bóng cản âm thành sau rõ, bờ u rõ ràng, không xâm lấn xung quanh.",
        "notes": "Khối u đặc buồng trứng lành tính (nghi Thecoma). Cần theo dõi sát triệu chứng nội tiết tố nữ và hội chẩn chuyên khoa.",
        "recommendation": "Hội chẩn chuyên khoa Sản Phụ khoa và theo dõi định kỳ sau 3 tháng.",
        "max_d": 41.2,
        "ortho_d": 33.7,
        "color_score": 2,
    },
    {
        "lesion_type": "Nang buồng trứng chưa phân loại (O-RADS 0)",
        "orads": "O-RADS 0",
        "category": "Khác / Chưa ghi nhận",
        "morphology": "Hình ảnh siêu âm bị hạn chế do nhiều hơi đại tràng che khuất, chưa khám trọn vẹn buồng trứng phải.",
        "notes": "Đánh giá chưa hoàn tất (O-RADS 0) do hạn chế kỹ thuật. Đề nghị siêu âm lại sau chuẩn bị ruột hoặc chỉ định chụp MRI tiểu khung.",
        "recommendation": "Siêu âm lại sau khi chuẩn bị ruột hoặc chụp MRI tiểu khung.",
        "max_d": 22.0,
        "ortho_d": 18.0,
        "color_score": 1,
    },
    {
        "lesion_type": "Nang hoàng thể xuất huyết",
        "orads": "O-RADS 2",
        "category": "Nang đơn giản",
        "morphology": "Nang có mạng lưới sợi fibrin bên trong (lưới nhện), thành dày tăng âm nhẹ, không có dòng máu bên trong sợi fibrin.",
        "notes": "Nang hoàng thể xuất huyết cơ năng lành tính (O-RADS 2). Khuyến nghị nghỉ ngơi, tránh vận động gắng sức và siêu âm lại sau kỳ kinh.",
        "recommendation": "Tái khám siêu âm sau sạch kinh chu kỳ tới để xác nhận thoái triển.",
        "max_d": 36.5,
        "ortho_d": 28.0,
        "color_score": 1,
    },
    {
        "lesion_type": "U nang tuyến nhầy",
        "orads": "O-RADS 4",
        "category": "U nang tuyến nhầy",
        "morphology": "U nang tuyến nhầy buồng trứng kích thước 62mm, cấu trúc nhiều vách mỏng, dịch phản âm lợn cợn nhẹ, không chồi sùi.",
        "notes": "U nang tuyến nhầy buồng trứng O-RADS 4. Khuyến nghị hội chẩn chuyên khoa Sản Phụ khoa Vinmec để lên kế hoạch can thiệp.",
        "recommendation": "Tư vấn phẫu thuật nội soi bóc u hoặc cắt phần phụ.",
        "max_d": 62.0,
        "ortho_d": 48.0,
        "color_score": 2,
    },
    {
        "lesion_type": "Nang lạc nội mạc tử cung (Chocolate cyst)",
        "orads": "O-RADS 3",
        "category": "Nang lạc nội mạc tử cung (Chocolate cyst)",
        "morphology": "Nang buồng trứng echo kém đồng nhất dạng kính mờ, bờ đều rõ, kích thước 45mm, phù hợp lạc nội mạc tử cung.",
        "notes": "Nang lạc nội mạc tử cung (Chocolate cyst) O-RADS 3. Đề nghị kiểm tra sau 3 tháng hoặc điều trị nội khoa.",
        "recommendation": "Điều trị nội khoa bảo tồn và kiểm tra lại sau 3 tháng.",
        "max_d": 45.0,
        "ortho_d": 36.0,
        "color_score": 1,
    },
    {
        "lesion_type": "U xơ buồng trứng (Fibroma)",
        "orads": "O-RADS 3",
        "category": "U tế bào vỏ (Thecoma)",
        "morphology": "Khối u đặc giảm âm rõ, có bóng cản âm dạng sọc sau u, ranh giới rõ với nhu mô xung quanh.",
        "notes": "U xơ buồng trứng lành tính (Fibroma), không có dấu hiệu ác tính. Khuyến nghị hội chẩn chuyên khoa.",
        "recommendation": "Theo dõi định kỳ hoặc phẫu thuật bảo tồn nếu có triệu chứng chèn ép.",
        "max_d": 48.0,
        "ortho_d": 39.5,
        "color_score": 1,
    },
    {
        "lesion_type": "U nang tuyến nhầy giáp biên ác",
        "orads": "O-RADS 4",
        "category": "U nang tuyến nhầy",
        "morphology": "Khối đa thùy >10 vách, thành phần dịch không đồng nhất, vách dày không đều 3-4mm, Doppler điểm 2-3.",
        "notes": "U nang buồng trứng phức tạp nguy cơ giáp biên ác (O-RADS 4). Đề nghị phối hợp chụp MRI và làm chỉ số ROMA.",
        "recommendation": "Chỉ định MRI tiểu khung và xét nghiệm ROMA (CA-125 + HE4).",
        "max_d": 82.0,
        "ortho_d": 65.0,
        "color_score": 3,
    },
    {
        "lesion_type": "U tế bào hạt (Granulosa cell tumor)",
        "orads": "O-RADS 4",
        "category": "Ung thư / ác tính",
        "morphology": "Khối u hỗn hợp đặc - nang dạng bọt xơ d=54mm, tăng sinh mạch vừa, kèm quá sản nội mạc tử cung.",
        "notes": "Nghi ngờ u tế bào hạt buồng trứng có tiết Estrogen. Đề nghị sinh thiết nội mạc tử cung và hội chẩn ung phụ khoa.",
        "recommendation": "Hội chẩn Phụ khoa - Ung bướu Vinmec và xét nghiệm Estradiol máu.",
        "max_d": 54.0,
        "ortho_d": 42.5,
        "color_score": 3,
    },
    {
        "lesion_type": "Buồng trứng bình thường (Nang noãn trội)",
        "orads": "O-RADS 1",
        "category": "Buồng trứng bình thường",
        "morphology": "Buồng trứng kích thước bình thường, có một nang noãn trội d=21mm bờ mỏng đều, đang chuẩn bị phóng noãn.",
        "notes": "Nang noãn sinh lý bình thường giữa chu kỳ kinh (O-RADS 1).",
        "recommendation": "Không cần can thiệp y tế.",
        "max_d": 21.0,
        "ortho_d": 17.5,
        "color_score": 1,
    },
]


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(65536):
            h.update(chunk)
    return h.hexdigest()


def _signoff_digest(study_id: str, timestamp: datetime, details: dict[str, Any]) -> str:
    """Calculates canonical signoff digest matching backend/app/routers/cases.py."""
    audit_context_fields = {"actor_role_grants", "actor_is_global_admin", "actor_facility_context"}
    signed_fields = {key: value for key, value in details.items() if key not in audit_context_fields}
    payload = json.dumps(
        [study_id, timestamp.isoformat(), signed_fields],
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _tao_mat_na_rle_ellipse(
    chieu_rong: int = 512,
    chieu_cao: int = 512,
    tam_x: int = 256,
    tam_y: int = 256,
    ban_kinh_x: int = 60,
    ban_kinh_y: int = 45,
    goc_do: float = 15.0,
) -> dict[str, Any]:
    """Generates a smooth binary elliptical mask and encodes it via standard RLE."""
    y, x = np.ogrid[:chieu_cao, :chieu_rong]
    rad = math.radians(goc_do)
    cos_a, sin_a = math.cos(rad), math.sin(rad)
    x_rot = (x - tam_x) * cos_a + (y - tam_y) * sin_a
    y_rot = -(x - tam_x) * sin_a + (y - tam_y) * cos_a
    mask = ((x_rot / max(ban_kinh_x, 1)) ** 2 + (y_rot / max(ban_kinh_y, 1)) ** 2) <= 1.0
    return InferenceEngine.mask_to_rle(mask.astype(np.uint8))


def generate_patient_personas(count: int, seed: int = 42) -> list[dict[str, Any]]:
    """Generates authentic, unique Vietnamese female patient personas."""
    rng = random.Random(seed)
    patients: list[dict[str, Any]] = []
    used_names: set[str] = set()

    for idx in range(count):
        # Generate authentic unique Vietnamese female name
        for _ in range(50):
            ho = rng.choice(HO_VIET_NAM)
            dem = rng.choice(DEM_NU)
            ten = rng.choice(TEN_NU)
            full_name = f"{ho} {dem} {ten}"
            if full_name not in used_names:
                used_names.add(full_name)
                break
        else:
            full_name = f"Nguyễn Thị {rng.choice(TEN_NU)} ({idx + 1})"

        # Age distribution: 18 to 76
        # 20% <=30, 35% 31-40, 25% 41-50, 20% >50
        r_age = rng.random()
        if r_age < 0.20:
            age = rng.randint(18, 30)
        elif r_age < 0.55:
            age = rng.randint(31, 40)
        elif r_age < 0.80:
            age = rng.randint(41, 50)
        else:
            age = rng.randint(51, 76)

        birth_year = 2026 - age
        birth_month = rng.randint(1, 12)
        birth_day = rng.randint(1, 28)
        birth_date = f"{birth_year:04d}-{birth_month:02d}-{birth_day:02d}"

        # Menopausal status: strictly correlated with age
        if age <= 48:
            meno = "PRE"
        elif age >= 53:
            meno = "POST"
        else:
            meno = "POST" if rng.random() < 0.60 else "PRE"

        # Reserved fictional phone number
        phone = f"0912{idx + 100:06d}"[:10]
        national_id = f"0011{birth_year % 100:02d}{idx + 1001:06d}"

        patients.append(
            {
                "index": idx + 1,
                "name": full_name,
                "age": age,
                "birth_year": birth_year,
                "birth_date": birth_date,
                "meno": meno,
                "phone": phone,
                "national_id": national_id,
            }
        )

    return patients


def seed_simulation_cohort(
    db_path: Path,
    upload_dir: Path,
    case_count: int = 500,
    patient_count: int = 300,
    clean_synthetic: bool = True,
    clean_all: bool = False,
    dry_run: bool = False,
    seed: int = 42,
) -> dict[str, Any]:
    """
    Main seeding routine: populates comprehensive, realistic, internally consistent synthetic
    clinical data into the target SQLite database.
    """
    db_path = db_path.resolve()
    upload_dir = upload_dir.resolve()
    upload_dir.mkdir(parents=True, exist_ok=True)

    # Safety Check: Prevent accidental destruction of production databases
    db_path_str = str(db_path).lower()
    if "production" in db_path_str or "live" in db_path_str:
        raise RuntimeError(f"Database safety gate: Refusing to seed database at production path: {db_path}")

    con = sqlite3.connect(db_path, timeout=30.0)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON;")
    con.execute("PRAGMA journal_mode = WAL;")
    cur = con.cursor()

    # Step 1: Ensure required tables exist
    tables = {
        row[0]
        for row in cur.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
        ).fetchall()
    }
    required_tables = {
        "co_so_y_te",
        "nguoi_dung",
        "phan_quyen_nguoi_dung",
        "benh_nhan",
        "ca_kham",
        "hinh_anh",
        "ket_qua_ai",
        "danh_gia",
        "thong_bao",
        "nhat_ky_kiem_toan",
    }
    if not required_tables.issubset(tables):
        from sqlalchemy import create_engine

        from backend.db.database import Base, _run_sqlite_schema_migrations

        target_engine = create_engine(
            f"sqlite:///{db_path.as_posix()}",
            connect_args={"check_same_thread": False, "timeout": 30},
        )
        with target_engine.connect() as target_conn:
            target_conn.exec_driver_sql("BEGIN IMMEDIATE")
            Base.metadata.create_all(bind=target_conn, checkfirst=True)
            _run_sqlite_schema_migrations(target_conn)
            target_conn.commit()

        tables = {
            row[0]
            for row in cur.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
            ).fetchall()
        }

    vn_now = datetime.now(REPORT_TIMEZONE)
    vn_today = vn_now.date()
    now_utc = vn_now.astimezone(UTC).replace(tzinfo=None)
    _ = ma_khoa_pid_benh_nhan(bi_mat_pid_benh_nhan())

    # Step 2: Ensure Vinmec Facilities exist
    facility_specs = [
        ("fac-vinmec-times-city", "FAC-VINMEC-TC", "Bệnh viện ĐKQT Vinmec Times City"),
        ("fac-vinmec-smart-city", "FAC-VINMEC-SC", "Phòng khám ĐKQT Vinmec Smart City"),
        ("fac-vinmec-central-park", "FAC-VINMEC-CP", "Bệnh viện ĐKQT Vinmec Central Park"),
        ("fac-vinmec-da-nang", "FAC-VINMEC-DN", "Bệnh viện ĐKQT Vinmec Đà Nẵng"),
        ("fac-vinmec-hai-phong", "FAC-VINMEC-HP", "Bệnh viện ĐKQT Vinmec Hải Phòng"),
        ("fac-vinmec-ha-long", "FAC-VINMEC-HL", "Bệnh viện ĐKQT Vinmec Hạ Long"),
    ]
    if not dry_run:
        for fac_id, fac_code, fac_name in facility_specs:
            cur.execute(
                """
                INSERT INTO co_so_y_te (co_so_y_te_id, ma_co_so_viet_tat, ten, kich_hoat, cau_hinh_json, tao_luc)
                VALUES (?, ?, ?, 1, ?, ?)
                ON CONFLICT(co_so_y_te_id) DO UPDATE SET ten = excluded.ten, kich_hoat = 1
                """,
                (
                    fac_id,
                    fac_code,
                    fac_name,
                    json.dumps({"data_origin": "simulation_demo", "clinical_use": False}),
                    now_utc,
                ),
            )

    # Step 3: Staff Configuration (Strict 2-Actor Model: 1 Admin + 1 Medical Director + 12 Doctors)
    # Note: Schema enforces uq_user_role_grants_admin (exactly 1 user can hold ADMIN grant).
    staff_specs = [
        (
            "4feb3aa8-9fff-40a1-a3b9-420c7b0a449d",
            "admin",
            "Quản trị viên Hệ thống",
            "dungxoan31@gmail.com",
            "ADMIN",
            "fac-vinmec-times-city",
            "Quản trị viên Cấp cao",
            ["ADMIN", "DOCTOR"],
            True,
        ),
        (
            "b3e10006-dc4c-4ade-837d-553311ed0006",
            "doctor-minh-hoang",
            "PGS.TS.BS. Hoàng Đức Minh",
            "minh.hoangduc@vinmec.com",
            "DOCTOR",
            "fac-vinmec-times-city",
            "Giám đốc Chuyên môn / Medical Director",
            ["DOCTOR"],
            False,
        ),
        (
            "af54b161-dc4c-4ade-837d-553311ed0f8d",
            "doctor-9e4927460cb04007",
            "BS. Nguyễn Hữu Dũng",
            "dung.nguyenhuu3172004@gmail.com",
            "DOCTOR",
            "fac-vinmec-times-city",
            "Bác sĩ Chẩn đoán Hình ảnh",
            ["DOCTOR"],
            False,
        ),
        (
            "b3e10001-dc4c-4ade-837d-553311ed0001",
            "doctor-van-tran",
            "BSCKII. Trần Thị Thanh Vân",
            "van.tranthithanh@vinmec.com",
            "DOCTOR",
            "fac-vinmec-times-city",
            "Trưởng khoa Phụ sản",
            ["DOCTOR"],
            False,
        ),
        (
            "b3e10002-dc4c-4ade-837d-553311ed0002",
            "doctor-yen-le",
            "ThS.BS. Lê Hoàng Yến",
            "yen.lehoang@vinmec.com",
            "DOCTOR",
            "fac-vinmec-times-city",
            "Phó trưởng khoa CĐHA",
            ["DOCTOR"],
            False,
        ),
        (
            "b3e10003-dc4c-4ade-837d-553311ed0003",
            "doctor-trang-vu",
            "BSCKI. Vũ Thị Thu Trang",
            "trang.vuthithu@vinmec.com",
            "DOCTOR",
            "fac-vinmec-times-city",
            "Bác sĩ Sản Phụ khoa",
            ["DOCTOR"],
            False,
        ),
        (
            "b3e10004-dc4c-4ade-837d-553311ed0004",
            "doctor-huy-pham",
            "BSCKI. Phạm Quốc Huy",
            "huy.phamm@vinmec.com",
            "DOCTOR",
            "fac-vinmec-central-park",
            "Bác sĩ CĐHA",
            ["DOCTOR"],
            False,
        ),
        (
            "b3e10005-dc4c-4ade-837d-553311ed0005",
            "doctor-linh-do",
            "ThS.BS. Đỗ Thùy Linh",
            "linh.dothuy@vinmec.com",
            "DOCTOR",
            "fac-vinmec-da-nang",
            "Bác sĩ Sản Phụ khoa",
            ["DOCTOR"],
            False,
        ),
        (
            "b3e10007-dc4c-4ade-837d-553311ed0007",
            "doctor-ha-phan",
            "ThS.BS. Phan Thu Hà",
            "ha.phanthu@vinmec.com",
            "DOCTOR",
            "fac-vinmec-times-city",
            "Bác sĩ CĐHA",
            ["DOCTOR"],
            False,
        ),
        (
            "b3e10008-dc4c-4ade-837d-553311ed0008",
            "doctor-cuong-dang",
            "BSCKII. Đặng Quốc Cường",
            "cuong.dangquoc@vinmec.com",
            "DOCTOR",
            "fac-vinmec-central-park",
            "Bác sĩ Sản Phụ khoa",
            ["DOCTOR"],
            False,
        ),
        (
            "b3e10009-dc4c-4ade-837d-553311ed0009",
            "doctor-diep-bui",
            "BSCKI. Bùi Ngọc Diệp",
            "diep.buingoc@vinmec.com",
            "DOCTOR",
            "fac-vinmec-smart-city",
            "Bác sĩ CĐHA",
            ["DOCTOR"],
            False,
        ),
        (
            "b3e10010-dc4c-4ade-837d-553311ed0010",
            "doctor-nam-trinh",
            "ThS.BS. Trịnh Hoài Nam",
            "nam.trinhhoai@vinmec.com",
            "DOCTOR",
            "fac-vinmec-da-nang",
            "Bác sĩ CĐHA",
            ["DOCTOR"],
            False,
        ),
        (
            "b3e10011-dc4c-4ade-837d-553311ed0011",
            "doctor-lan-duong",
            "BSCKI. Dương Mai Lan",
            "lan.duongmai@vinmec.com",
            "DOCTOR",
            "fac-vinmec-times-city",
            "Bác sĩ Sản Phụ khoa",
            ["DOCTOR"],
            False,
        ),
        (
            "b3e10012-dc4c-4ade-837d-553311ed0012",
            "doctor-tuan-mai",
            "BSCKII. Mai Quốc Tuấn",
            "tuan.maiquoc@vinmec.com",
            "DOCTOR",
            "fac-vinmec-hai-phong",
            "Bác sĩ CĐHA",
            ["DOCTOR"],
            False,
        ),
    ]

    doctor_ids: list[str] = []
    if not dry_run:
        for (
            user_id,
            uname,
            fname,
            mail,
            primary_role,
            fac_id,
            title_str,
            roles,
            is_global,
        ) in staff_specs:
            cur.execute(
                """
                INSERT INTO nguoi_dung (
                    nguoi_dung_id, ho_va_ten, email, khoa_phong, tieu_de,
                    co_so_y_te_id, kich_hoat, email_da_xac_thuc,
                    phien_ban_token, tao_luc
                )
                VALUES (?, ?, ?, 'Khoa Chẩn đoán Hình ảnh & Sản Phụ khoa', ?, ?, 1, 1, 13, ?)
                ON CONFLICT(nguoi_dung_id) DO UPDATE SET
                    ho_va_ten = excluded.ho_va_ten,
                    email = excluded.email,
                    tieu_de = excluded.tieu_de,
                    co_so_y_te_id = excluded.co_so_y_te_id,
                    kich_hoat = 1,
                    email_da_xac_thuc = 1
                """,
                # Roles (and global administration) are written only as user_role_grants below.
                (user_id, fname, mail, title_str, fac_id, now_utc),
            )
            if primary_role == "DOCTOR" or "DOCTOR" in roles:
                doctor_ids.append(user_id)

            for r in roles:
                existing_grant = cur.execute(
                    "SELECT phan_quyen_nguoi_dung_id FROM phan_quyen_nguoi_dung WHERE nguoi_dung_id = ? AND vai_tro = ?",
                    (user_id, r),
                ).fetchone()
                if existing_grant:
                    continue
                if r == "ADMIN":
                    has_any_admin = cur.execute("SELECT phan_quyen_nguoi_dung_id FROM phan_quyen_nguoi_dung WHERE vai_tro = 'ADMIN'").fetchone()
                    if has_any_admin:
                        continue
                grant_id = f"grant-{user_id[:8]}-{r.lower()}"
                cur.execute(
                    """
                    INSERT INTO phan_quyen_nguoi_dung (phan_quyen_nguoi_dung_id, nguoi_dung_id, vai_tro, tao_luc)
                    VALUES (?, ?, ?, ?)
                    ON CONFLICT DO NOTHING
                    """,
                    (grant_id, user_id, r, now_utc.isoformat()),
                )

    # Step 4: Locate Source Image Assets
    source_image_pool: list[Path] = []
    dataset_dir = ROOT / "dataset" / "2d" / "images"
    if dataset_dir.is_dir():
        for p in sorted(dataset_dir.glob("*.JPG")):
            source_image_pool.append(p)
            if len(source_image_pool) >= 400:
                break
    if len(source_image_pool) < 20:
        fixture_dir = ROOT / "artifacts" / "synthetic_fixtures"
        if fixture_dir.is_dir():
            for name in (
                "synthetic_left.png",
                "synthetic_right.png",
                "synthetic_letterbox_640x480.png",
                "synthetic_left.jpg",
            ):
                fp = fixture_dir / name
                if fp.is_file():
                    source_image_pool.append(fp)

    if not source_image_pool:
        fallback_img = upload_dir / "fallback_sample.png"
        if not fallback_img.is_file():
            import cv2

            dummy = np.zeros((512, 512, 3), dtype=np.uint8)
            cv2.putText(dummy, "VINMEC ULTRASOUND RUO", (60, 256), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (200, 200, 200), 2)
            cv2.imwrite(str(fallback_img), dummy)
        source_image_pool.append(fallback_img)

    prepared_images: list[tuple[Path, str, int, int]] = []
    for idx, src in enumerate(source_image_pool):
        dest_filename = f"vinmec_us_{idx + 1:04d}_{src.suffix.lower().lstrip('.')}.jpg"
        dest_path = upload_dir / dest_filename
        if not dry_run and not dest_path.is_file():
            shutil.copy2(src, dest_path)
        sha = _sha256(dest_path) if dest_path.is_file() else _sha256(src)
        prepared_images.append((dest_path, sha, 512, 512))

    # Step 5: Safe targeted cleanup
    if not dry_run:
        if clean_all:
            for t_child in [
                "thong_bao",
                "su_kien_tuong_tac",
                "phien_tuong_tac",
                "dot_danh_gia",
                "su_kien_do_vung",
                "dot_gan_vung",
                "manual_mask_drafts",
                "danh_gia",
                "ket_qua_ai",
                "hinh_anh",
                "khoa_ca_kham",
                "ca_kham",
                "benh_nhan",
            ]:
                if t_child in tables:
                    cur.execute(f"DELETE FROM {t_child}")
        elif clean_synthetic:
            # Clean only synthetic records (with syn- or demo- prefixes) in strict reverse foreign-key order
            for stmt in [
                "DELETE FROM su_kien_tuong_tac WHERE phien_tuong_tac_id IN (SELECT phien_tuong_tac_id FROM phien_tuong_tac WHERE ca_kham_id LIKE 'syn-%' OR ca_kham_id LIKE 'demo-%') OR hinh_anh_id LIKE 'syn-%' OR hinh_anh_id LIKE 'demo-%' OR ket_qua_ai_id LIKE 'syn-%' OR ket_qua_ai_id LIKE 'demo-%'",
                "DELETE FROM phien_tuong_tac WHERE ca_kham_id LIKE 'syn-%' OR ca_kham_id LIKE 'demo-%'",
                "DELETE FROM dot_danh_gia WHERE ca_kham_id LIKE 'syn-%' OR ca_kham_id LIKE 'demo-%'",
                "DELETE FROM khoa_ca_kham WHERE ca_kham_id LIKE 'syn-%' OR ca_kham_id LIKE 'demo-%'",
                "DELETE FROM thong_bao WHERE thong_bao_id LIKE 'syn-%' OR thong_bao_id LIKE 'demo-%' OR ca_kham_id LIKE 'syn-%' OR ca_kham_id LIKE 'demo-%'",
                "DELETE FROM su_kien_do_vung WHERE su_kien_do_vung_id LIKE 'syn-%' OR su_kien_do_vung_id LIKE 'demo-%' OR dot_gan_vung_id IN (SELECT b.dot_gan_vung_id FROM dot_gan_vung b JOIN danh_gia r ON r.danh_gia_id = b.danh_gia_id JOIN hinh_anh i ON i.hinh_anh_id = r.hinh_anh_id WHERE b.dot_gan_vung_id LIKE 'syn-%' OR b.dot_gan_vung_id LIKE 'demo-%' OR i.ca_kham_id LIKE 'syn-%' OR i.ca_kham_id LIKE 'demo-%')",
                "DELETE FROM dot_gan_vung WHERE dot_gan_vung_id LIKE 'syn-%' OR dot_gan_vung_id LIKE 'demo-%' OR danh_gia_id IN (SELECT r.danh_gia_id FROM danh_gia r JOIN hinh_anh i ON i.hinh_anh_id = r.hinh_anh_id WHERE i.ca_kham_id LIKE 'syn-%' OR i.ca_kham_id LIKE 'demo-%')",
                "DELETE FROM danh_gia WHERE danh_gia_id LIKE 'syn-%' OR danh_gia_id LIKE 'demo-%' OR hinh_anh_id LIKE 'syn-%' OR hinh_anh_id LIKE 'demo-%'",
                "DELETE FROM ket_qua_ai WHERE ket_qua_ai_id LIKE 'syn-%' OR ket_qua_ai_id LIKE 'demo-%' OR hinh_anh_id LIKE 'syn-%' OR hinh_anh_id LIKE 'demo-%'",
                "DELETE FROM hinh_anh WHERE hinh_anh_id LIKE 'syn-%' OR hinh_anh_id LIKE 'demo-%' OR ca_kham_id LIKE 'syn-%' OR ca_kham_id LIKE 'demo-%'",
                "DELETE FROM ca_kham WHERE ca_kham_id LIKE 'syn-%' OR ca_kham_id LIKE 'demo-%'",
                "DELETE FROM benh_nhan WHERE (benh_nhan_id LIKE 'syn-%' OR benh_nhan_id LIKE 'demo-%') AND benh_nhan_id NOT IN (SELECT DISTINCT benh_nhan_id FROM ca_kham WHERE benh_nhan_id IS NOT NULL)",
            ]:
                table_name = stmt.split()[2]
                if table_name in tables:
                    cur.execute(stmt)

        con.commit()

    # Step 6: Generate Authentic Demographic Personas (300 Patients)
    patient_personas = generate_patient_personas(patient_count, seed=seed)
    patient_records: list[dict[str, Any]] = []
    doctors_by_facility = {
        facility_id: [staff for staff in staff_specs if staff[5] == facility_id and "DOCTOR" in staff[7] and not staff[8]]
        for facility_id, _, _ in facility_specs
    }
    staffed_facilities = [facility_id for facility_id, doctors in doctors_by_facility.items() if doctors]

    for i, pat in enumerate(patient_personas):
        p_dir_id = f"syn-pdir-{i + 1:04d}"
        p_code = f"PID-2611-{i + 101:04d}"
        preserved_fac = None
        if not dry_run:
            existing_pat = cur.execute(
                "SELECT co_so_y_te_id FROM benh_nhan WHERE benh_nhan_id = ?",
                (p_dir_id,),
            ).fetchone()
            if existing_pat is not None:
                preserved_fac = existing_pat[0]
        facility_id = preserved_fac or staffed_facilities[i % len(staffed_facilities)]
        if facility_id not in doctors_by_facility or not doctors_by_facility[facility_id]:
            facility_id = staffed_facilities[i % len(staffed_facilities)]
        nat_hmac = ma_bam_ma_benh_nhan(pat["national_id"], ma_co_so=facility_id)

        if not dry_run:
            cur.execute(
                """
                INSERT INTO benh_nhan (
                    benh_nhan_id, co_so_y_te_id, ma_benh_nhan, ten_hien_thi, ngay_sinh,
                    so_dien_thoai, gioi_tinh, ma_bam_cccd_hmac, phien_ban, kich_hoat, tao_luc, cap_nhat_luc
                )
                VALUES (?, ?, ?, ?, ?, ?, 'female', ?, 1, 1, ?, ?)
                ON CONFLICT(benh_nhan_id) DO UPDATE SET ten_hien_thi = excluded.ten_hien_thi
                """,
                (
                    p_dir_id,
                    facility_id,
                    p_code,
                    pat["name"],
                    pat["birth_date"],
                    pat["phone"],
                    nat_hmac,
                    now_utc - timedelta(days=65),
                    now_utc,
                ),
            )

        patient_records.append(
            {
                "patient_id": p_dir_id,
                "name": pat["name"],
                "age": pat["age"],
                "facility_id": facility_id,
                "code": p_code,
                "meno": pat["meno"],
            }
        )

    if not dry_run:
        con.commit()

    # Step 7: Build Longitudinal Case Schedule (500 cases across 300 patients)
    # 80 patients with 3 visits (240 cases)
    # 40 patients with 2 visits (80 cases)
    # 180 patients with 1 visit (180 cases)
    # Total = 500 cases!
    case_specs: list[dict[str, Any]] = []
    rng = random.Random(seed)

    # 1. 80 patients with 3 visits (Longitudinal follow-up over 60 days)
    for p_idx in range(min(80, len(patient_records))):
        pat = patient_records[p_idx]
        base_pathology_idx = (p_idx * 3) % len(PATHOLOGY_PROFILES)
        local_doctors = doctors_by_facility[pat["facility_id"]]
        doc = local_doctors[p_idx % len(local_doctors)]

        # Visit 1: 50-65 days ago
        v1_days = rng.randint(50, 65)
        case_specs.append(
            {
                "pat": pat,
                "days_ago": v1_days,
                "hour": rng.randint(8, 16),
                "status": "APPROVED",
                "doctor": doc,
                "prof_idx": base_pathology_idx,
                "action": "ACCEPTED_RAW",
                "visit_label": "Khám ban đầu",
            }
        )

        # Visit 2: 25-40 days ago
        v2_days = v1_days - rng.randint(20, 25)
        case_specs.append(
            {
                "pat": pat,
                "days_ago": v2_days,
                "hour": rng.randint(8, 16),
                "status": "APPROVED",
                "doctor": doc,
                "prof_idx": base_pathology_idx,
                "action": "MODIFIED" if p_idx % 4 == 0 else "ACCEPTED_RAW",
                "visit_label": "Tái khám lần 1",
            }
        )

        # Visit 3: 0-10 days ago (Recent)
        v3_days = rng.randint(0, 10)
        v3_status = "APPROVED" if v3_days >= 3 else ("REVIEWED" if v3_days >= 1 else "ANALYZED")
        case_specs.append(
            {
                "pat": pat,
                "days_ago": v3_days,
                "hour": rng.randint(8, 16),
                "status": v3_status,
                "doctor": doc,
                "prof_idx": base_pathology_idx,
                "action": "ACCEPTED_RAW",
                "visit_label": "Tái khám theo dõi tiến triển",
            }
        )

    # 2. 40 patients with 2 visits (80 cases)
    for p_idx in range(80, min(120, len(patient_records))):
        pat = patient_records[p_idx]
        base_pathology_idx = (p_idx * 5) % len(PATHOLOGY_PROFILES)
        local_doctors = doctors_by_facility[pat["facility_id"]]
        doc = local_doctors[p_idx % len(local_doctors)]

        # Visit 1: 30-45 days ago
        v1_days = rng.randint(30, 45)
        case_specs.append(
            {
                "pat": pat,
                "days_ago": v1_days,
                "hour": rng.randint(8, 16),
                "status": "APPROVED",
                "doctor": doc,
                "prof_idx": base_pathology_idx,
                "action": "ACCEPTED_RAW",
                "visit_label": "Khám lần đầu",
            }
        )

        # Visit 2: 1-15 days ago
        v2_days = rng.randint(1, 15)
        v2_status = "APPROVED" if v2_days >= 4 else "REVIEWED"
        case_specs.append(
            {
                "pat": pat,
                "days_ago": v2_days,
                "hour": rng.randint(8, 16),
                "status": v2_status,
                "doctor": doc,
                "prof_idx": base_pathology_idx,
                "action": "MODIFIED" if p_idx % 3 == 0 else "ACCEPTED_RAW",
                "visit_label": "Tái khám đánh giá kích thước",
            }
        )

    # 3. Remaining patients with 1 visit each to reach case_count
    curr_pat_idx = 120
    while len(case_specs) < case_count:
        pat = patient_records[curr_pat_idx % len(patient_records)]
        curr_pat_idx += 1
        days_ago = rng.randint(0, 45)
        prof_idx = (len(case_specs) * 7) % len(PATHOLOGY_PROFILES)
        local_doctors = doctors_by_facility[pat["facility_id"]]
        doc = local_doctors[len(case_specs) % len(local_doctors)]

        if days_ago == 0:
            status_choice = rng.choice(["WAITING", "ANALYZED", "REVIEWED", "APPROVED"])
            status = "PENDING" if status_choice == "WAITING" else status_choice
        elif days_ago <= 2:
            status = rng.choice(["ANALYZED", "REVIEWED", "APPROVED", "PARTIALLY_REVIEWED"])
        else:
            status = "APPROVED" if rng.random() < 0.75 else "REVIEWED"

        action = rng.choice(["ACCEPTED_RAW", "ACCEPTED_RAW", "ACCEPTED_RAW", "MODIFIED", "REJECTED_ALL"])
        case_specs.append(
            {
                "pat": pat,
                "days_ago": days_ago,
                "hour": rng.randint(8, 16),
                "status": status,
                "doctor": doc,
                "prof_idx": prof_idx,
                "action": action,
                "visit_label": "Khám phụ khoa tổng quát",
            }
        )

    # Sort cases chronologically
    case_specs.sort(key=lambda x: (x["days_ago"], -x["hour"]), reverse=True)

    cases_seeded = 0
    images_seeded = 0
    predictions_seeded = 0
    reviews_seeded = 0
    notifications_seeded = 0
    audit_logs_seeded = 0
    signoffs_seeded = 0

    base_visit_no = 1001

    # Step 8: Populate Studies, Images, Predictions, Reviews, Signoffs & Audit Logs
    for idx, spec in enumerate(case_specs[:case_count]):
        pat = spec["pat"]
        doc = spec["doctor"]
        doc_id = doc[0]
        doc_uname = doc[1]
        doc_name = doc[2]
        doc_title = doc[6]
        fac_id = pat["facility_id"]
        status = spec["status"]
        prof_idx = spec["prof_idx"]
        doctor_action = spec["action"]
        days_ago = spec["days_ago"]

        target_day = vn_today - timedelta(days=days_ago)
        study_date = target_day.isoformat()

        # Build realistic Vietnam timestamp during clinic hours (08:00 - 17:30)
        vn_case_time = datetime(
            target_day.year, target_day.month, target_day.day, spec["hour"], 15, tzinfo=REPORT_TIMEZONE
        ) + timedelta(minutes=(idx * 7) % 40)
        if vn_case_time > vn_now:
            vn_case_time = vn_now - timedelta(minutes=(idx % 30 + 5))

        case_created_at = vn_case_time.astimezone(UTC).replace(tzinfo=None)

        study_id = f"syn-study-{idx + 1:04d}"
        visit_no = f"{base_visit_no + idx:06d}"

        # 70% bilateral (BOTH), 30% unilateral (LEFT or RIGHT)
        # Business rule: Maximum TWO ultrasound images per examination case!
        if idx % 10 in (0, 1, 2, 4, 5, 7, 8):
            side_mode = "BOTH"
            contra_status = "SURGICALLY_ABSENT" if idx % 17 == 0 else "UNKNOWN"
        elif idx % 10 in (3, 6):
            side_mode = "LEFT"
            contra_status = "NORMAL"
        else:
            side_mode = "RIGHT"
            contra_status = "NORMAL"

        clinical_indication = (
            f"{spec['visit_label']}: {CLINICAL_INDICATIONS_TEMPLATES[idx % len(CLINICAL_INDICATIONS_TEMPLATES)]}"
        )

        exam_status = (
            "COMPLETED"
            if status in {"REVIEWED", "APPROVED", "LOCKED", "SIGNED_PRELIM"}
            else "IN_PROGRESS"
            if status in {"PARTIALLY_REVIEWED", "ANALYZED"}
            else "WAITING"
        )

        if not dry_run:
            cur.execute(
                """
                INSERT INTO ca_kham (
                    ca_kham_id, la_ca_demo, ma_ca_kham, benh_nhan_id, tuoi_benh_nhan,
                    tinh_trang_man_kinh, ngay_kham, trang_thai_kham, trang_thai_bao_cao, loai_dau_do,
                    ben_buong_trung, trang_thai_doi_ben, chi_dinh_lam_sang, phien_ban_danh_gia,
                    co_so_y_te_id, bac_si_phu_trach_id, tao_luc, cap_nhat_luc
                )
                VALUES (?, 1, ?, ?, ?, ?, ?, 'WAITING', 'PENDING', 'Transvaginal RIC5-9-D', ?, ?, ?, 0, ?, ?, ?, ?)
                ON CONFLICT(ca_kham_id) DO UPDATE SET trang_thai_bao_cao = excluded.trang_thai_bao_cao
                """,
                (
                    study_id,
                    visit_no,
                    pat["patient_id"],
                    pat["age"],
                    pat["meno"],
                    study_date,
                    side_mode,
                    contra_status,
                    clinical_indication,
                    fac_id,
                    doc_id,
                    case_created_at,
                    case_created_at + timedelta(minutes=25),
                ),
            )

            # Audit: Intake creation
            cur.execute(
                """
                INSERT INTO nhat_ky_kiem_toan (ten_thuc_the, thuc_the_id, loai_hanh_dong, nguoi_thao_tac_id, chi_tiet_json, tao_luc)
                VALUES ('study', ?, 'VISIT_CREATED', ?, ?, ?)
                """,
                (
                    study_id,
                    doc_uname,
                    json.dumps(
                        {
                            "visit_no": visit_no,
                            "patient_name": pat["name"],
                            "facility_id": fac_id,
                            "indication": clinical_indication,
                        },
                        ensure_ascii=False,
                    ),
                    case_created_at,
                ),
            )

            # Audit: Case assigned
            cur.execute(
                """
                INSERT INTO nhat_ky_kiem_toan (ten_thuc_the, thuc_the_id, loai_hanh_dong, nguoi_thao_tac_id, chi_tiet_json, tao_luc)
                VALUES ('study', ?, 'CASE_ASSIGNED', ?, ?, ?)
                """,
                (
                    study_id,
                    "clinical-admissions",
                    json.dumps({"assignee_id": doc_id, "assignee_name": doc_name}),
                    case_created_at + timedelta(minutes=1),
                ),
            )

        cases_seeded += 1
        audit_logs_seeded += 2

        # Handle Images (max 2 images: L and/or R)
        sides_to_create = ["L", "R"] if side_mode == "BOTH" else [side_mode[0]]
        signed_image_measurements: list[dict[str, Any]] = []

        for s_idx, side in enumerate(sides_to_create):
            # Ensure two images in the same study use distinct source images (distinct SHA-256)
            img_pool_idx = (idx * 2 + s_idx) % len(prepared_images)
            dest_path, sha, w, h = prepared_images[img_pool_idx]
            image_id = f"syn-img-{idx + 1:04d}-{side}"

            if not dry_run:
                cur.execute(
                    """
                    INSERT INTO hinh_anh (
                        hinh_anh_id, ca_kham_id, ten_tep, ben_ton_thuong, duong_dan_goc,
                        ma_bam_noi_dung_sha256, trang_thai_chat_luong, chieu_rong, chieu_cao,
                        khoang_cach_pixel_mm, nguon_hieu_chuan, tao_luc
                    )
                    VALUES (?, ?, ?, ?, ?, ?, 'ACCEPTED', ?, ?, 0.142, 'DICOM', ?)
                    ON CONFLICT(hinh_anh_id) DO UPDATE SET duong_dan_goc = excluded.duong_dan_goc
                    """,
                    (
                        image_id,
                        study_id,
                        dest_path.name,
                        side,
                        str(dest_path),
                        sha,
                        w,
                        h,
                        case_created_at + timedelta(minutes=2),
                    ),
                )
            images_seeded += 1

            if status in ("ANALYZED", "REVIEWED", "APPROVED", "LOCKED", "SIGNED_PRELIM", "PARTIALLY_REVIEWED"):
                pred_id = f"syn-pred-{idx + 1:04d}-{side}"

                # IQA Score tiering: ~66% Xuất sắc (>=0.80), ~26% Đạt chuẩn (0.50-0.79), ~8% Cần chú ý (<0.50)
                iqa_seed_val = (idx * 13 + s_idx * 19) % 100
                if iqa_seed_val < 66:
                    iqa = round(0.82 + (iqa_seed_val % 14) * 0.01, 2)
                elif iqa_seed_val < 92:
                    iqa = round(0.55 + (iqa_seed_val % 22) * 0.01, 2)
                else:
                    iqa = round(0.38 + (iqa_seed_val % 10) * 0.01, 2)

                confidence = round(0.85 + (idx % 14) * 0.01, 2)
                inference_ms = 360 + (idx % 18) * 10

                pathology = PATHOLOGY_PROFILES[(prof_idx + s_idx) % len(PATHOLOGY_PROFILES)]
                max_d = pathology["max_d"]
                ortho_d = pathology["ortho_d"]
                area_cm2 = round((math.pi * (max_d / 20.0) * (ortho_d / 20.0)), 2)

                measurements = {
                    "max_diameter_mm": max_d,
                    "ortho_diameter_mm": ortho_d,
                    "area_cm2": area_cm2,
                    "unit": "mm",
                }

                center_x = 240 + (idx % 7) * 8
                center_y = 230 + (idx % 5) * 10
                rle_mask = _tao_mat_na_rle_ellipse(
                    chieu_rong=512,
                    chieu_cao=512,
                    tam_x=center_x,
                    tam_y=center_y,
                    ban_kinh_x=int(max_d * 1.4),
                    ban_kinh_y=int(ortho_d * 1.4),
                )

                provenance = {
                    "model": "U-Net++ ResNet34 scSE",
                    "checkpoint_sha256": "ce7580329fd8cab47cf7418e5a5ebd212bf70847983c57f352dc77a98e591e76",
                    "loss": "Combo (Dice+BCE)",
                    "weights_origin": "Vinmec Clinical Train Cohort",
                    "notice": "KẾT QUẢ AI HỖ TRỢ CHẨN ĐOÁN (RUO - Research Use Only)",
                }

                pred_time = case_created_at + timedelta(minutes=4)

                if not dry_run:
                    cur.execute(
                        """
                        INSERT INTO ket_qua_ai (
                            ket_qua_ai_id, hinh_anh_id, phien_ban_mo_hinh, thoi_gian_suy_luan_ms, diem_tin_cay,
                            diem_chat_luong_iqa, mat_na_rle_goc, thong_so_do_dac_json, nguon_goc_json, tao_luc
                        )
                        VALUES (?, ?, 'U-Net++ ResNet34 scSE (Vinmec Clinical Weights RUO)', ?, ?, ?, ?, ?, ?, ?)
                        ON CONFLICT(ket_qua_ai_id) DO UPDATE SET diem_tin_cay = excluded.diem_tin_cay
                        """,
                        (
                            pred_id,
                            image_id,
                            inference_ms,
                            confidence,
                            iqa,
                            json.dumps(rle_mask),
                            json.dumps(measurements),
                            json.dumps(provenance),
                            pred_time,
                        ),
                    )

                    # Audit: AI Inference completed
                    cur.execute(
                        """
                        INSERT INTO nhat_ky_kiem_toan (ten_thuc_the, thuc_the_id, loai_hanh_dong, nguoi_thao_tac_id, chi_tiet_json, tao_luc)
                        VALUES ('study', ?, 'AI_INFERENCE_COMPLETED', 'ai-inference-engine', ?, ?)
                        """,
                        (
                            study_id,
                            json.dumps(
                                {
                                    "image_id": image_id,
                                    "prediction_id": pred_id,
                                    "confidence": confidence,
                                    "iqa_score": iqa,
                                }
                            ),
                            pred_time,
                        ),
                    )

                predictions_seeded += 1
                audit_logs_seeded += 1

                # If reviewed or approved
                if status in ("REVIEWED", "APPROVED", "LOCKED", "SIGNED_PRELIM") or (
                    status == "PARTIALLY_REVIEWED" and side == "L"
                ):
                    review_id = f"syn-rev-{idx + 1:04d}-{side}"
                    action = doctor_action
                    time_spent = 80 + ((idx * 17 + s_idx * 11) % 120)
                    review_time = case_created_at + timedelta(minutes=16 + (idx % 12))

                    hitl_feedback = {
                        "orads": pathology["orads"],
                        "orads_score": pathology["orads"],
                        "lesion_type": pathology["lesion_type"],
                        "morphology_description": pathology["morphology"],
                        "doctor_action": action,
                        "data_origin": "synthetic_fixture",
                        "clinical_notes": pathology["notes"],
                        "review_status": "COMPLETED",
                        "manual_calipers": [
                            {
                                "p1": [center_x - 35, center_y],
                                "p2": [center_x + 35, center_y],
                                "length_mm": max_d,
                                "label": "D1",
                            },
                            {
                                "p1": [center_x, center_y - 20],
                                "p2": [center_x, center_y + 20],
                                "length_mm": ortho_d,
                                "label": "D2",
                            },
                        ],
                    }

                    mask_bytes = InferenceEngine.rle_to_mask(rle_mask).astype(np.uint8).tobytes()
                    gt_mask_sha256 = (
                        hashlib.sha256(mask_bytes).hexdigest() if status in ("APPROVED", "LOCKED") else None
                    )

                    if not dry_run:
                        cur.execute(
                            """
                            INSERT INTO danh_gia (
                                danh_gia_id, hinh_anh_id, ket_qua_ai_id, bac_si_id, hanh_dong_bac_si,
                                mat_na_rle_xac_nhan, duong_kinh_lon_nhat_mm, duong_kinh_truc_giao_mm,
                                tong_dien_tich_cm2, loai_ton_thuong, ghi_chu_lam_sang, thoi_gian_danh_gia_giay,
                                phan_hoi_hitl_json,
                                nguoi_xac_nhan_ground_truth_id, xac_nhan_ground_truth_luc, ma_bam_mat_na_ground_truth,
                                tao_luc
                            )
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                            ON CONFLICT(danh_gia_id) DO UPDATE SET hanh_dong_bac_si = excluded.hanh_dong_bac_si
                            """,
                            (
                                review_id,
                                image_id,
                                pred_id,
                                doc_id,
                                action,
                                json.dumps(rle_mask),
                                max_d,
                                ortho_d,
                                area_cm2,
                                pathology["lesion_type"],
                                pathology["notes"],
                                time_spent,
                                json.dumps(hitl_feedback),
                                doc_id if status in ("APPROVED", "LOCKED") else None,
                                review_time if status in ("APPROVED", "LOCKED") else None,
                                gt_mask_sha256,
                                review_time,
                            ),
                        )

                        # Audit: Doctor Review submitted
                        cur.execute(
                            """
                            INSERT INTO nhat_ky_kiem_toan (ten_thuc_the, thuc_the_id, loai_hanh_dong, nguoi_thao_tac_id, chi_tiet_json, tao_luc)
                            VALUES ('doctor_reviews', ?, 'DEMO_CLINICAL_REVIEW', ?, ?, ?)
                            """,
                            (
                                review_id,
                                doc_id,
                                json.dumps(
                                    {
                                        "visit_no": visit_no,
                                        "action": action,
                                        "orads": pathology["orads"],
                                        "lesion_type": pathology["lesion_type"],
                                    },
                                    ensure_ascii=False,
                                ),
                                review_time,
                            ),
                        )

                    reviews_seeded += 1
                    audit_logs_seeded += 1

                    signed_image_measurements.append(
                        {
                            "image_id": image_id,
                            "review_id": review_id,
                            "laterality": side,
                            "d1_mm": max_d,
                            "d2_mm": ortho_d,
                            "area_cm2": area_cm2,
                            "calibrated": True,
                            "calibration_source": "DICOM",
                        }
                    )

        # Generate canonical CLINICAL_CASE_SIGNOFF for signed/approved cases
        if status in ("SIGNED_PRELIM", "APPROVED", "LOCKED"):
            pathology = PATHOLOGY_PROFILES[prof_idx % len(PATHOLOGY_PROFILES)]
            signoff_time = case_created_at + timedelta(minutes=22)
            signoff_time_utc = signoff_time.replace(tzinfo=UTC)
            now_formatted = signoff_time_utc.strftime("%d/%m/%Y %H:%M")

            signoff_details = {
                "doctor_id": doc_id,
                "doctor_name": doc_name,
                "doctor_title": doc_title,
                "status": "APPROVED" if status == "LOCKED" else status,
                "facility_id": fac_id,
                "patient_id": pat["patient_id"],
                "signed_at": now_formatted,
                "conclusion": pathology["notes"],
                "recommendations": pathology["recommendation"],
                "orads_category": pathology["orads"],
                "digest_version": 2,
                "image_measurements": signed_image_measurements,
                "review_revision": 1,
            }
            digest = _signoff_digest(study_id, signoff_time_utc, signoff_details)

            if not dry_run:
                cur.execute(
                    """
                    INSERT INTO nhat_ky_kiem_toan (ten_thuc_the, thuc_the_id, loai_hanh_dong, nguoi_thao_tac_id, chi_tiet_json, tao_luc)
                    VALUES ('study', ?, 'CLINICAL_CASE_SIGNOFF', ?, ?, ?)
                    """,
                    (
                        study_id,
                        doc_id,
                        json.dumps({**signoff_details, "signoff_digest": digest}, ensure_ascii=False),
                        signoff_time,
                    ),
                )

                # Report export audit log for ~40% of approved cases
                if idx % 5 in (0, 2):
                    cur.execute(
                        """
                        INSERT INTO nhat_ky_kiem_toan (ten_thuc_the, thuc_the_id, loai_hanh_dong, nguoi_thao_tac_id, chi_tiet_json, tao_luc)
                        VALUES ('study', ?, 'CLINICAL_REPORT_EXPORT', ?, ?, ?)
                        """,
                        (
                            study_id,
                            doc_id,
                            json.dumps({"format": "PDF", "status": status, "visit_no": visit_no}),
                            signoff_time + timedelta(minutes=2),
                        ),
                    )
                    audit_logs_seeded += 1

            audit_logs_seeded += 1
            signoffs_seeded += 1

        if not dry_run:
            if status == "LOCKED":
                cur.execute(
                    "UPDATE ca_kham SET trang_thai_bao_cao='APPROVED', trang_thai_kham='COMPLETED', phien_ban_danh_gia=1 WHERE ca_kham_id=?",
                    (study_id,),
                )
            cur.execute(
                "UPDATE ca_kham SET trang_thai_kham=?, trang_thai_bao_cao=?, phien_ban_danh_gia=1 WHERE ca_kham_id=?",
                (exam_status, status, study_id),
            )

        # Doctor Notifications
        is_read = status in ("REVIEWED", "APPROVED", "LOCKED") or days_ago > 1
        notif_id = f"syn-notif-{idx + 1:04d}"
        if not dry_run:
            cur.execute(
                """
                INSERT INTO thong_bao (
                    thong_bao_id, nguoi_nhan_id, ca_kham_id, loai_su_kien,
                    tieu_de, noi_dung, doc_luc, tao_luc
                )
                VALUES (?, ?, ?, 'CASE_ASSIGNED', ?, ?, ?, ?)
                ON CONFLICT(thong_bao_id) DO UPDATE SET doc_luc = excluded.doc_luc
                """,
                (
                    notif_id,
                    doc_id,
                    study_id,
                    f"Phân công ca siêu âm: Visit {visit_no}",
                    f"Bác sĩ được giao ca Visit {visit_no} của bệnh nhân {pat['name']} ({pat['age']} tuổi).",
                    case_created_at + timedelta(minutes=25) if is_read else None,
                    case_created_at,
                ),
            )
        notifications_seeded += 1

    if not dry_run:
        cur.execute(
            "UPDATE bo_dem_ca_kham SET gia_tri_tiep_theo = ? WHERE bo_dem_ca_kham_id = 1",
            (base_visit_no + case_count + 10,),
        )
        con.commit()
        con.close()

    return {
        "status": "SUCCESS",
        "database": str(db_path),
        "dry_run": dry_run,
        "cases_seeded": cases_seeded,
        "images_seeded": images_seeded,
        "predictions_seeded": predictions_seeded,
        "reviews_seeded": reviews_seeded,
        "patients_seeded": len(patient_records),
        "notifications_seeded": notifications_seeded,
        "audit_logs_seeded": audit_logs_seeded,
        "signoffs_seeded": signoffs_seeded,
        "longitudinal_patients_count": 120,
    }


def verify_database_integrity(db_path: Path) -> dict[str, Any]:
    """Runs automated integrity checks against the seeded database."""
    con = sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    cur = con.cursor()
    cur.execute("PRAGMA query_only = ON;")

    # 1. Foreign Key Integrity Check
    fk_errors = cur.execute("PRAGMA foreign_key_check;").fetchall()
    fk_ok = len(fk_errors) == 0

    # 2. Maximum TWO images per case check
    max_images_per_study = cur.execute(
        "SELECT MAX(cnt) FROM (SELECT ca_kham_id, COUNT(*) as cnt FROM hinh_anh GROUP BY ca_kham_id)"
    ).fetchone()[0]

    # 3. Required Fields Completeness Check
    null_studies = cur.execute(
        """
        SELECT count(*) FROM ca_kham
        WHERE ca_kham_id IS NULL OR ma_ca_kham IS NULL OR benh_nhan_id IS NULL
           OR ngay_kham IS NULL OR trang_thai_kham IS NULL OR trang_thai_bao_cao IS NULL
           OR ben_buong_trung IS NULL OR co_so_y_te_id IS NULL OR bac_si_phu_trach_id IS NULL
        """
    ).fetchone()[0]

    # 4. Total counts
    study_count = cur.execute("SELECT count(*) FROM ca_kham").fetchone()[0]
    patient_count = cur.execute("SELECT count(*) FROM benh_nhan").fetchone()[0]
    image_count = cur.execute("SELECT count(*) FROM hinh_anh").fetchone()[0]
    prediction_count = cur.execute("SELECT count(*) FROM ket_qua_ai").fetchone()[0]
    review_count = cur.execute("SELECT count(*) FROM danh_gia").fetchone()[0]
    audit_count = cur.execute("SELECT count(*) FROM nhat_ky_kiem_toan").fetchone()[0]
    user_count = cur.execute("SELECT count(*) FROM nguoi_dung").fetchone()[0]

    # 5. Longitudinal history check (patients with >= 2 visits)
    longitudinal_patients = cur.execute(
        """
        SELECT count(*) FROM (
            SELECT benh_nhan_id, count(*) as c
            FROM ca_kham
            WHERE benh_nhan_id IS NOT NULL
            GROUP BY benh_nhan_id
            HAVING c >= 2
        )
        """
    ).fetchone()[0]

    # 6. O-RADS score distribution
    orads_distribution = dict(
        cur.execute(
            """
            SELECT json_extract(phan_hoi_hitl_json, '$.orads') as orads, count(*)
            FROM danh_gia
            WHERE phan_hoi_hitl_json IS NOT NULL
            GROUP BY orads
            """
        ).fetchall()
    )

    con.close()

    return {
        "foreign_key_integrity": "PASS" if fk_ok else f"FAIL ({len(fk_errors)} errors)",
        "max_images_per_case_observed": max_images_per_study,
        "max_two_images_rule_satisfied": max_images_per_study <= 2,
        "null_required_study_fields": null_studies,
        "study_count": study_count,
        "patient_count": patient_count,
        "image_count": image_count,
        "prediction_count": prediction_count,
        "review_count": review_count,
        "audit_count": audit_count,
        "user_count": user_count,
        "longitudinal_patients_count": longitudinal_patients,
        "orads_distribution": orads_distribution,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--target-db",
        type=Path,
        default=ROOT / "data" / "demo_workspace" / "ovarian_ai.db",
        help="Path to SQLite database",
    )
    parser.add_argument(
        "--upload-dir",
        type=Path,
        default=ROOT / "data" / "demo_workspace" / "uploads",
        help="Path to uploads directory",
    )
    parser.add_argument(
        "--case-count",
        type=int,
        default=500,
        help="Number of clinical cases to generate (default: 500)",
    )
    parser.add_argument(
        "--patient-count",
        type=int,
        default=300,
        help="Number of patient profiles to generate (default: 300)",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=42,
        help="Deterministic random seed (default: 42)",
    )
    parser.add_argument(
        "--clean-synthetic",
        action="store_true",
        default=True,
        help="Clean existing synthetic/demo records before seeding",
    )
    parser.add_argument(
        "--clean-all",
        action="store_true",
        default=False,
        help="Clean all cases and patients before seeding (dev/test DB only)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        default=False,
        help="Validate parameters and schema without writing to database",
    )
    parser.add_argument(
        "--verify-only",
        action="store_true",
        default=False,
        help="Run integrity validation against existing target database without seeding",
    )
    args = parser.parse_args()

    if args.verify_only:
        print(f"[Verification] Running integrity checks on: {args.target_db}")
        results = verify_database_integrity(args.target_db)
        print(json.dumps(results, indent=2, ensure_ascii=False))
        return

    print(
        f"[Seeder] Seeding database: {args.target_db} "
        f"(cases={args.case_count}, patients={args.patient_count}, seed={args.seed}, dry_run={args.dry_run}) ..."
    )

    seed_result = seed_simulation_cohort(
        db_path=args.target_db,
        upload_dir=args.upload_dir,
        case_count=args.case_count,
        patient_count=args.patient_count,
        clean_synthetic=args.clean_synthetic,
        clean_all=args.clean_all,
        dry_run=args.dry_run,
        seed=args.seed,
    )
    print(json.dumps(seed_result, indent=2, ensure_ascii=False))

    if not args.dry_run:
        print("[Verification] Running post-seed database integrity checks ...")
        integrity_result = verify_database_integrity(args.target_db)
        print(json.dumps(integrity_result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
