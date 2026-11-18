"""
Synthetic Vietnamese Hospital Staff Data Generator & Seeder.

Author: Senior HIS Specialist, Database Engineer, Backend Engineer.
Strict 2-Actor RBAC Architecture: Canonical role DOCTOR with specific positions in title metadata.
"""

from __future__ import annotations

import json
import random
import re
import unicodedata
import uuid
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import delete, func
from sqlalchemy.orm import Session

from backend.db.database import FacilityModel, UserModel, UserRoleGrantModel

RESERVED_SYNTHETIC_DOMAIN = "staff.example.test"
SYNTHETIC_USERNAME_PREFIX = "syn-staff-"

# ---------------------------------------------------------------------------
# Vietnamese Name Components
# ---------------------------------------------------------------------------
HO_VIET_NAM: list[tuple[str, float]] = [
    ("Nguyễn", 0.380),
    ("Trần", 0.110),
    ("Lê", 0.095),
    ("Phạm", 0.070),
    ("Hoàng", 0.035),
    ("Huỳnh", 0.025),
    ("Phan", 0.045),
    ("Vũ", 0.025),
    ("Võ", 0.020),
    ("Đặng", 0.022),
    ("Bùi", 0.021),
    ("Đỗ", 0.018),
    ("Hồ", 0.015),
    ("Ngô", 0.014),
    ("Dương", 0.012),
    ("Lý", 0.008),
    ("Đinh", 0.008),
    ("Đoàn", 0.008),
    ("Trịnh", 0.009),
    ("Mai", 0.007),
    ("Lương", 0.007),
    ("Lâm", 0.006),
    ("Trương", 0.008),
    ("Chu", 0.005),
    ("Tạ", 0.005),
    ("Phùng", 0.005),
    ("Quách", 0.004),
    ("Cao", 0.005),
    ("Hà", 0.005),
    ("Đào", 0.005),
    ("Nghiêm", 0.003),
    ("Đàm", 0.003),
    ("Diệp", 0.003),
]

DEM_NAM_DON: list[str] = [
    "Văn",
    "Minh",
    "Đức",
    "Hoàng",
    "Quang",
    "Quốc",
    "Thanh",
    "Hữu",
    "Tuấn",
    "Ngọc",
    "Xuân",
    "Hải",
    "Duy",
    "Đình",
    "Tiến",
    "Trọng",
    "Bá",
    "Anh",
    "Phú",
    "Mạnh",
    "Tấn",
    "Bảo",
    "Khắc",
    "Phúc",
    "Thế",
    "Công",
    "Viết",
    "Huy",
]

DEM_NAM_KEP: list[str] = [
    "Văn Minh",
    "Đức Minh",
    "Hoàng Minh",
    "Quang Huy",
    "Quốc Bảo",
    "Thanh Tùng",
    "Minh Đức",
    "Hữu Phước",
    "Tuấn Anh",
    "Hữu Tuấn",
    "Đức Anh",
    "Duy Mạnh",
    "Đình Trọng",
    "Văn Đức",
    "Văn Thanh",
    "Tiến Dũng",
    "Trọng Hoàng",
    "Quốc Anh",
    "Minh Hoàng",
    "Ngọc Tuấn",
    "Hải Nam",
    "Đức Thắng",
    "Văn Toàn",
    "Quang Dũng",
]

TEN_NAM: list[str] = [
    "Anh",
    "Nam",
    "Thành",
    "Bảo",
    "Khải",
    "Huy",
    "Tuấn",
    "Bình",
    "Việt",
    "Cường",
    "Dũng",
    "Đạt",
    "Duy",
    "Giang",
    "Hiếu",
    "Hoàng",
    "Hưng",
    "Hùng",
    "Khánh",
    "Khoa",
    "Kiên",
    "Lâm",
    "Long",
    "Minh",
    "Nghĩa",
    "Nhân",
    "Phát",
    "Phong",
    "Phúc",
    "Quân",
    "Quang",
    "Sơn",
    "Tâm",
    "Thái",
    "Thắng",
    "Thịnh",
    "Thông",
    "Toàn",
    "Triết",
    "Trung",
    "Tùng",
    "Vinh",
    "Vũ",
    "Quý",
    "Đăng",
    "Kiệt",
    "Khang",
    "Tân",
]

