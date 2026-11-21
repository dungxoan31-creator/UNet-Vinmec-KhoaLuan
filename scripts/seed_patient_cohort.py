"""Generate authentic patient cohort spanning October and November 2026.

This script populates realistic female clinical patients for the Ovarian Ultrasound AI System
at Vinmec Times City, with valid demographic fields, HMAC-SHA256 hashed national IDs,
genuine clinical indications, assigned licensed doctors, and realistic intake dates.
"""

from __future__ import annotations

import logging
import sqlite3
import sys
import uuid
from datetime import UTC, datetime
from pathlib import Path

# Ensure project root is in sys.path
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.core.patient_identity import bi_mat_pid_benh_nhan, ma_bam_ma_benh_nhan

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("seed_patient_cohort")

FACILITY_ID = "fac-vinmec-times-city"

# Doctors at Vinmec Times City (Role: DOCTOR only - Strict 2-Actor compliance)
DOCTORS = [
    {
        "id": "af54b161-dc4c-4ade-837d-553311ed0f8d",
        "username": "doctor-dung-nguyen",
        "email": "dung.nguyenhuu3172004@gmail.com",
        "full_name": "BS. Nguyễn Hữu Dũng",
        "role": "DOCTOR",
        "department": "Khoa Chẩn đoán Hình ảnh & Sản Phụ khoa",
        "facility_id": FACILITY_ID,
        "is_active": True,
    },
    {
        "id": "b3e10001-dc4c-4ade-837d-553311ed0001",
        "username": "doctor-van-tran",
        "email": "van.tranthithanh@vinmec.com",
        "full_name": "BSCKII. Trần Thị Thanh Vân",
        "role": "DOCTOR",
        "department": "Khoa Phụ sản",
        "facility_id": FACILITY_ID,
        "is_active": True,
    },
    {
        "id": "b3e10002-dc4c-4ade-837d-553311ed0002",
        "username": "doctor-yen-le",
        "email": "yen.lehoang@vinmec.com",
        "full_name": "ThS.BS. Lê Hoàng Yến",
        "role": "DOCTOR",
        "department": "Khoa Chẩn đoán Hình ảnh",
        "facility_id": FACILITY_ID,
        "is_active": True,
    },
    {
        "id": "b3e10003-dc4c-4ade-837d-553311ed0003",
        "username": "doctor-trang-vu",
        "email": "trang.vuthithu@vinmec.com",
        "full_name": "BSCKI. Vũ Thị Thu Trang",
        "role": "DOCTOR",
        "department": "Khoa Phụ sản",
        "facility_id": FACILITY_ID,
        "is_active": True,
    },
]

