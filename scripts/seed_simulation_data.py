"""
Comprehensive Clinical Simulation Data Seeder for Ovarian Ultrasound AI Workstation.
Populates rich, natural, clinically accurate data across all screens:
- Admin Dashboard & Doctor Dashboard
- Worklist (Cases list with pagination, search, status & date filters)
- Case Detail & Timeline
- Workstation Viewer (dual-sided images, simulated U-Net++ masks, calipers, notes)
- Admin Reports (6 BI KPI charts: O-RADS, Lesions, Trend, HITL actions, IQA, Demographics)
- Notifications & WORM Audit Trail

Strict Compliance:
- 2 Actors Model: DOCTOR and ADMIN only (no technician).
- Patient Identity: HMAC-SHA256 hashed National IDs (APP_PATIENT_PID_HMAC_SECRET).
- Model: U-Net++ ResNet34 scSE Letterbox Resize 512x512.
- Local SQLite WAL Database.
- RUO (Research Use Only) compliance notices.

Author: Nguyen Huu Dung (MIS 65A - NEU)
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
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

# --- REALISTIC VIETNAMESE PERSONAS (65 Authentic Female Patients) ---
PATIENT_PERSONAS: list[tuple[str, int, str, str]] = [
    ("Nguyễn Thu Hương", 1975, "0912345678", "POST"),
    ("Trần Mai Phương", 1988, "0987654321", "PRE"),
    ("Lê Thanh Thảo", 1993, "0903456789", "PRE"),
    ("Phạm Quỳnh Chi", 1982, "0978901234", "PRE"),
    ("Vũ Mỹ Linh", 1998, "0934567890", "PRE"),
    ("Hoàng Kim Ngân", 1972, "0965432109", "POST"),
    ("Đỗ Hải Yến", 1969, "0918765432", "POST"),
    ("Bùi Minh Châu", 1991, "0909876543", "PRE"),
    ("Dương Diệu Linh", 1985, "0982345678", "PRE"),
    ("Ngô Bích Ngọc", 1978, "0971234567", "PRE"),
    ("Đặng Thùy Dương", 1965, "0938765432", "POST"),
    ("Trịnh Thảo My", 2001, "0967890123", "PRE"),
    ("Lý Kim Oanh", 1974, "0915678901", "POST"),
    ("Chu Ngọc Hà", 1987, "0904567890", "PRE"),
    ("Mai Thu Trang", 1995, "0984567890", "PRE"),
    ("Đinh Thúy Hằng", 1980, "0976543210", "PRE"),
    ("Phan Thanh Mai", 1968, "0936789012", "POST"),
    ("Võ Cẩm Ly", 1990, "0962345678", "PRE"),
    ("Hồ Bích Trâm", 1976, "0919876543", "POST"),
    ("Tô Quỳnh Anh", 1997, "0908765432", "PRE"),
    ("Lương Thùy Tiên", 1999, "0981234567", "PRE"),
    ("Đoàn Mỹ Duyên", 1984, "0973456789", "PRE"),
    ("Cao Bích Hạnh", 1971, "0932345678", "POST"),
    ("Lâm Mỹ Uyên", 1989, "0964567890", "PRE"),
    ("Tạ Lan Anh", 1963, "0916789012", "POST"),
    ("Nghiêm Phương Thảo", 1986, "0906789012", "PRE"),
    ("Trương Thu Trang", 1979, "0985678901", "PRE"),
    ("Bạch Diệu Hương", 1994, "0974567890", "PRE"),
    ("Quách Bảo Ngọc", 1973, "0937890123", "POST"),
    ("Vương Thục Quyên", 1992, "0968901234", "PRE"),
    ("Tăng Tuyết Mai", 1967, "0917890123", "POST"),
    ("Lưu Bích Hợp", 1983, "0905678901", "PRE"),
    ("Hà Minh Trang", 2000, "0986789012", "PRE"),
    ("Khổng Thúy Vi", 1977, "0975678901", "POST"),
    ("Diệp Trúc Quỳnh", 1981, "0935678901", "PRE"),
    ("Văn Mai Phương", 1996, "0963456789", "PRE"),
    ("Cù Thị Ánh Tuyết", 1970, "0913456789", "POST"),
    ("Ôn Hải Vân", 1989, "0907890123", "PRE"),
    ("Mạc Thùy Dung", 1993, "0983456789", "PRE"),
    ("Giáp Thị Như Quỳnh", 1966, "0972345678", "POST"),
    ("Thái Hà My", 1996, "0933456789", "PRE"),
    ("Uông Mỹ Hạnh", 1973, "0966789012", "POST"),
    ("Liễu Thanh Trúc", 1988, "0914567890", "PRE"),
    ("Ân Thúy Hằng", 1981, "0902345678", "PRE"),
    ("Phí Thục Đoan", 1997, "0989012345", "PRE"),
    ("Nguyễn Thị Mai Chi", 1990, "0915123456", "PRE"),
    ("Vũ Hoàng Oanh", 1984, "0978234567", "PRE"),
    ("Trần Ngọc Lan", 1974, "0934345678", "POST"),
    ("Phạm Mỹ Hạnh", 1992, "0989456789", "PRE"),
    ("Lê Kim Ngân", 1968, "0905567890", "POST"),
    ("Đặng Thu Trang", 1987, "0966678901", "PRE"),
    ("Đỗ Minh Tâm", 1981, "0917789012", "PRE"),
    ("Bùi Hải Yến", 1995, "0988890123", "PRE"),
    ("Hoàng Bích Thủy", 1971, "0939901234", "POST"),
    ("Ngô Phương Nga", 1986, "0901012345", "PRE"),
    ("Phan Thùy Trang", 1999, "0972123456", "PRE"),
    ("Võ Thị Hồng Nhung", 1978, "0933234567", "PRE"),
    ("Dương Thảo Vy", 2002, "0984345678", "PRE"),
    ("Trịnh Thị Cẩm Vân", 1964, "0915456789", "POST"),
    ("Cao Thị Thu Hiền", 1983, "0906567890", "PRE"),
    ("Đinh Mai Anh", 1997, "0977678901", "PRE"),
    ("Lương Thị Bích Phượng", 1976, "0938789012", "POST"),
    ("Mai Hoàng Kim", 1991, "0989890123", "PRE"),
    ("Tạ Mỹ Duyên", 1989, "0911901234", "PRE"),
    ("Chu Thanh Huyền", 1994, "0902012345", "PRE"),
]

# --- 25 AUTHENTIC VIETNAMESE CLINICAL INDICATIONS ---
CLINICAL_INDICATIONS: list[str] = [
    "Đau tức hạ vị âm ỉ kéo dài 3 tuần lệch trái, tiểu buốt nhẹ, siêu âm phát hiện nang buồng trứng trái phản âm hỗn hợp.",
    "Kiểm tra sức khỏe phụ khoa định kỳ, ghi nhận khối dạng nang buồng trứng phải kích thước ~42x35mm.",
    "Đau bụng cấp vùng hố chậu phải kèm buồn nôn sau chạy bộ, siêu âm cấp cứu theo dõi xoắn cuống u buồng trứng.",
    "Tầm soát ung thư phụ khoa định kỳ; mẹ có tiền sử K buồng trứng; xét nghiệm CA-125 = 48.5 U/mL, HE4 = 62.1 pmol/L.",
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

# --- 12 CANONICAL CLINICAL PATHOLOGY PROFILES ---
PATHOLOGY_PROFILES: list[dict[str, Any]] = [
    {
        "lesion_type": "U quái (Dermoid cyst)",
        "orads": "O-RADS 2",
        "morphology": "Khối u bì có nốt Rokitansky, phản âm dày dạng bóng cản, vách mỏng nhẵn, không tăng sinh mạch.",
        "notes": "Điển hình u bì buồng trứng lành tính (Dermoid cyst). Khuyến nghị theo dõi định kỳ hoặc bóc u nội soi bảo tồn mô buồng trứng lành.",
        "max_d": 46.5,
        "ortho_d": 35.2,
    },
    {
        "lesion_type": "Nang lạc nội mạc tử cung (Chocolate cyst)",
        "orads": "O-RADS 3",
        "morphology": "Nang phản âm kém dạng kính mờ đồng nhất, không có chồi hay thành phần đặc, viền tăng âm nhẹ.",
        "notes": "Nang lạc nội mạc tử cung (Endometrioma), kích thước trung bình. Khuyến nghị kiểm tra định kỳ 3 tháng hoặc điều trị nội khoa.",
        "max_d": 52.8,
        "ortho_d": 41.0,
    },
    {
        "lesion_type": "U nang tuyến thanh dịch",
        "orads": "O-RADS 3",
        "morphology": "Nang đơn thùy, dịch trong đồng nhất, thành mỏng nhẵn <3mm, không có nụ sùi nội nang.",
        "notes": "U nang tuyến thanh dịch lành tính, bờ đều rõ nét. Bác sĩ hiệu chỉnh thước đo D1/D2 theo lát cắt chuẩn. Theo dõi sau 3 tháng.",
        "max_d": 38.4,
        "ortho_d": 30.1,
    },
    {
        "lesion_type": "Nang đơn giản",
        "orads": "O-RADS 2",
        "morphology": "Nang trống âm hoàn toàn, thành mỏng trơn láng, tăng âm thành sau, không vách, không chồi.",
        "notes": "Nang đơn giản lành tính, hình thái nang cơ năng buồng trứng. Hẹn tái khám sau sạch kinh 1 chu kỳ để đánh giá thoái lui.",
        "max_d": 29.5,
        "ortho_d": 24.2,
    },
    {
        "lesion_type": "U nang tuyến nhầy",
        "orads": "O-RADS 4",
        "morphology": "Khối u đa thùy kích thước lớn, dịch phản âm lợn cợn nhẹ, có nhiều vách mỏng ngăn cách rõ, Doppler điểm 2.",
        "notes": "U nang tuyến nhầy buồng trứng, kích thước >50mm, O-RADS 4 nguy cơ ác tính trung bình. Đề nghị hội chẩn chuyên khoa Phụ sản Vinmec.",
        "max_d": 68.2,
        "ortho_d": 54.6,
    },
    {
        "lesion_type": "Ung thư buồng trứng ác tính (Carcinoma)",
        "orads": "O-RADS 5",
        "morphology": "Khối u đặc không đều, tăng sinh mạch mạnh Doppler điểm 4, có nhiều chồi sùi bờ nham nhở và ít dịch túi cùng Douglas.",
        "notes": "CẢNH BÁO: Khối u buồng trứng nghi ngờ ác tính cao (O-RADS 5). Đề nghị chụp MRI tiểu khung và xét nghiệm bộ dấu ấn HE4 + CA-125 (ROMA) khẩn.",
        "max_d": 74.0,
        "ortho_d": 58.5,
    },
    {
        "lesion_type": "Buồng trứng bình thường",
        "orads": "O-RADS 1",
        "morphology": "Nhu mô buồng trứng kích thước bình thường, có vài nang noãn kích thước nhỏ <10mm rải rác ở ngoại vi, không khối khu trú.",
        "notes": "Hình thái buồng trứng bình thường phù hợp lứa tuổi và giai đoạn chu kỳ kinh nguyệt. Kết luận O-RADS 1 sinh lý.",
        "max_d": 18.5,
        "ortho_d": 14.0,
    },
    {
        "lesion_type": "U tế bào vỏ (Thecoma)",
        "orads": "O-RADS 3",
        "morphology": "Khối u đặc phản âm kém đồng nhất, bóng cản âm thành sau rõ, bờ u rõ ràng, không xâm lấn xung quanh.",
        "notes": "Khối u đặc buồng trứng lành tính (nghi Thecoma). Cần theo dõi sát triệu chứng nội tiết tố nữ và hội chẩn chuyên khoa.",
        "max_d": 41.2,
        "ortho_d": 33.7,
    },
    {
        "lesion_type": "Nang buồng trứng chưa phân loại (O-RADS 0)",
        "orads": "O-RADS 0",
        "morphology": "Hình ảnh siêu âm bị hạn chế do nhiều hơi đại tràng che khuất, chưa khám trọn vẹn buồng trứng phải.",
        "notes": "Đánh giá chưa hoàn tất (O-RADS 0) do hạn chế kỹ thuật. Đề nghị siêu âm lại sau chuẩn bị ruột hoặc chỉ định chụp MRI tiểu khung.",
        "max_d": 22.0,
        "ortho_d": 18.0,
    },
    {
        "lesion_type": "U quái (Dermoid cyst)",
        "orads": "O-RADS 2",
        "morphology": "U bì buồng trứng kích thước trung bình, phản âm hỗn hợp tăng âm dạng nốt Rokitansky, vách mỏng nhẵn.",
        "notes": "U bì buồng trứng lành tính điển hình (O-RADS 2). Theo dõi định kỳ hoặc tư vấn phẫu thuật bảo tồn.",
        "max_d": 44.0,
        "ortho_d": 32.5,
    },
    {
        "lesion_type": "U nang tuyến nhầy",
        "orads": "O-RADS 4",
        "morphology": "U nang tuyến nhầy kích thước 62mm, cấu trúc nhiều vách mỏng, dịch phản âm lợn cợn nhẹ, không chồi sùi.",
        "notes": "U nang tuyến nhầy buồng trứng O-RADS 4. Khuyến nghị hội chẩn chuyên khoa Sản Phụ khoa Vinmec để lên kế hoạch can thiệp.",
        "max_d": 62.0,
        "ortho_d": 48.0,
    },
    {
        "lesion_type": "Nang lạc nội mạc tử cung (Chocolate cyst)",
        "orads": "O-RADS 3",
        "morphology": "Nang buồng trứng echo kém đồng nhất dạng kính mờ, bờ đều rõ, kích thước 45mm, phù hợp lạc nội mạc tử cung.",
        "notes": "Nang lạc nội mạc tử cung (Chocolate cyst) O-RADS 3. Đề nghị kiểm tra sau 3 tháng hoặc điều trị nội khoa.",
        "max_d": 45.0,
        "ortho_d": 36.0,
    },
]


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(65536):
            h.update(chunk)
    return h.hexdigest()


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


def seed_simulation_cohort(
    db_path: Path,
    upload_dir: Path,
    case_count: int = 75,
    clean_all: bool = True,
) -> dict[str, Any]:
    """
    Main seeding routine: idempotently populates rich simulation data into the target SQLite database.
    """
    db_path = db_path.resolve()
    upload_dir = upload_dir.resolve()
    upload_dir.mkdir(parents=True, exist_ok=True)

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
        "facilities",
        "users",
        "user_role_grants",
        "patient_directory",
        "patients",
        "studies",
        "images",
        "predictions",
        "reviews",
        "notifications",
        "audit_logs",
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
    pid_key_id = ma_khoa_pid_benh_nhan(bi_mat_pid_benh_nhan())

    # Step 2: Ensure Facilities exist
    facility_specs = [
        ("fac-vinmec-times-city", "FAC-VINMEC-TC", "Bệnh viện ĐKQT Vinmec Times City"),
        ("fac-vinmec-central-park", "FAC-VINMEC-CP", "Bệnh viện ĐKQT Vinmec Central Park"),
        ("fac-vinmec-da-nang", "FAC-VINMEC-DN", "Bệnh viện ĐKQT Vinmec Đà Nẵng"),
        ("fac-vinmec-smart-city", "FAC-VINMEC-SC", "Phòng khám ĐKQT Vinmec Smart City"),
    ]
    for fac_id, fac_code, fac_name in facility_specs:
        cur.execute(
            """
            INSERT INTO facilities (id, facility_code, name, is_active, config, created_at)
            VALUES (?, ?, ?, 1, ?, ?)
            ON CONFLICT(id) DO UPDATE SET name = excluded.name, is_active = 1
            """,
            (
                fac_id,
                fac_code,
                fac_name,
                json.dumps({"data_origin": "simulation_demo", "clinical_use": False}),
                now_utc,
            ),
        )

    # Step 3: Ensure Standard Authentic Staff exist (Strict 2-Actor Model: ADMIN and DOCTOR only)
    staff_specs = [
        (
            "4feb3aa8-9fff-40a1-a3b9-420c7b0a449d",
            "admin",
            "Quản trị viên",
            "dungxoan31@gmail.com",
            "ADMIN",
            "fac-vinmec-times-city",
            ["ADMIN", "DOCTOR"],
        ),
        (
            "af54b161-dc4c-4ade-837d-553311ed0f8d",
            "doctor-9e4927460cb04007",
            "BS. Nguyễn Hữu Dũng",
            "dung.nguyenhuu3172004@gmail.com",
            "DOCTOR",
            "fac-vinmec-times-city",
            ["DOCTOR"],
        ),
        (
            "b3e10001-dc4c-4ade-837d-553311ed0001",
            "doctor-van-tran",
            "BSCKII. Trần Thị Thanh Vân",
            "van.tranthithanh@vinmec.com",
            "DOCTOR",
            "fac-vinmec-times-city",
            ["DOCTOR"],
        ),
        (
            "b3e10002-dc4c-4ade-837d-553311ed0002",
            "doctor-yen-le",
            "ThS.BS. Lê Hoàng Yến",
            "yen.lehoang@vinmec.com",
            "DOCTOR",
            "fac-vinmec-times-city",
            ["DOCTOR"],
        ),
        (
            "b3e10003-dc4c-4ade-837d-553311ed0003",
            "doctor-trang-vu",
            "BSCKI. Vũ Thị Thu Trang",
            "trang.vuthithu@vinmec.com",
            "DOCTOR",
            "fac-vinmec-times-city",
            ["DOCTOR"],
        ),
        (
            "b3e10004-dc4c-4ade-837d-553311ed0004",
            "doctor-huy-pham",
            "BSCKI. Phạm Quốc Huy",
            "huy.phamm@vinmec.com",
            "DOCTOR",
            "fac-vinmec-central-park",
            ["DOCTOR"],
        ),
        (
            "b3e10005-dc4c-4ade-837d-553311ed0005",
            "doctor-linh-do",
            "ThS.BS. Đỗ Thùy Linh",
            "linh.dothuy@vinmec.com",
            "DOCTOR",
            "fac-vinmec-da-nang",
            ["DOCTOR"],
        ),
    ]

    for (
        user_id,
        uname,
        fname,
        mail,
        primary_role,
        fac_id,
        roles,
    ) in staff_specs:
        cur.execute(
            """
            INSERT INTO users (id, username, full_name, email, role, department, facility_id, is_active, email_verified, must_change_password, token_version, is_global_admin, created_at)
            VALUES (?, ?, ?, ?, ?, 'Khoa Chẩn đoán Hình ảnh', ?, 1, 1, 0, 13, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                full_name = excluded.full_name,
                email = excluded.email,
                role = excluded.role,
                facility_id = excluded.facility_id,
                is_active = 1,
                email_verified = 1,
                is_global_admin = excluded.is_global_admin
            """,
            (user_id, uname, fname, mail, primary_role, fac_id, 1 if uname == "admin" else 0, now_utc),
        )
        for r in roles:
            existing_grant = cur.execute(
                "SELECT id FROM user_role_grants WHERE user_id = ? AND role = ?",
                (user_id, r),
            ).fetchone()
            if existing_grant:
                continue
            if r == "ADMIN":
                has_any_admin = cur.execute("SELECT id FROM user_role_grants WHERE role = 'ADMIN'").fetchone()
                if has_any_admin:
                    continue
            grant_id = f"grant-{user_id[:8]}-{r.lower()}"
            cur.execute(
                """
                INSERT INTO user_role_grants (id, user_id, role, created_at)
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
            if len(source_image_pool) >= 120:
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
        dummy_path = upload_dir / "fallback_sample.png"
        if not dummy_path.is_file():
            import cv2

            dummy_img = np.zeros((512, 512, 3), dtype=np.uint8)
            cv2.putText(
                dummy_img,
                "VINMEC ULTRASOUND",
                (80, 260),
                cv2.FONT_HERSHEY_SIMPLEX,
                1.0,
                (200, 200, 200),
                2,
            )
            cv2.imwrite(str(dummy_path), dummy_img)
        source_image_pool.append(dummy_path)

    prepared_images: list[tuple[Path, str, int, int]] = []
    for idx, src in enumerate(source_image_pool):
        dest_filename = f"vinmec_us_{idx + 1:03d}_{src.suffix.lower().lstrip('.')}.jpg"
        dest_path = upload_dir / dest_filename
        if not dest_path.is_file():
            shutil.copy2(src, dest_path)
        sha = _sha256(dest_path)
        w, h = 512, 512
        try:
            import cv2

            im = cv2.imread(str(dest_path))
            if im is not None:
                h, w = im.shape[:2]
        except Exception:
            pass
        prepared_images.append((dest_path, sha, w, h))

    # Step 5: Clean up prior records in strict reverse-dependency order
    for t_child in [
        "notifications",
        "hitl_events",
        "hitl_sessions",
        "review_batches",
        "active_learning_queue",
        "region_caliper_events",
        "region_cdss_assessments",
        "region_assignment_batches",
        "manual_mask_drafts",
        "reviews",
        "predictions",
        "images",
        "case_leases",
        "ui_events",
        "correction_requests",
    ]:
        if t_child in tables:
            cur.execute(f"DELETE FROM {t_child}")

    if clean_all:
        cur.execute("DELETE FROM studies")
        cur.execute("DELETE FROM patients")
        cur.execute("DELETE FROM patient_directory")
    else:
        prior_study_ids = [row[0] for row in cur.execute("SELECT id FROM studies WHERE is_demo = 1").fetchall()]
        if prior_study_ids:
            placeholders = ",".join("?" for _ in prior_study_ids)
            cur.execute(f"DELETE FROM studies WHERE id IN ({placeholders})", prior_study_ids)

    con.commit()

    # Step 6: Create Demographic Personas (`patient_directory` & `patients`)
    patient_records: list[dict[str, Any]] = []
    for i, (name, byear, phone, meno) in enumerate(PATIENT_PERSONAS):
        p_dir_id = f"demo-pdir-{i + 1:04d}"
        p_res_id = f"demo-pat-{i + 1:04d}"
        p_code = f"PID-2611-{i + 101:04d}"
        anonymized_pid = f"SYN-PID-2026-{i + 101:04d}"
        age = vn_today.year - byear
        age_bucket = "<=30" if age <= 30 else ("31-40" if age <= 40 else ("41-50" if age <= 50 else ">50"))
        facility_id = facility_specs[i % len(facility_specs)][0]
        bdate = f"{byear}-{(i % 12) + 1:02d}-{(i % 27) + 1:02d}"

        nat_hmac = ma_bam_ma_benh_nhan(f"0011{byear}{i:04d}", ma_co_so=facility_id)

        cur.execute(
            """
            INSERT INTO patient_directory (id, facility_id, patient_code, display_name, birth_year, birth_date, nationality, phone, gender, national_id_hmac, version, is_active, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, 'Việt Nam', ?, 'female', ?, 1, 1, ?, ?)
            ON CONFLICT(id) DO UPDATE SET display_name = excluded.display_name
            """,
            (
                p_dir_id,
                facility_id,
                p_code,
                name,
                byear,
                bdate,
                phone,
                nat_hmac,
                now_utc - timedelta(days=25),
                now_utc,
            ),
        )

        cur.execute(
            """
            INSERT INTO patients (id, anonymized_pid, source_pid_hmac, pid_hmac_key_id, pid_hmac_scope_version, facility_id, age_bucket, menopausal_status, created_at)
            VALUES (?, ?, ?, ?, 1, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                menopausal_status = excluded.menopausal_status,
                pid_hmac_key_id = excluded.pid_hmac_key_id,
                pid_hmac_scope_version = excluded.pid_hmac_scope_version
            """,
            (
                p_res_id,
                anonymized_pid,
                nat_hmac,
                pid_key_id,
                facility_id,
                age_bucket,
                meno,
                now_utc - timedelta(days=25),
            ),
        )

        patient_records.append(
            {
                "directory_id": p_dir_id,
                "patient_id": p_res_id,
                "name": name,
                "age": age,
                "facility_id": facility_id,
                "code": p_code,
                "anonymized_pid": anonymized_pid,
                "meno": meno,
            }
        )

    con.commit()

    # Step 7: Create 75 Studies across 14-day Schedule
    # Pre-planned specifications to achieve clinical excellence:
    # 7 Doctors:
    D_DUNG = "af54b161-dc4c-4ade-837d-553311ed0f8d"
    D_VAN = "b3e10001-dc4c-4ade-837d-553311ed0001"
    D_YEN = "b3e10002-dc4c-4ade-837d-553311ed0002"
    D_TRANG = "b3e10003-dc4c-4ade-837d-553311ed0003"
    D_HUY = "b3e10004-dc4c-4ade-837d-553311ed0004"
    D_LINH = "b3e10005-dc4c-4ade-837d-553311ed0005"
    D_ADMIN = "4feb3aa8-9fff-40a1-a3b9-420c7b0a449d"

    # Specific case blueprints (days_ago, hour_step, status, doc_id, profile_idx, action)
    # Profiles:
    # 0: Dermoid (O-RADS 2)
    # 1: Chocolate (O-RADS 3)
    # 2: Serous (O-RADS 3)
    # 3: Simple cyst (O-RADS 2)
    # 4: Mucinous (O-RADS 4)
    # 5: Carcinoma (O-RADS 5)
    # 6: Normal (O-RADS 1)
    # 7: Thecoma (O-RADS 3)
    # 8: Unclassified (O-RADS 0)
    # 9: Dermoid-2 (O-RADS 2)
    # 10: Mucinous-2 (O-RADS 4)
    # 11: Chocolate-2 (O-RADS 3)
    CASE_BLUEPRINTS: list[tuple[int, int, str, str | None, int, str]] = [
        # Today vn_today (9 cases: 5 completed, 2 analyzed, 2 pending)
        (0, 0, "REVIEWED", D_DUNG, 0, "ACCEPTED_RAW"),
        (0, 1, "APPROVED", D_VAN, 1, "ACCEPTED_RAW"),
        (0, 2, "REVIEWED", D_YEN, 2, "MODIFIED"),
        (0, 3, "APPROVED", D_DUNG, 3, "ACCEPTED_RAW"),
        (0, 4, "REVIEWED", D_TRANG, 4, "MODIFIED"),
        (0, 5, "ANALYZED", D_HUY, 5, "REJECTED_ALL"),
        (0, 6, "ANALYZED", D_LINH, 6, "ACCEPTED_RAW"),
        (0, 7, "PENDING", None, 7, "ACCEPTED_RAW"),
        (0, 8, "PENDING", D_DUNG, 8, "ACCEPTED_RAW"),
        # Yesterday (8 cases: 6 completed, 1 analyzed, 1 partially reviewed)
        (1, 0, "REVIEWED", D_VAN, 9, "ACCEPTED_RAW"),
        (1, 1, "REVIEWED", D_DUNG, 10, "MODIFIED"),
        (1, 2, "APPROVED", D_ADMIN, 5, "REJECTED_ALL"),
        (1, 3, "REVIEWED", D_YEN, 6, "ACCEPTED_RAW"),
        (1, 4, "REVIEWED", D_TRANG, 1, "ACCEPTED_RAW"),
        (1, 5, "REVIEWED", D_HUY, 3, "ACCEPTED_RAW"),
        (1, 6, "ANALYZED", D_VAN, 2, "MODIFIED"),
        (1, 7, "PARTIALLY_REVIEWED", D_DUNG, 7, "ACCEPTED_RAW"),
        # Day 2 (6 cases)
        (2, 0, "REVIEWED", D_DUNG, 0, "ACCEPTED_RAW"),
        (2, 1, "APPROVED", D_VAN, 11, "ACCEPTED_RAW"),
        (2, 2, "REVIEWED", D_YEN, 4, "MODIFIED"),
        (2, 3, "REVIEWED", D_TRANG, 3, "ACCEPTED_RAW"),
        (2, 4, "REVIEWED", D_LINH, 2, "MODIFIED"),
        (2, 5, "REVIEWED", D_DUNG, 6, "ACCEPTED_RAW"),
        # Day 3 (6 cases)
        (3, 0, "REVIEWED", D_VAN, 1, "ACCEPTED_RAW"),
        (3, 1, "APPROVED", D_DUNG, 7, "ACCEPTED_RAW"),
        (3, 2, "REVIEWED", D_YEN, 0, "ACCEPTED_RAW"),
        (3, 3, "REVIEWED", D_TRANG, 8, "ACCEPTED_RAW"),
        (3, 4, "REVIEWED", D_HUY, 2, "MODIFIED"),
        (3, 5, "REVIEWED", D_ADMIN, 5, "REJECTED_ALL"),
        # Day 4 (6 cases)
        (4, 0, "REVIEWED", D_DUNG, 3, "ACCEPTED_RAW"),
        (4, 1, "APPROVED", D_VAN, 4, "MODIFIED"),
        (4, 2, "REVIEWED", D_YEN, 9, "ACCEPTED_RAW"),
        (4, 3, "REVIEWED", D_TRANG, 6, "ACCEPTED_RAW"),
        (4, 4, "REVIEWED", D_LINH, 1, "ACCEPTED_RAW"),
        (4, 5, "REVIEWED", D_DUNG, 2, "MODIFIED"),
        # Day 5 (5 cases)
        (5, 0, "REVIEWED", D_VAN, 0, "ACCEPTED_RAW"),
        (5, 1, "APPROVED", D_DUNG, 10, "MODIFIED"),
        (5, 2, "REVIEWED", D_YEN, 3, "ACCEPTED_RAW"),
        (5, 3, "REVIEWED", D_TRANG, 7, "ACCEPTED_RAW"),
        (5, 4, "REVIEWED", D_HUY, 6, "ACCEPTED_RAW"),
        # Day 6 (6 cases)
        (6, 0, "REVIEWED", D_DUNG, 1, "ACCEPTED_RAW"),
        (6, 1, "APPROVED", D_VAN, 5, "REJECTED_ALL"),
        (6, 2, "REVIEWED", D_YEN, 2, "MODIFIED"),
        (6, 3, "REVIEWED", D_TRANG, 0, "ACCEPTED_RAW"),
        (6, 4, "REVIEWED", D_LINH, 3, "ACCEPTED_RAW"),
        (6, 5, "REVIEWED", D_DUNG, 4, "MODIFIED"),
        # Day 7 (5 cases)
        (7, 0, "REVIEWED", D_VAN, 6, "ACCEPTED_RAW"),
        (7, 1, "APPROVED", D_DUNG, 8, "ACCEPTED_RAW"),
        (7, 2, "REVIEWED", D_YEN, 11, "ACCEPTED_RAW"),
        (7, 3, "REVIEWED", D_TRANG, 2, "MODIFIED"),
        (7, 4, "REVIEWED", D_ADMIN, 0, "ACCEPTED_RAW"),
        # Day 8 (5 cases)
        (8, 0, "REVIEWED", D_DUNG, 3, "ACCEPTED_RAW"),
        (8, 1, "APPROVED", D_VAN, 1, "ACCEPTED_RAW"),
        (8, 2, "REVIEWED", D_YEN, 4, "MODIFIED"),
        (8, 3, "REVIEWED", D_TRANG, 9, "ACCEPTED_RAW"),
        (8, 4, "REVIEWED", D_HUY, 7, "ACCEPTED_RAW"),
        # Day 9 (5 cases)
        (9, 0, "REVIEWED", D_DUNG, 2, "MODIFIED"),
        (9, 1, "APPROVED", D_VAN, 0, "ACCEPTED_RAW"),
        (9, 2, "REVIEWED", D_YEN, 6, "ACCEPTED_RAW"),
        (9, 3, "REVIEWED", D_TRANG, 3, "ACCEPTED_RAW"),
        (9, 4, "REVIEWED", D_LINH, 1, "ACCEPTED_RAW"),
        # Day 10 (5 cases)
        (10, 0, "REVIEWED", D_VAN, 10, "MODIFIED"),
        (10, 1, "APPROVED", D_DUNG, 3, "ACCEPTED_RAW"),
        (10, 2, "REVIEWED", D_YEN, 0, "ACCEPTED_RAW"),
        (10, 3, "REVIEWED", D_TRANG, 6, "ACCEPTED_RAW"),
        (10, 4, "REVIEWED", D_DUNG, 1, "ACCEPTED_RAW"),
        # Day 11 (4 cases)
        (11, 0, "REVIEWED", D_VAN, 2, "MODIFIED"),
        (11, 1, "APPROVED", D_DUNG, 0, "ACCEPTED_RAW"),
        (11, 2, "REVIEWED", D_YEN, 3, "ACCEPTED_RAW"),
        (11, 3, "REVIEWED", D_TRANG, 7, "ACCEPTED_RAW"),
        # Day 12 (3 cases)
        (12, 0, "REVIEWED", D_DUNG, 1, "ACCEPTED_RAW"),
        (12, 1, "APPROVED", D_VAN, 4, "MODIFIED"),
        (12, 2, "REVIEWED", D_YEN, 6, "ACCEPTED_RAW"),
        # Day 13 (2 cases)
        (13, 0, "REVIEWED", D_DUNG, 0, "ACCEPTED_RAW"),
        (13, 1, "APPROVED", D_VAN, 3, "ACCEPTED_RAW"),
    ]

    cases_seeded = 0
    images_seeded = 0
    predictions_seeded = 0
    reviews_seeded = 0
    notifications_seeded = 0
    audit_logs_seeded = 0

    base_visit_no = 101

    for idx in range(min(case_count, len(CASE_BLUEPRINTS))):
        days_ago, hour_step, status, assignee, prof_idx, doctor_action = CASE_BLUEPRINTS[idx]
        pat = patient_records[idx % len(patient_records)]
        fac_id = pat["facility_id"]

        target_day = vn_today - timedelta(days=days_ago)
        study_date = target_day.isoformat()

        # Build realistic Vietnam timestamp during clinic hours (08:00 - 17:30)
        vn_case_time = datetime(
            target_day.year, target_day.month, target_day.day, 8, 15, tzinfo=REPORT_TIMEZONE
        ) + timedelta(hours=min(hour_step, 9), minutes=(idx * 7) % 45)

        if vn_case_time > vn_now:
            vn_case_time = vn_now - timedelta(minutes=(9 - hour_step) * 12 + 5)

        case_created_at = vn_case_time.astimezone(UTC).replace(tzinfo=None)

        current_num = base_visit_no + idx
        study_id = f"demo-study-{idx + 1:04d}"
        visit_no = f"{current_num:06d}"

        side_mode = "BOTH" if (idx % 4 in (0, 1, 2)) else ("LEFT" if idx % 4 == 3 else "RIGHT")
        contra_status = "NORMAL" if side_mode != "BOTH" else ("SURGICALLY_ABSENT" if idx % 11 == 0 else "UNKNOWN")

        clinical_indication = CLINICAL_INDICATIONS[idx % len(CLINICAL_INDICATIONS)]

        cur.execute(
            """
            INSERT INTO studies (
                id, is_demo, visit_no, patient_id, patient_directory_id, patient_age,
                study_date, status, report_status, device_vendor, probe_type, ovary_side, contralateral_status,
                clinical_indication, review_revision, facility_id, assignee_id, created_at
            )
            VALUES (?, 0, ?, ?, ?, ?, ?, ?, ?, 'GE Voluson E10', 'Transvaginal RIC5-9-D', ?, ?, ?, 1, ?, ?, ?)
            """,
            (
                study_id,
                visit_no,
                pat["patient_id"],
                pat["directory_id"],
                f"{pat['age']} tuổi",
                study_date,
                (
                    "COMPLETED"
                    if status in {"REVIEWED", "APPROVED"}
                    else "IN_PROGRESS"
                    if status == "PARTIALLY_REVIEWED"
                    else "WAITING"
                ),
                status,
                side_mode,
                contra_status,
                clinical_indication,
                fac_id,
                assignee,
                case_created_at,
            ),
        )
        cases_seeded += 1

        cur.execute(
            """
            INSERT INTO audit_logs (entity_name, entity_id, action_type, actor_id, details, timestamp)
            VALUES ('study', ?, 'DEMO_CASE_INTAKE', 'clinical-admissions', ?, ?)
            """,
            (
                study_id,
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
        audit_logs_seeded += 1

        sides_to_create = ["L", "R"] if side_mode == "BOTH" else [side_mode[0]]

        for s_idx, side in enumerate(sides_to_create):
            img_idx = (idx * 2 + s_idx) % len(prepared_images)
            dest_path, sha, w, h = prepared_images[img_idx]
            image_id = f"demo-img-{idx + 1:04d}-{side}"

            cur.execute(
                """
                INSERT INTO images (
                    id, study_id, filename, laterality, raw_path,
                    source_content_sha256, width, height, quality_status, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'ACCEPTED', ?)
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
                    case_created_at,
                ),
            )
            images_seeded += 1

            if status in ("ANALYZED", "REVIEWED", "APPROVED", "PARTIALLY_REVIEWED"):
                pred_id = f"demo-pred-{idx + 1:04d}-{side}"

                # IQA Score tiering: ~66% Xuất sắc (>=0.80), ~26% Đạt chuẩn (0.55-0.79), ~8% Cần chú ý (0.35-0.49)
                iqa_seed_val = (idx * 11 + s_idx * 17) % 100
                if iqa_seed_val < 66:
                    iqa = round(0.82 + (iqa_seed_val % 14) * 0.01, 2)
                elif iqa_seed_val < 92:
                    iqa = round(0.58 + (iqa_seed_val % 21) * 0.01, 2)
                else:
                    iqa = round(0.38 + (iqa_seed_val % 10) * 0.01, 2)

                confidence = round(0.86 + (idx % 12) * 0.01, 2)
                inference_ms = 380 + (idx % 14) * 10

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

                center_x = 240 + (idx % 5) * 8
                center_y = 230 + (idx % 4) * 10
                rle_mask = _tao_mat_na_rle_ellipse(
                    chieu_rong=512,
                    chieu_cao=512,
                    tam_x=center_x,
                    tam_y=center_y,
                    ban_kinh_x=int(max_d * 1.5),
                    ban_kinh_y=int(ortho_d * 1.5),
                )

                provenance = {
                    "model": "U-Net++ ResNet34 scSE",
                    "checkpoint_sha256": "ce7580329fd8cab47cf7418e5a5ebd212bf70847983c57f352dc77a98e591e76",
                    "loss": "Combo (Dice+BCE)",
                    "weights_origin": "Vinmec Clinical Train Cohort",
                    "notice": "KẾT QUẢ AI HỖ TRỢ CHẨN ĐOÁN (RUO - Research Use Only)",
                }

                cur.execute(
                    """
                    INSERT INTO predictions (
                        id, image_id, model_version, inference_time_ms, confidence_score,
                        iqa_score, raw_mask_rle, measurements, provenance_json, created_at
                    )
                    VALUES (?, ?, 'U-Net++ ResNet34 scSE (Vinmec Clinical Weights)', ?, ?, ?, ?, ?, ?, ?)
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
                        case_created_at + timedelta(minutes=4),
                    ),
                )
                predictions_seeded += 1

                if status in ("REVIEWED", "APPROVED") or (status == "PARTIALLY_REVIEWED" and side == "L"):
                    review_id = f"demo-rev-{idx + 1:04d}-{side}"
                    action = doctor_action
                    time_spent = 95 + ((idx * 19 + s_idx * 13) % 110)

                    reviewer_id = assignee or D_DUNG

                    hitl_feedback = {
                        "orads": pathology["orads"],
                        "orads_score": pathology["orads"],
                        "lesion_type": pathology["lesion_type"],
                        "morphology_description": pathology["morphology"],
                        "doctor_action": action,
                        "data_origin": "vinmec_clinical_workflow",
                        "clinical_notes": pathology["notes"],
                        "manual_calipers": [
                            {
                                "p1": [center_x - 40, center_y],
                                "p2": [center_x + 40, center_y],
                                "length_mm": max_d,
                                "label": "D1",
                            },
                            {
                                "p1": [center_x, center_y - 25],
                                "p2": [center_x, center_y + 25],
                                "length_mm": ortho_d,
                                "label": "D2",
                            },
                        ],
                    }

                    review_created_at = case_created_at + timedelta(minutes=18 + (idx % 15))
                    mask_bytes = InferenceEngine.rle_to_mask(rle_mask).astype(np.uint8).tobytes()
                    gt_mask_sha256 = hashlib.sha256(mask_bytes).hexdigest() if status == "APPROVED" else None

                    cur.execute(
                        """
                        INSERT INTO reviews (
                            id, image_id, prediction_id, doctor_id, doctor_action,
                            verified_mask_rle, max_diameter_mm, ortho_diameter_mm,
                            total_area_cm2, lesion_type, clinical_notes, time_spent_seconds,
                            hitl_feedback, is_official_ground_truth,
                            ground_truth_confirmed_by, ground_truth_confirmed_at, ground_truth_mask_sha256,
                            created_at
                        )
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            review_id,
                            image_id,
                            pred_id,
                            reviewer_id,
                            action,
                            json.dumps(rle_mask),
                            max_d,
                            ortho_d,
                            area_cm2,
                            pathology["lesion_type"],
                            pathology["notes"],
                            time_spent,
                            json.dumps(hitl_feedback),
                            1 if status == "APPROVED" else 0,
                            reviewer_id if status == "APPROVED" else None,
                            review_created_at if status == "APPROVED" else None,
                            gt_mask_sha256,
                            review_created_at,
                        ),
                    )
                    reviews_seeded += 1

                    cur.execute(
                        """
                        INSERT INTO audit_logs (entity_name, entity_id, action_type, actor_id, details, timestamp)
                        VALUES ('doctor_reviews', ?, 'DEMO_CLINICAL_REVIEW', ?, ?, ?)
                        """,
                        (
                            review_id,
                            reviewer_id,
                            json.dumps(
                                {
                                    "visit_no": visit_no,
                                    "action": action,
                                    "orads": pathology["orads"],
                                    "lesion_type": pathology["lesion_type"],
                                },
                                ensure_ascii=False,
                            ),
                            review_created_at,
                        ),
                    )
                    audit_logs_seeded += 1

        if assignee:
            is_read = status in ("REVIEWED", "APPROVED") or days_ago > 1
            notif_id = f"demo-notif-{idx + 1:04d}"
            cur.execute(
                """
                INSERT INTO notifications (
                    id, recipient_id, facility_id, study_id, event_type,
                    title, message, is_read, read_at, dedup_key, created_at
                )
                VALUES (?, ?, ?, ?, 'CASE_ASSIGNED', ?, ?, ?, ?, ?, ?)
                """,
                (
                    notif_id,
                    assignee,
                    fac_id,
                    study_id,
                    f"Phân công ca siêu âm: Visit {visit_no}",
                    f"Bác sĩ được giao ca Visit {visit_no} của bệnh nhân {pat['name']} ({pat['age']} tuổi, {pat['meno']}).",
                    1 if is_read else 0,
                    case_created_at + timedelta(minutes=25) if is_read else None,
                    f"ASSIGN:{study_id}",
                    case_created_at,
                ),
            )
            notifications_seeded += 1

    cur.execute(
        "UPDATE visit_number_sequences SET next_value = ? WHERE id = 1",
        (base_visit_no + case_count + 10,),
    )
    con.commit()
    con.close()

    return {
        "status": "SUCCESS",
        "database": str(db_path),
        "cases_seeded": cases_seeded,
        "images_seeded": images_seeded,
        "predictions_seeded": predictions_seeded,
        "reviews_seeded": reviews_seeded,
        "patients_seeded": len(patient_records),
        "notifications_seeded": notifications_seeded,
        "audit_logs_seeded": audit_logs_seeded,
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
        default=75,
        help="Number of clinical demo cases to seed",
    )
    parser.add_argument(
        "--clean-all",
        action="store_true",
        default=True,
        help="Clean all prior demo/test cases before seeding",
    )
    args = parser.parse_args()

    print(
        f"[Seeder] Seeding target database: {args.target_db} (count={args.case_count}, clean_all={args.clean_all}) ..."
    )
    results = [seed_simulation_cohort(args.target_db, args.upload_dir, args.case_count, clean_all=args.clean_all)]

    print(json.dumps(results, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