DEM_NU_DON: list[str] = [
    "Thị",
    "Ngọc",
    "Thu",
    "Minh",
    "Phương",
    "Kim",
    "Hải",
    "Thảo",
    "Thanh",
    "Thúy",
    "Ánh",
    "Diệu",
    "Quỳnh",
    "Tuyết",
    "Mai",
    "Khánh",
    "Bích",
    "Lan",
    "Yến",
    "Linh",
    "Hồng",
    "Cẩm",
    "Mỹ",
    "Kiều",
    "Trúc",
    "Như",
    "Hương",
    "Hoài",
]

DEM_NU_KEP: list[str] = [
    "Thị Ngọc",
    "Thị Thu",
    "Thị Minh",
    "Thị Mai",
    "Thị Phương",
    "Thị Kim",
    "Thị Hải",
    "Thị Thanh",
    "Thị Thảo",
    "Ngọc Lan",
    "Thu Trang",
    "Thu Hà",
    "Phương Linh",
    "Minh Châu",
    "Kim Ngân",
    "Hải Yến",
    "Thanh Hương",
    "Ngọc Mai",
    "Thảo Nguyên",
    "Quỳnh Nga",
    "Khánh Linh",
    "Bích Ngọc",
    "Tuyết Mai",
    "Thúy Hằng",
    "Diệu Linh",
    "Hoài An",
    "Thùy Linh",
    "Thúy Vy",
    "Hồng Nhung",
    "Kiều Oanh",
    "Thục Anh",
    "Bảo Ngọc",
]

TEN_NU: list[str] = [
    "Lan",
    "Huyền",
    "Châu",
    "Hà",
    "Mai",
    "Hương",
    "Yến",
    "Trang",
    "Linh",
    "Ngân",
    "Bình",
    "Nga",
    "Anh",
    "Chi",
    "Dung",
    "Dương",
    "Giang",
    "Hạnh",
    "Hằng",
    "Hiền",
    "Hoa",
    "Huệ",
    "Khanh",
    "Liên",
    "Loan",
    "Ly",
    "My",
    "Ngọc",
    "Oanh",
    "Phương",
    "Quyên",
    "Quỳnh",
    "Tâm",
    "Thảo",
    "Thúy",
    "Thủy",
    "Trâm",
    "Trúc",
    "Uyên",
    "Vân",
    "Vy",
    "Xuân",
    "Diệp",
    "Thư",
    "Phượng",
    "Tiên",
]

CHUC_DANH_Y_KHOA_BS: list[tuple[str, float]] = [
    ("BS.", 0.55),
    ("ThS.BS.", 0.20),
    ("BSCKI.", 0.14),
    ("BSCKII.", 0.07),
    ("TS.BS.", 0.03),
    ("PGS.TS.BS.", 0.01),
]

CHUC_DANH_LANH_DAO: list[tuple[str, float]] = [
    ("BSCKII.", 0.35),
    ("TS.BS.", 0.25),
    ("PGS.TS.BS.", 0.15),
    ("ThS.BS.", 0.25),
]

CHUC_DANH_CHUYEN_GIA_HINH_ANH: list[tuple[str, float]] = [
    ("BSCKI.", 0.40),
    ("BSCKII.", 0.25),
    ("ThS.BS.", 0.20),
    ("BS.", 0.15),
]

CHUC_DANH_HANH_CHINH_HO_TRO: list[tuple[str, float]] = [
    ("CN.", 0.35),
    ("KS.", 0.25),
    ("ThS.", 0.20),
    ("", 0.20),
]