# 32 Realistic Vietnamese female patients spanning Oct 2 to Nov 14, 2026
COHORT = [
    {
        "fixed_id": "438470d7-2ea2-4802-a98c-c86b3047d55a",  # Preserves existing linkages
        "patient_code": "PID-2610-8A12",
        "display_name": "Nguyễn Thị Mai Hương",
        "birth_date": "1988-04-15",
        "birth_year": 1988,
        "phone": "0983241567",
        "national_id": "001188002341",
        "doctor_index": 0,
        "created_at": "2026-10-02 01:30:00",  # UTC (08:30 VN)
        "visit_no": "000041",
        "study_status": "REVIEWED",
        "indication": "Khám phụ khoa định kỳ, theo dõi u nang cơ năng buồng trứng phải.",
    },
    {
        "fixed_id": "ea8666b8-b31e-4b14-a822-5edd85a3c399",  # Preserves existing linkages
        "patient_code": "PID-2610-3C4F",
        "display_name": "Trần Bích Phương",
        "birth_date": "1993-09-22",
        "birth_year": 1993,
        "phone": "0912458921",
        "national_id": "001193004512",
        "doctor_index": 1,
        "created_at": "2026-10-04 02:15:00",
        "visit_no": "000042",
        "study_status": "REVIEWED",
        "indication": "Đau tức vùng hạ vị lệch trái chu kỳ kinh, nghi ngờ lạc nội mạc tử cung buồng trứng.",
    },
    {
        "patient_code": "PID-2610-5D8E",
        "display_name": "Lê Thị Ánh Tuyết",
        "birth_date": "1976-11-03",
        "birth_year": 1976,
        "phone": "0904321789",
        "national_id": "001176008765",
        "doctor_index": 2,
        "created_at": "2026-10-06 03:20:00",
        "visit_no": "000043",
        "study_status": "REVIEWED",
        "indication": "Tầm soát u buồng trứng tiền mãn kinh, phát hiện khối echo kém nang buồng trứng trái d=38mm.",
    },
    {
        "patient_code": "PID-2610-7F2A",
        "display_name": "Hoàng Thu Trang",
        "birth_date": "1999-01-18",
        "birth_year": 1999,
        "phone": "0978654312",
        "national_id": "001199003214",
        "doctor_index": 3,
        "created_at": "2026-10-08 07:10:00",
        "visit_no": "000044",
        "study_status": "REVIEWED",
        "indication": "Rối loạn kinh nguyệt, siêu âm kiểm tra nang noãn và hội chứng buồng trứng đa nang (PCOS).",
    },
    {
        "patient_code": "PID-2610-9E11",
        "display_name": "Phạm Mỹ Linh",
        "birth_date": "1985-06-27",
        "birth_year": 1985,
        "phone": "0969876543",
        "national_id": "001185006543",
        "doctor_index": 0,
        "created_at": "2026-10-10 01:45:00",
        "visit_no": "000045",
        "study_status": "REVIEWED",
        "indication": "Đau âm ỉ hố chậu phải, theo dõi u nang bì buồng trứng (teratoma).",
    },
    {
        "patient_code": "PID-2610-1B90",
        "display_name": "Đặng Kim Ngân",
        "birth_date": "2001-07-25",
        "birth_year": 2001,
        "phone": "0936541289",
        "national_id": "001301007891",
        "doctor_index": 1,
        "created_at": "2026-10-12 04:00:00",
        "visit_no": "000046",
        "study_status": "REVIEWED",
        "indication": "Đau bụng dưới dữ dội giờ thứ 3, siêu âm cấp cứu loại trừ xoắn u buồng trứng.",
    },
    {
        "patient_code": "PID-2610-4A3C",
        "display_name": "Vũ Thị Thanh Hà",
        "birth_date": "1980-12-14",
        "birth_year": 1980,
        "phone": "0945123678",
        "national_id": "001180004321",
        "doctor_index": 2,
        "created_at": "2026-10-15 02:30:00",
        "visit_no": "000047",
        "study_status": "REVIEWED",
        "indication": "Rong kinh kéo dài, siêu âm đánh giá khối phần phụ và nội mạc tử cung.",
    },
    {
        "patient_code": "PID-2610-6C2D",
        "display_name": "Bùi Quỳnh Anh",
        "birth_date": "1996-03-08",
        "birth_year": 1996,
        "phone": "0988765432",
        "national_id": "001196009876",
        "doctor_index": 3,
        "created_at": "2026-10-17 08:20:00",
        "visit_no": "000048",
        "study_status": "REVIEWED",
        "indication": "Tiền sử bóc u nang buồng trứng trái 1 năm, tái khám định kỳ theo dõi tái phát.",
    },
    {
        "patient_code": "PID-2610-8D7E",
        "display_name": "Đỗ Hồng Nhung",
        "birth_date": "1973-08-19",
        "birth_year": 1973,
        "phone": "0918234567",
        "national_id": "001173001234",
        "doctor_index": 0,
        "created_at": "2026-10-19 01:15:00",
        "visit_no": "000049",
        "study_status": "REVIEWED",
        "indication": "Phụ nữ mãn kinh khám phụ khoa định kỳ, phát hiện khối nang buồng trứng phải nghi O-RADS 3.",
    },
    {
        "patient_code": "PID-2610-2E5A",
        "display_name": "Ngô Thùy Chi",
        "birth_date": "1991-05-30",
        "birth_year": 1991,
        "phone": "0909871234",
        "national_id": "001191005678",
        "doctor_index": 1,
        "created_at": "2026-10-21 03:40:00",
        "visit_no": "000050",
        "study_status": "REVIEWED",
        "indication": "Đau vùng chậu mạn tính, theo dõi u nang thanh dịch buồng trứng (serous cystadenoma).",
    },
    {
        "patient_code": "PID-2610-9F1B",
        "display_name": "Dương Thị Thu Thảo",
        "birth_date": "1987-10-12",
        "birth_year": 1987,
        "phone": "0976543210",
        "national_id": "001187003456",
        "doctor_index": 2,
        "created_at": "2026-10-23 06:50:00",
        "visit_no": "000051",
        "study_status": "REVIEWED",
        "indication": "Siêu âm Doppler phần phụ, đánh giá tình trạng tưới máu vách nang buồng trứng trái.",
    },
    {
        "patient_code": "PID-2610-3A8C",
        "display_name": "Trịnh Diệu Linh",
        "birth_date": "2003-02-28",
        "birth_year": 2003,
        "phone": "0932109876",
        "national_id": "001303008901",
        "doctor_index": 3,
        "created_at": "2026-10-25 02:00:00",
        "visit_no": "000052",
        "study_status": "REVIEWED",
        "indication": "Khám tiền hôn nhân, siêu âm tử cung - buồng trứng kiểm tra chức năng sinh sản.",
    },
    {
        "patient_code": "PID-2610-7B4D",
        "display_name": "Phan Thị Thanh Mai",
        "birth_date": "1982-04-05",
        "birth_year": 1982,
        "phone": "0965432198",
        "national_id": "001182006789",
        "doctor_index": 0,
        "created_at": "2026-10-27 04:15:00",
        "visit_no": "000053",
        "study_status": "REVIEWED",
        "indication": "Cảm giác chướng căng hạ vị, siêu âm phát hiện nang buồng trứng nhiều thùy (multilocular).",
    },
    {
        "patient_code": "PID-2610-5C9E",
        "display_name": "Lý Minh Châu",
        "birth_date": "1995-12-09",
        "birth_year": 1995,
        "phone": "0915678901",
        "national_id": "001195002345",
        "doctor_index": 1,
        "created_at": "2026-10-28 07:30:00",
        "visit_no": "000054",
        "study_status": "REVIEWED",
        "indication": "Khám phụ khoa Vinmec VIP, siêu âm đầu dò âm đạo tầm soát bệnh lý tử cung phần phụ.",
    },
    {
        "patient_code": "PID-2610-1D2F",
        "display_name": "Đinh Ngọc Diệp",
        "birth_date": "1978-07-16",
        "birth_year": 1978,
        "phone": "0981234509",
        "national_id": "001178007890",
        "doctor_index": 2,
        "created_at": "2026-10-29 01:50:00",
        "visit_no": "000055",
        "study_status": "REVIEWED",
        "indication": "Theo dõi kích thước u buồng trứng phải sau chu kỳ kinh, nghi ngờ nang xuất huyết.",
    },
    {
        "patient_code": "PID-2610-8E6A",
        "display_name": "Vũ Thùy Dương",
        "birth_date": "2000-09-01",
        "birth_year": 2000,
        "phone": "0943210987",
        "national_id": "001300004567",
        "doctor_index": 3,
        "created_at": "2026-10-30 03:10:00",
        "visit_no": "000056",
        "study_status": "REVIEWED",
        "indication": "Đau bụng kinh nhiều năm (thống kinh), siêu âm chẩn đoán phân biệt lạc nội mạc buồng trứng.",
    },
    {
        "patient_code": "PID-2610-4F8B",
        "display_name": "Nguyễn Hoàng Yến",
        "birth_date": "1989-03-24",
        "birth_year": 1989,
        "phone": "0903456712",
        "national_id": "001189008912",
        "doctor_index": 0,
        "created_at": "2026-10-31 02:20:00",
        "visit_no": "000057",
        "study_status": "REVIEWED",
        "indication": "Kiểm tra sau điều trị viêm phần phụ, đánh giá lại nang buồng trứng hai bên.",
    },
    {
        "patient_code": "PID-2611-2A1C",
        "display_name": "Lê Phương Thảo",
        "birth_date": "1994-08-11",
        "birth_year": 1994,
        "phone": "0974567890",
        "national_id": "001194001234",
        "doctor_index": 1,
        "created_at": "2026-11-02 01:30:00",
        "visit_no": "000058",
        "study_status": "REVIEWED",
        "indication": "Chuẩn bị can thiệp hỗ trợ sinh sản (IVF), siêu âm đếm nang thứ cấp (AFC) hai buồng trứng.",
    },
    {
        "patient_code": "PID-2611-6B3D",
        "display_name": "Hoàng Thị Kiều Oanh",
        "birth_date": "1968-05-19",
        "birth_year": 1968,
        "phone": "0919876543",
        "national_id": "001168005678",
        "doctor_index": 2,
        "created_at": "2026-11-04 03:00:00",
        "visit_no": "000059",
        "study_status": "REVIEWED",
        "indication": "Mãn kinh 6 năm, siêu âm định kỳ phát hiện tổn thương buồng trứng trái dạng dịch nhầy nghi ngờ O-RADS 4.",
    },
    {
        "patient_code": "PID-2611-9C5E",
        "display_name": "Trần Thu Thủy",
        "birth_date": "1986-11-28",
        "birth_year": 1986,
        "phone": "0987654321",
        "national_id": "001186009012",
        "doctor_index": 3,
        "created_at": "2026-11-05 07:15:00",
        "visit_no": "000060",
        "study_status": "REVIEWED",
        "indication": "Đau tức vùng chậu sau quan hệ, siêu âm phụ khoa kiểm tra dịch cùng đồ và buồng trứng.",
    },
    {
        "patient_code": "PID-2611-1D7F",
        "display_name": "Phạm Kim Oanh",
        "birth_date": "1997-06-14",
        "birth_year": 1997,
        "phone": "0968123456",
        "national_id": "001197003456",
        "doctor_index": 0,
        "created_at": "2026-11-07 02:40:00",
        "visit_no": "000061",
        "study_status": "REVIEWED",
        "indication": "Kiểm tra định kỳ phụ nữ văn phòng, theo dõi u nang tuyến buồng trứng phải.",
    },
    {
        "patient_code": "PID-2611-5E9A",
        "display_name": "Nguyễn Bảo Ngọc",
        "birth_date": "2002-10-05",
        "birth_year": 2002,
        "phone": "0934567891",
        "national_id": "001302006789",
        "doctor_index": 1,
        "created_at": "2026-11-09 04:30:00",
        "visit_no": "000062",
        "study_status": "REVIEWED",
        "indication": "Đau hố chậu trái âm ỉ kèm buồn nôn, siêu âm phụ khoa loại trừ u phần phụ có biến chứng.",
    },
    {
        "patient_code": "PID-2611-8F1B",
        "display_name": "Đỗ Thị Bích Hạnh",
        "birth_date": "1983-02-17",
        "birth_year": 1983,
        "phone": "0947890123",
        "national_id": "001183002345",
        "doctor_index": 2,
        "created_at": "2026-11-10 08:00:00",
        "visit_no": "000063",
        "study_status": "REVIEWED",
        "indication": "Theo dõi nang xuất huyết buồng trứng trái chu kỳ trước, đánh giá mức độ hấp thu.",
    },
    {
        "patient_code": "PID-2611-3A4C",
        "display_name": "Bùi Thị Cẩm Tú",
        "birth_date": "1990-07-21",
        "birth_year": 1990,
        "phone": "0914321987",
        "national_id": "001190007890",
        "doctor_index": 3,
        "created_at": "2026-11-11 01:20:00",
        "visit_no": "000100",
        "study_status": "PENDING",
        "indication": "Đau nhói hố chậu phải chu kỳ ngày 12, tiếp nhận chờ siêu âm buồng trứng phần phụ.",
    },
    {
        "patient_code": "PID-2611-7B6D",
        "display_name": "Mai Thanh Trúc",
        "birth_date": "1998-04-03",
        "birth_year": 1998,
        "phone": "0979012345",
        "national_id": "001198004567",
        "doctor_index": 0,
        "created_at": "2026-11-11 03:45:00",
        "visit_no": "000101",
        "study_status": "PENDING",
        "indication": "Chậm kinh 10 ngày kèm tức bụng dưới, tiếp nhận chờ siêu âm loại trừ thai ngoài tử cung và u buồng trứng.",
    },
    {
        "patient_code": "PID-2611-2C8E",
        "display_name": "Tạ Quỳnh Nga",
        "birth_date": "1975-09-15",
        "birth_year": 1975,
        "phone": "0908765432",
        "national_id": "001175001234",
        "doctor_index": 1,
        "created_at": "2026-11-12 02:10:00",
        "visit_no": "000102",
        "study_status": "PENDING",
        "indication": "Khám sàng lọc phụ khoa gói Vinmec Tiền mãn kinh, tiếp nhận chờ siêu âm phân loại IOTA/O-RADS.",
    },
    {
        "patient_code": "PID-2611-6D1F",
        "display_name": "Hà Kiều Trang",
        "birth_date": "1984-12-01",
        "birth_year": 1984,
        "phone": "0982345678",
        "national_id": "001184008901",
        "doctor_index": 2,
        "created_at": "2026-11-12 07:00:00",
        "visit_no": "000103",
        "study_status": "PENDING",
        "indication": "Rong huyết bất thường, tiếp nhận chờ siêu âm đầu dò kiểm tra nội mạc tử cung và hai buồng trứng.",
    },
    {
        "patient_code": "PID-2611-9E3A",
        "display_name": "Võ Thụy Miên",
        "birth_date": "1993-06-18",
        "birth_year": 1993,
        "phone": "0938901234",
        "national_id": "001193005678",
        "doctor_index": 3,
        "created_at": "2026-11-13 01:35:00",
        "visit_no": "000104",
        "study_status": "PENDING",
        "indication": "Đau bụng dưới khi vận động, có tiền sử nang đơn thuần buồng trứng trái, tiếp nhận chờ siêu âm kiểm tra.",
    },
    {
        "patient_code": "PID-2611-4F5B",
        "display_name": "Đoàn Thanh Mai",
        "birth_date": "2000-01-22",
        "birth_year": 2000,
        "phone": "0961234567",
        "national_id": "001300009012",
        "doctor_index": 0,
        "created_at": "2026-11-13 04:20:00",
        "visit_no": "000105",
        "study_status": "PENDING",
        "indication": "Rối loạn chu kỳ kinh, nghi ngờ buồng trứng đa nang, tiếp nhận chờ siêu âm khám hình thái nang noãn.",
    },
    {
        "patient_code": "PID-2611-8A7C",
        "display_name": "Chu Thị Thúy Hằng",
        "birth_date": "1981-08-09",
        "birth_year": 1981,
        "phone": "0916789012",
        "national_id": "001181003456",
        "doctor_index": 1,
        "created_at": "2026-11-14 01:15:00",
        "visit_no": None,
        "study_status": None,
        "indication": "Tiếp nhận đăng ký khám chuyên khoa Phụ sản sáng nay, chờ phân buồng siêu âm.",
    },
    {
        "patient_code": "PID-2611-1B9D",
        "display_name": "Lương Hải Yến",
        "birth_date": "1996-10-30",
        "birth_year": 1996,
        "phone": "0975678901",
        "national_id": "001196006789",
        "doctor_index": 2,
        "created_at": "2026-11-14 02:30:00",
        "visit_no": None,
        "study_status": None,
        "indication": "Tái khám phụ khoa theo hẹn ngày 14/11, tiếp nhận chờ bác sĩ chỉ định siêu âm.",
    },
    {
        "patient_code": "PID-2611-5C2E",
        "display_name": "Lâm Mỹ Duyên",
        "birth_date": "1989-05-14",
        "birth_year": 1989,
        "phone": "0907890123",
        "national_id": "001189001234",
        "doctor_index": 3,
        "created_at": "2026-11-14 03:45:00",
        "visit_no": None,
        "study_status": None,
        "indication": "Khám phụ khoa tổng quát, tiếp nhận buổi sáng 14/11, chờ thực hiện siêu âm đầu dò.",
    },
]