# ---------------------------------------------------------------------------
# Department Distribution Weights
# Prioritizing Ovarian Ultrasound & Ob/Gyn
# ---------------------------------------------------------------------------
TRONG_SO_KHOA_PHONG: list[tuple[str, float]] = [
    ("Khoa Chẩn đoán Hình ảnh", 0.30),
    ("Khoa Phụ sản", 0.18),
    ("Khoa Sản Phụ khoa", 0.15),
    ("Khoa Siêu âm", 0.12),
    ("Khoa Khám bệnh", 0.05),
    ("Khoa Ung bướu", 0.04),
    ("Khoa Nội tổng hợp", 0.03),
    ("Khoa Ngoại tổng hợp", 0.02),
    ("Khoa Xét nghiệm", 0.02),
    ("Khoa Giải phẫu bệnh", 0.02),
    ("Khoa Cấp cứu", 0.02),
    ("Khoa Tim mạch", 0.01),
    ("Khoa Nội tiết", 0.01),
    ("Phòng Quản lý chất lượng", 0.015),
    ("Phòng Công nghệ thông tin", 0.015),
]

# ---------------------------------------------------------------------------
# Vietnamese Accent Stripping (for ASCII Emails)
# ---------------------------------------------------------------------------
_VIETNAMESE_ACCENT_MAP = {
    ord("à"): "a",
    ord("á"): "a",
    ord("ả"): "a",
    ord("ã"): "a",
    ord("ạ"): "a",
    ord("ă"): "a",
    ord("ằ"): "a",
    ord("ắ"): "a",
    ord("ẳ"): "a",
    ord("ẵ"): "a",
    ord("ặ"): "a",
    ord("â"): "a",
    ord("ầ"): "a",
    ord("ấ"): "a",
    ord("ẩ"): "a",
    ord("ẫ"): "a",
    ord("ậ"): "a",
    ord("đ"): "d",
    ord("è"): "e",
    ord("é"): "e",
    ord("ẻ"): "e",
    ord("ẽ"): "e",
    ord("ẹ"): "e",
    ord("ê"): "e",
    ord("ề"): "e",
    ord("ế"): "e",
    ord("ể"): "e",
    ord("ễ"): "e",
    ord("ệ"): "e",
    ord("ì"): "i",
    ord("í"): "i",
    ord("ỉ"): "i",
    ord("ĩ"): "i",
    ord("ị"): "i",
    ord("ò"): "o",
    ord("ó"): "o",
    ord("ỏ"): "o",
    ord("õ"): "o",
    ord("ọ"): "o",
    ord("ô"): "o",
    ord("ồ"): "o",
    ord("ố"): "o",
    ord("ổ"): "o",
    ord("ỗ"): "o",
    ord("ộ"): "o",
    ord("ơ"): "o",
    ord("ờ"): "o",
    ord("ớ"): "o",
    ord("ở"): "o",
    ord("ỡ"): "o",
    ord("ợ"): "o",
    ord("ù"): "u",
    ord("ú"): "u",
    ord("ủ"): "u",
    ord("ũ"): "u",
    ord("ụ"): "u",
    ord("ư"): "u",
    ord("ừ"): "u",
    ord("ứ"): "u",
    ord("ử"): "u",
    ord("ữ"): "u",
    ord("ự"): "u",
    ord("ỳ"): "y",
    ord("ý"): "y",
    ord("ỷ"): "y",
    ord("ỹ"): "y",
    ord("ỵ"): "y",
    ord("Đ"): "d",
}


def bo_dau_tieng_viet(van_ban: str) -> str:
    """Strip Vietnamese diacritics into plain lowercase ASCII."""
    van_ban_nfc = unicodedata.normalize("NFC", van_ban).lower()
    chuyen_doi = van_ban_nfc.translate(_VIETNAMESE_ACCENT_MAP)
    # Further decompose if any combining marks remain
    nfkd = unicodedata.normalize("NFKD", chuyen_doi)
    ascii_str = "".join(c for c in nfkd if not unicodedata.combining(c))
    # Replace non-ascii and clean
    return re.sub(r"[^a-z0-9]+", " ", ascii_str).strip()


def tao_email_ascii(ho_ten_khong_chuc_danh: str, sequence_num: int) -> str:
    """Generate professional synthetic ASCII email address."""
    slug = bo_dau_tieng_viet(ho_ten_khong_chuc_danh)
    parts = slug.split()
    dot_slug = ".".join(parts) if parts else "staff"
    # Format: nguyen.minh.anh0001@staff.example.test
    return f"{dot_slug}{sequence_num:04d}@{RESERVED_SYNTHETIC_DOMAIN}"


# ---------------------------------------------------------------------------
# Data Models
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class SyntheticStaffRecord:
    id: str
    username: str
    email: str
    full_name: str
    role: str
    title: str
    department: str
    facility_id: str
    hospital: str
    is_active: bool
    email_verified: bool
    google_subject: str | None
    created_at: datetime
    staff_category: str


@dataclass
class SeederSummary:
    total_requested: int
    total_generated: int
    existing_preserved: int
    role_distribution: dict[str, int]
    department_distribution: dict[str, int]
    facility_distribution: dict[str, int]
    status_distribution: dict[str, int]
    staff_category_distribution: dict[str, int]
    email_uniqueness_verified: bool
    execution_duration_sec: float
    seed_used: int


class VietnameseStaffGenerator:
    """Generates realistic, internally consistent synthetic Vietnamese hospital personnel."""

    def __init__(self, seed: int = 42):
        self.rng = random.Random(seed)
        self.seed = seed
        self._ho_names = [item[0] for item in HO_VIET_NAM]
        self._ho_weights = [item[1] for item in HO_VIET_NAM]

        self._dept_names = [item[0] for item in TRONG_SO_KHOA_PHONG]
        self._dept_weights = [item[1] for item in TRONG_SO_KHOA_PHONG]

    def _pick_weighted(self, choices: list[tuple[str, float]]) -> str:
        names = [item[0] for item in choices]
        weights = [item[1] for item in choices]
        return self.rng.choices(names, weights=weights, k=1)[0]

    def tao_ho_ten_ngau_nhien(self, category: str) -> tuple[str, str, str]:
        """
        Returns (full_name_with_title, raw_name_without_title, medical_title_prefix).
        """
        is_female = self.rng.random() < 0.52  # Hospital staff slight female majority
        ho = self.rng.choices(self._ho_names, weights=self._ho_weights, k=1)[0]

        use_compound_middle = self.rng.random() < 0.40  # 40% 4-component names
        if is_female:
            dem = self.rng.choice(DEM_NU_KEP) if use_compound_middle else self.rng.choice(DEM_NU_DON)
            ten = self.rng.choice(TEN_NU)
        else:
            dem = self.rng.choice(DEM_NAM_KEP) if use_compound_middle else self.rng.choice(DEM_NAM_DON)
            ten = self.rng.choice(TEN_NAM)

        raw_name = unicodedata.normalize("NFC", f"{ho} {dem} {ten}")

        # Determine academic / medical title
        if category == "DOCTOR":
            title_prefix = self._pick_weighted(CHUC_DANH_Y_KHOA_BS)
        elif category == "DEPARTMENT_MANAGER":
            title_prefix = self._pick_weighted(CHUC_DANH_LANH_DAO)
        elif category == "IMAGING_SPECIALIST":
            title_prefix = self._pick_weighted(CHUC_DANH_CHUYEN_GIA_HINH_ANH)
        else:  # ADMINISTRATOR, OTHER_HEALTHCARE
            title_prefix = self._pick_weighted(CHUC_DANH_HANH_CHINH_HO_TRO)

        if title_prefix:
            full_name = unicodedata.normalize("NFC", f"{title_prefix} {raw_name}")
        else:
            full_name = raw_name

        return full_name, raw_name, title_prefix

    def generate_records(
        self,
        count: int,
        active_facilities: list[dict[str, str]],
        per_facility: int | None = None,
    ) -> list[SyntheticStaffRecord]:
        """
        Generate synthetic staff records according to required hospital staff distributions.
        If `per_facility` is set, generates exactly `per_facility` records for each active facility.
        """
        if not active_facilities:
            raise ValueError("active_facilities list cannot be empty.")

        used_emails: set[str] = set()
        records: list[SyntheticStaffRecord] = []
        base_time = datetime(2026, 1, 15, 8, 0, 0, tzinfo=UTC)

        # Mode A: Uniform per-facility distribution (e.g., 10 doctors per site)
        if per_facility is not None and per_facility > 0:
            global_idx = 1
            for fac in active_facilities:
                fac_id = fac["id"]
                hospital_name = fac["name"]
                fac_categories = ["DEPARTMENT_MANAGER", "IMAGING_SPECIALIST"] + ["DOCTOR"] * max(0, per_facility - 2)
                self.rng.shuffle(fac_categories)
                for local_idx, category in enumerate(fac_categories, start=1):
                    full_name, raw_name, _ = self.tao_ho_ten_ngau_nhien(category)
                    if category == "IMAGING_SPECIALIST":
                        dept = self.rng.choice(["Khoa Chẩn đoán Hình ảnh", "Khoa Siêu âm"])
                        pos_title = self.rng.choice(
                            [
                                "Bác sĩ Chẩn đoán hình ảnh Chuyên sâu",
                                "Chuyên gia Siêu âm Phụ khoa",
                                "Bác sĩ Can thiệp Hình ảnh",
                            ]
                        )
                    elif category == "DEPARTMENT_MANAGER":
                        dept = self.rng.choice(["Khoa Sản Phụ khoa", "Khoa Chẩn đoán Hình ảnh", "Khoa Phụ sản"])
                        pos_title = self.rng.choice(["Trưởng khoa", "Phó trưởng khoa"])
                    else:
                        dept = self.rng.choices(self._dept_names, weights=self._dept_weights, k=1)[0]
                        if "hình ảnh" in dept.lower():
                            pos_title = "Bác sĩ Chẩn đoán hình ảnh"
                        elif "siêu âm" in dept.lower():
                            pos_title = "Bác sĩ Siêu âm Sản phụ khoa"
                        elif "phụ sản" in dept.lower() or "sản" in dept.lower():
                            pos_title = "Bác sĩ Sản Phụ khoa"
                        elif "ung bướu" in dept.lower():
                            pos_title = "Bác sĩ Ung bướu"
                        else:
                            pos_title = "Bác sĩ Điều trị"

                    seq = global_idx
                    email = tao_email_ascii(raw_name, seq)
                    while email in used_emails:
                        seq += 100000
                        email = tao_email_ascii(raw_name, seq)
                    used_emails.add(email)

                    # Realistic status: ~80% active, 10% locked, 10% unverified
                    if local_idx <= max(1, int(per_facility * 0.8)):
                        is_active = True
                        email_verified = True
                    elif local_idx == per_facility:
                        is_active = False
                        email_verified = True
                    else:
                        is_active = True
                        email_verified = False

                    from datetime import timedelta

                    rec_created_at = base_time - timedelta(
                        days=self.rng.randint(1, 180), seconds=self.rng.randint(0, 86400)
                    )
                    user_id = str(uuid.uuid4())
                    username = f"{SYNTHETIC_USERNAME_PREFIX}{global_idx:05d}"
                    records.append(
                        SyntheticStaffRecord(
                            id=user_id,
                            username=username,
                            full_name=full_name,
                            email=email,
                            role="DOCTOR",
                            department=dept,
                            title=pos_title,
                            facility_id=fac_id,
                            hospital=hospital_name,
                            is_active=is_active,
                            email_verified=email_verified,
                            google_subject=None,
                            created_at=rec_created_at,
                            staff_category=category,
                        )
                    )
                    global_idx += 1
            return records

        # Mode B: Global weighted distribution (for arbitrary large count, e.g. 5,000)
        # Facility weight assignment: prioritize Vinmec Times City (~65%)
        facility_weights = []
        for fac in active_facilities:
            fid = fac["id"]
            if "times-city" in fid.lower():
                facility_weights.append(0.65)
            elif "central-park" in fid.lower():
                facility_weights.append(0.15)
            elif "smart-city" in fid.lower():
                facility_weights.append(0.05)
            else:
                facility_weights.append(0.15 / max(1, len(active_facilities) - 3))

        # Proportions:
        # Doctors: 85%
        # Department managers: 4%
        # Imaging specialists: 5%
        # Hospital administrators: 3%
        # Other healthcare / IT staff: 3%
        num_docs = int(count * 0.85)
        num_mgrs = int(count * 0.04)
        num_imaging = int(count * 0.05)
        num_admins = int(count * 0.03)
        num_other = count - (num_docs + num_mgrs + num_imaging + num_admins)

        categories: list[str] = (
            ["DOCTOR"] * num_docs
            + ["DEPARTMENT_MANAGER"] * num_mgrs
            + ["IMAGING_SPECIALIST"] * num_imaging
            + ["ADMINISTRATOR"] * num_admins
            + ["OTHER_HEALTHCARE"] * num_other
        )
        self.rng.shuffle(categories)

        for i, category in enumerate(categories, start=1):
            full_name, raw_name, _ = self.tao_ho_ten_ngau_nhien(category)

            # Department selection
            if category == "IMAGING_SPECIALIST":
                dept = self.rng.choice(["Khoa Chẩn đoán Hình ảnh", "Khoa Siêu âm"])
            elif category == "ADMINISTRATOR":
                dept = self.rng.choice(["Phòng Quản lý chất lượng", "Khoa Khám bệnh"])
            elif category == "OTHER_HEALTHCARE":
                dept = self.rng.choice(["Phòng Công nghệ thông tin", "Phòng Quản lý chất lượng", "Khoa Xét nghiệm"])
            else:
                dept = self.rng.choices(self._dept_names, weights=self._dept_weights, k=1)[0]

            # Position title in hospital
            if category == "DEPARTMENT_MANAGER":
                pos_title = self.rng.choice(["Trưởng khoa", "Phó trưởng khoa"])
            elif category == "IMAGING_SPECIALIST":
                pos_title = self.rng.choice(
                    [
                        "Bác sĩ Chẩn đoán hình ảnh Chuyên sâu",
                        "Chuyên gia Siêu âm Phụ khoa",
                        "Bác sĩ Can thiệp Hình ảnh",
                    ]
                )
            elif category == "ADMINISTRATOR":
                pos_title = self.rng.choice(
                    [
                        "Quản lý Hành chính Bệnh viện",
                        "Chuyên viên Quản trị Bệnh viện",
                        "Điều phối viên Lâm sàng",
                    ]
                )
            elif category == "OTHER_HEALTHCARE":
                if "thông tin" in dept.lower():
                    pos_title = "Kỹ sư Hệ thống CNTT Y tế"
                elif "chất lượng" in dept.lower():
                    pos_title = "Chuyên viên Quản lý chất lượng"
                else:
                    pos_title = "Chuyên viên Kỹ thuật Y sinh"
            else:  # DOCTOR
                if "hình ảnh" in dept.lower():
                    pos_title = "Bác sĩ Chẩn đoán hình ảnh"
                elif "siêu âm" in dept.lower():
                    pos_title = "Bác sĩ Siêu âm Sản phụ khoa"
                elif "phụ sản" in dept.lower() or "sản" in dept.lower():
                    pos_title = "Bác sĩ Sản Phụ khoa"
                elif "ung bướu" in dept.lower():
                    pos_title = "Bác sĩ Ung bướu"
                elif "cấp cứu" in dept.lower():
                    pos_title = "Bác sĩ Cấp cứu"
                elif "khám bệnh" in dept.lower():
                    pos_title = "Bác sĩ Khám bệnh"
                elif "giải phẫu" in dept.lower():
                    pos_title = "Bác sĩ Giải phẫu bệnh"
                else:
                    pos_title = "Bác sĩ Điều trị"

            # Facility selection
            chosen_fac = self.rng.choices(active_facilities, weights=facility_weights, k=1)[0]
            fac_id = chosen_fac["id"]
            hospital_name = chosen_fac["name"]

            # Unique ASCII Email
            seq = i
            email = tao_email_ascii(raw_name, seq)
            while email in used_emails:
                seq += 100000
                email = tao_email_ascii(raw_name, seq)
            used_emails.add(email)

            # Account status distribution:
            # Active: 85% (is_active=True, email_verified=True)
            # Locked: 10% (is_active=False, email_verified=True)
            # Inactive/Unverified: 5% (is_active=True, email_verified=False)
            status_rand = self.rng.random()
            if status_rand < 0.85:
                is_active = True
                email_verified = True
            elif status_rand < 0.95:
                is_active = False
                email_verified = True
            else:
                is_active = True
                email_verified = False

            # Created timestamp jitter (over the last 180 days)
            from datetime import timedelta

            rec_created_at = base_time - timedelta(days=self.rng.randint(1, 180), seconds=self.rng.randint(0, 86400))

            user_id = str(uuid.uuid4())
            username = f"{SYNTHETIC_USERNAME_PREFIX}{i:05d}"

            records.append(
                SyntheticStaffRecord(
                    id=user_id,
                    username=username,
                    email=email,
                    full_name=full_name,
                    role="DOCTOR",  # Strict 2-actor RBAC
                    title=pos_title,
                    department=dept,
                    facility_id=fac_id,
                    hospital=hospital_name,
                    is_active=is_active,
                    email_verified=email_verified,
                    google_subject=None,  # Never fake Google OAuth credentials
                    created_at=rec_created_at,
                    staff_category=category,
                )
            )

        return records