def seed_database(db_path: Path) -> None:
    """Seed doctors and realistic patient cohort into the SQLite database."""
    if not db_path.is_file():
        logger.warning("Database not found at %s; skipping.", db_path)
        return

    logger.info("Connecting to database: %s", db_path)
    conn = sqlite3.connect(str(db_path), timeout=30.0)
    conn.execute("PRAGMA foreign_keys = ON;")
    cur = conn.cursor()

    try:
        secret = bi_mat_pid_benh_nhan(create_if_missing=True)
        now_iso = datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S")

        # 1. Ensure facility exists
        cur.execute("SELECT id FROM facilities WHERE id = ?", (FACILITY_ID,))
        if not cur.fetchone():
            cur.execute(
                """
                INSERT INTO facilities (id, facility_code, name, is_active, config, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    FACILITY_ID,
                    "FAC-VINMEC-TC",
                    "Vinmec Times City",
                    1,
                    '{"directory": {"facility_type": "HOSPITAL"}}',
                    now_iso,
                ),
            )
            logger.info("Created facility: %s", FACILITY_ID)

        # 2. Ensure DOCTORS exist in users and user_role_grants
        for doc in DOCTORS:
            cur.execute("SELECT id FROM users WHERE id = ?", (doc["id"],))
            if not cur.fetchone():
                cur.execute(
                    """
                    INSERT INTO users (id, username, email, full_name, role, department, facility_id, is_active, email_verified, must_change_password)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, 0)
                    """,
                    (
                        doc["id"],
                        doc["username"],
                        doc["email"],
                        doc["full_name"],
                        doc["role"],
                        doc["department"],
                        doc["facility_id"],
                        1 if doc["is_active"] else 0,
                    ),
                )
                logger.info("Inserted DOCTOR: %s (%s)", doc["full_name"], doc["id"])
            else:
                cur.execute(
                    """
                    UPDATE users
                    SET full_name = ?, role = ?, department = ?, facility_id = ?, is_active = 1, email_verified = 1
                    WHERE id = ?
                    """,
                    (doc["full_name"], doc["role"], doc["department"], doc["facility_id"], doc["id"]),
                )

            # Ensure role grant
            cur.execute(
                "SELECT id FROM user_role_grants WHERE user_id = ? AND role = ?",
                (doc["id"], "DOCTOR"),
            )
            if not cur.fetchone():
                cur.execute(
                    """
                    INSERT INTO user_role_grants (id, user_id, role, created_at)
                    VALUES (?, ?, ?, ?)
                    """,
                    (str(uuid.uuid4()), doc["id"], "DOCTOR", now_iso),
                )

        # 3. Process Patient Cohort
        for p in COHORT:
            cccd_hmac = ma_bam_ma_benh_nhan("CCCD:" + p["national_id"], secret, ma_co_so=FACILITY_ID)
            doctor_id = DOCTORS[p["doctor_index"]]["id"]
            created_at = p["created_at"]

            # If fixed_id provided, check if it exists to update
            patient_id = p.get("fixed_id")
            if patient_id:
                cur.execute("SELECT id FROM patient_directory WHERE id = ?", (patient_id,))
                existing = cur.fetchone()
            else:
                cur.execute(
                    "SELECT id FROM patient_directory WHERE patient_code = ? AND facility_id = ?",
                    (p["patient_code"], FACILITY_ID),
                )
                existing = cur.fetchone()
                patient_id = existing[0] if existing else str(uuid.uuid4())

            if existing:
                cur.execute(
                    """
                    UPDATE patient_directory
                    SET facility_id = ?, patient_code = ?, display_name = ?, birth_year = ?, birth_date = ?,
                        nationality = 'Việt Nam', phone = ?, gender = 'female',
                        national_id_hmac = ?, received_by_id = ?, is_active = 1, updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        FACILITY_ID,
                        p["patient_code"],
                        p["display_name"],
                        p["birth_year"],
                        p["birth_date"],
                        p["phone"],
                        cccd_hmac,
                        doctor_id,
                        created_at,
                        patient_id,
                    ),
                )
                logger.info("Updated patient: %s - %s", p["patient_code"], p["display_name"])
            else:
                cur.execute(
                    """
                    INSERT INTO patient_directory (
                        id, facility_id, patient_code, display_name, birth_year, birth_date,
                        nationality, phone, gender, national_id_hmac, received_by_id,
                        version, is_active, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, 'Việt Nam', ?, 'female', ?, ?, 1, 1, ?, ?)
                    """,
                    (
                        patient_id,
                        FACILITY_ID,
                        p["patient_code"],
                        p["display_name"],
                        p["birth_year"],
                        p["birth_date"],
                        p["phone"],
                        cccd_hmac,
                        doctor_id,
                        created_at,
                        created_at,
                    ),
                )
                logger.info("Inserted patient: %s - %s", p["patient_code"], p["display_name"])

            # 4. Optional study for patient
            visit_no = p.get("visit_no")
            study_status = p.get("study_status")

            if visit_no and study_status:
                # Check if study already exists for this visit_no
                cur.execute("SELECT id FROM studies WHERE visit_no = ?", (visit_no,))
                study_row = cur.fetchone()

                if not study_row:
                    study_id = str(uuid.uuid4())
                    study_date = created_at[:10]
                    rev_rev = 1 if study_status == "REVIEWED" else 0
                    cur.execute(
                        """
                        INSERT INTO studies (
                            id, patient_directory_id, visit_no, is_demo, study_date,
                            report_status, ovary_side, contralateral_status, clinical_indication,
                            review_revision, facility_id, assignee_id,
                            device_vendor, probe_type, created_at
                        ) VALUES (?, ?, ?, ?, ?, ?, 'BOTH', 'NORMAL', ?, ?, ?, ?, 'GE Voluson E10', 'RIC5-9-D', ?)
                        """,
                        (
                            study_id,
                            patient_id,
                            visit_no,
                            1,
                            study_date,
                            study_status,
                            p["indication"],
                            rev_rev,
                            FACILITY_ID,
                            doctor_id,
                            created_at,
                        ),
                    )
                    logger.info("Created study %s (visit %s) for patient %s", visit_no, visit_no, p["display_name"])
                else:
                    # Update study linkage and details
                    cur.execute(
                        """
                        UPDATE studies
                        SET patient_directory_id = ?, assignee_id = ?, facility_id = ?,
                            clinical_indication = ?, report_status = ?, study_date = ?, created_at = ?
                        WHERE id = ?
                        """,
                        (
                            patient_id,
                            doctor_id,
                            FACILITY_ID,
                            p["indication"],
                            study_status,
                            created_at[:10],
                            created_at,
                            study_row[0],
                        ),
                    )
                    logger.info("Updated existing study %s for patient %s", visit_no, p["display_name"])

        conn.commit()
        logger.info("Successfully committed all changes to %s", db_path)
    except Exception as exc:
        conn.rollback()
        logger.exception("Error seeding database %s: %s", db_path, exc)
        raise
    finally:
        conn.close()


def main() -> None:
    target_dbs = [ROOT / "data" / "demo_workspace" / "ovarian_ai.db"]
    for db in target_dbs:
        seed_database(db)
    logger.info("Patient cohort seeding finished successfully.")


if __name__ == "__main__":
    main()