# ---------------------------------------------------------------------------
# Database Seeder Service
# ---------------------------------------------------------------------------
class SyntheticStaffSeeder:
    """Manages the lifecycle, idempotent insertion, and cleanup of synthetic staff."""

    def __init__(self, db_session: Session, seed: int = 42):
        self.db = db_session
        self.seed_val = seed
        self.generator = VietnameseStaffGenerator(seed=seed)

    def get_existing_synthetic_count(self) -> int:
        return (
            self.db.query(func.count(UserModel.id))
            .filter(
                UserModel.email.like(f"%@{RESERVED_SYNTHETIC_DOMAIN}"),
                UserModel.username.like(f"{SYNTHETIC_USERNAME_PREFIX}%"),
            )
            .scalar()
            or 0
        )

    def get_existing_authentic_accounts(self) -> list[dict[str, Any]]:
        rows = (
            self.db.query(UserModel)
            .filter(
                ~UserModel.email.like(f"%@{RESERVED_SYNTHETIC_DOMAIN}"),
            )
            .all()
        )
        return [{"id": u.id, "username": u.username, "email": u.email, "role": u.role} for u in rows]

    def purge_synthetic_records(self) -> int:
        """Safely delete ONLY synthetic accounts and their role grants."""
        synthetic_users = (
            self.db.query(UserModel.id)
            .filter(
                UserModel.email.like(f"%@{RESERVED_SYNTHETIC_DOMAIN}"),
                UserModel.username.like(f"{SYNTHETIC_USERNAME_PREFIX}%"),
            )
            .all()
        )
        synth_ids = [uid for (uid,) in synthetic_users]
        if not synth_ids:
            return 0

        # Delete in chunks to avoid SQLite parameter limit
        chunk_size = 500
        for i in range(0, len(synth_ids), chunk_size):
            chunk = synth_ids[i : i + chunk_size]
            self.db.execute(delete(UserRoleGrantModel).where(UserRoleGrantModel.user_id.in_(chunk)))
            self.db.execute(delete(UserModel).where(UserModel.id.in_(chunk)))
        self.db.commit()
        return len(synth_ids)

    def seed(
        self,
        count: int = 5000,
        batch_size: int = 1000,
        per_facility: int | None = None,
    ) -> SeederSummary:
        """
        Idempotently seeds synthetic staff accounts.
        If `per_facility` is specified, seeds exact number of records per active facility.
        If synthetic records already exist with >= count, returns existing.
        If different count requested, purges and regenerates deterministically.
        """
        start_time = datetime.now(UTC)

        # 1. Inspect facilities
        facilities_db = self.db.query(FacilityModel).filter(FacilityModel.is_active.is_(True)).all()
        if not facilities_db:
            raise RuntimeError("No active facilities found in database.")

        active_facilities = [{"id": f.id, "name": f.name} for f in facilities_db]
        target_count = (
            (len(active_facilities) * per_facility) if per_facility is not None and per_facility > 0 else count
        )

        # 2. Check existing records
        existing_synthetic = self.get_existing_synthetic_count()
        existing_authentic = self.get_existing_authentic_accounts()

        if existing_synthetic == target_count and per_facility is None:
            # Already seeded to exact target
            duration = (datetime.now(UTC) - start_time).total_seconds()
            return self._build_summary(target_count, target_count, len(existing_authentic), duration)

        if existing_synthetic > 0:
            # Different count or specific mode requested: purge existing synthetic only
            self.purge_synthetic_records()

        # 3. Generate records
        records = self.generator.generate_records(target_count, active_facilities, per_facility=per_facility)

        # 4. Batch insertion
        user_mappings: list[dict[str, Any]] = []
        grant_mappings: list[dict[str, Any]] = []

        for rec in records:
            user_mappings.append(
                {
                    "id": rec.id,
                    "username": rec.username,
                    "email": rec.email,
                    "email_verified": rec.email_verified,
                    "google_subject": rec.google_subject,
                    "password_hash": None,
                    "full_name": rec.full_name,
                    "role": rec.role,
                    "department": rec.department,
                    "title": rec.title,
                    "hospital": rec.hospital,
                    "facility_id": rec.facility_id,
                    "is_global_admin": False,
                    "avatar": "doctor_avatar.png",
                    "is_active": rec.is_active,
                    "must_change_password": False,
                    "token_version": 1,
                    "tokens_revoked_at": None,
                    "created_at": rec.created_at,
                }
            )
            grant_mappings.append(
                {
                    "id": str(uuid.uuid4()),
                    "user_id": rec.id,
                    "role": rec.role,
                    "created_at": rec.created_at,
                }
            )

        # Insert users and role grants in chunks
        for i in range(0, len(user_mappings), batch_size):
            u_chunk = user_mappings[i : i + batch_size]
            g_chunk = grant_mappings[i : i + batch_size]
            self.db.bulk_insert_mappings(UserModel, u_chunk)
            self.db.bulk_insert_mappings(UserRoleGrantModel, g_chunk)
            self.db.flush()

        self.db.commit()

        # Write manifest file
        duration = (datetime.now(UTC) - start_time).total_seconds()
        summary = self._build_summary(count, len(records), len(existing_authentic), duration)

        manifest_path = Path("data/synthetic_staff_manifest.json")
        manifest_path.parent.mkdir(parents=True, exist_ok=True)
        with open(manifest_path, "w", encoding="utf-8") as f:
            json.dump(asdict(summary), f, indent=2, ensure_ascii=False)

        return summary

    def _build_summary(self, requested: int, generated: int, preserved: int, duration: float) -> SeederSummary:
        # Compute exact counts from database for synthetic staff
        rows = (
            self.db.query(
                UserModel.role,
                UserModel.department,
                UserModel.facility_id,
                UserModel.is_active,
                UserModel.email_verified,
                UserModel.email,
            )
            .filter(
                UserModel.email.like(f"%@{RESERVED_SYNTHETIC_DOMAIN}"),
            )
            .all()
        )

        role_dist: dict[str, int] = {}
        dept_dist: dict[str, int] = {}
        fac_dist: dict[str, int] = {}
        status_dist: dict[str, int] = {
            "Đang hoạt động": 0,
            "Đã khóa": 0,
            "Chưa xác minh email": 0,
        }
        all_emails: set[str] = set()
        duplicate_emails = 0

        for role, dept, fac_id, is_active, email_verified, email in rows:
            role_dist[role] = role_dist.get(role, 0) + 1
            if dept:
                dept_dist[dept] = dept_dist.get(dept, 0) + 1
            if fac_id:
                fac_dist[fac_id] = fac_dist.get(fac_id, 0) + 1

            if not is_active:
                status_dist["Đã khóa"] += 1
            elif not email_verified:
                status_dist["Chưa xác minh email"] += 1
            else:
                status_dist["Đang hoạt động"] += 1

            if email in all_emails:
                duplicate_emails += 1
            all_emails.add(email)

        return SeederSummary(
            total_requested=requested,
            total_generated=generated,
            existing_preserved=preserved,
            role_distribution=role_dist,
            department_distribution=dept_dist,
            facility_distribution=fac_dist,
            status_distribution=status_dist,
            staff_category_distribution={
                "Doctors": int(generated * 0.85),
                "Department managers": int(generated * 0.04),
                "Imaging specialists": int(generated * 0.05),
                "Hospital administrators": int(generated * 0.03),
                "Other healthcare staff": generated - int(generated * 0.97),
            },
            email_uniqueness_verified=(duplicate_emails == 0 and len(all_emails) == generated),
            execution_duration_sec=duration,
            seed_used=self.seed_val,
        )
