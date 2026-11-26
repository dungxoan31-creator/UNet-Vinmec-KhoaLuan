"""
Database Engine & ORM Models for Ovarian Ultrasound AI System (SQLAlchemy + SQLite).
Author: Nguyen Huu Dung (MIS 65A - NEU)
"""

import hashlib
import json
import logging
import os
import re
import secrets
import sqlite3
import unicodedata
import uuid
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    LargeBinary,
    MetaData,
    String,
    Table,
    Text,
    UniqueConstraint,
    and_,
    cast,
    create_engine,
    event,
    func,
    select,
    text,
)
from sqlalchemy import case as sa_case
from sqlalchemy import inspect as sa_inspect
from sqlalchemy.engine import Engine
from sqlalchemy.ext.hybrid import hybrid_property
from sqlalchemy.orm import Session, declarative_base, relationship, sessionmaker, synonym, validates
from sqlalchemy.schema import CreateIndex, CreateTable
from sqlalchemy.types import TypeDecorator

from backend.core.hitl_event_types import HITL_EVENT_TYPES
from backend.core.hitl_session_domains import (
    HITL_SESSION_DATA_ORIGINS,
    HITL_SESSION_ROLES,
    HITL_SESSION_STATUSES,
)
from backend.core.study_domains import (
    DANH_SACH_BEN_BUONG_TRUNG_CA_CHUP,
    DANH_SACH_TRANG_THAI_BAO_CAO,
    DANH_SACH_TRANG_THAI_DOI_BEN,
    REPORT_REVIEWED_STATUSES,
    ExamStatus,
    has_completed_review,
)


def _sql_string_values(values: frozenset[str]) -> str:
    return ", ".join("'" + value.replace("'", "''") + "'" for value in sorted(values))


_SQL_LOAI_SU_KIEN_HITL = _sql_string_values(HITL_EVENT_TYPES)
_HITL_SESSION_ROLE_SQL = _sql_string_values(HITL_SESSION_ROLES)
_HITL_SESSION_DATA_ORIGIN_SQL = _sql_string_values(HITL_SESSION_DATA_ORIGINS)
_HITL_SESSION_STATUS_SQL = _sql_string_values(HITL_SESSION_STATUSES)
_SQL_TRANG_THAI_CA_CHUP = _sql_string_values(ExamStatus)
_SQL_TRANG_THAI_BAO_CAO = _sql_string_values(DANH_SACH_TRANG_THAI_BAO_CAO)
_SQL_BEN_BUONG_TRUNG_CA_CHUP = _sql_string_values(DANH_SACH_BEN_BUONG_TRUNG_CA_CHUP)
_SQL_TRANG_THAI_DOI_BEN = _sql_string_values(DANH_SACH_TRANG_THAI_DOI_BEN)


def fold_search_text(value: str | None) -> str | None:
    """Case- and accent-insensitive search key: 'Đặng Thị Ánh' -> 'dang thi anh'."""
    if value is None:
        return None
    decomposed = unicodedata.normalize("NFD", str(value).replace("Đ", "D").replace("đ", "d"))
    folded = "".join(ch for ch in decomposed if not unicodedata.combining(ch)).casefold()
    return " ".join(folded.split())


_VIETNAMESE_LETTERS = "àáảãạăằắẳẵặâầấẩẫậèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợùúủũụưừứửữựỳýỷỹỵđ"
_VIETNAMESE_FOLD_FROM = _VIETNAMESE_LETTERS + _VIETNAMESE_LETTERS.upper() + "\u0300\u0301\u0302\u0303\u0306\u0309\u031b\u0323"
_VIETNAMESE_FOLD_TO = fold_search_text(_VIETNAMESE_LETTERS) * 2


def folded_name(db: Any, column: Any) -> Any:
    if db.get_bind().dialect.name == "sqlite":
        return func.vn_fold(column)
    translated = func.translate(column, _VIETNAMESE_FOLD_FROM, _VIETNAMESE_FOLD_TO)
    return func.lower(func.trim(func.regexp_replace(translated, "[[:space:]]+", " ", "g")))


def name_contains(db: Any, column: Any, term: str) -> Any:
    return folded_name(db, column).contains(fold_search_text(term), autoescape=True)


@event.listens_for(Engine, "connect")
def set_sqlite_pragma(dbapi_connection, connection_record):
    if isinstance(dbapi_connection, sqlite3.Connection):
        # SQLite lower() only folds ASCII; patient search uses this instead.
        dbapi_connection.create_function("vn_fold", 1, fold_search_text, deterministic=True)
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA recursive_triggers=ON")
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA busy_timeout=10000")
        cursor.close()


_env_db_path = os.environ.get("APP_DB_PATH")
if _env_db_path:
    DB_PATH = (
        os.path.abspath(_env_db_path)
        if os.path.isabs(_env_db_path)
        else os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", _env_db_path))
    )
else:
    # Single operational DB: the same file the web prototype (scripts/serve.py) serves.
    DB_PATH = os.path.abspath(
        os.path.join(os.path.dirname(__file__), "..", "..", "data", "demo_workspace", "ovarian_ai.db")
    )

_env_database_url = os.environ.get("DATABASE_URL")
if _env_database_url:
    if _env_database_url.startswith(("postgresql://", "postgres://", "postgresql+psycopg://")):
        if _env_database_url.startswith("postgres://"):
            DATABASE_URL = "postgresql+psycopg://" + _env_database_url[len("postgres://") :]
        elif _env_database_url.startswith("postgresql://"):
            DATABASE_URL = "postgresql+psycopg://" + _env_database_url[len("postgresql://") :]
        else:
            DATABASE_URL = _env_database_url
        engine = create_engine(
            DATABASE_URL,
            pool_pre_ping=True,
            pool_size=10,
            max_overflow=20,
            hide_parameters=True,  # SQL error text is logged; bound values may be patient data
        )
    elif _env_database_url.startswith("sqlite://"):
        DATABASE_URL = _env_database_url
        engine = create_engine(
            DATABASE_URL, connect_args={"check_same_thread": False, "timeout": 30}, hide_parameters=True
        )
    else:
        raise ValueError(
            f"Unsupported database scheme in DATABASE_URL: {_env_database_url}. "
            "Supported schemes: postgresql://, postgresql+psycopg://, sqlite://."
        )
else:
    DATABASE_URL = f"sqlite:///{DB_PATH}"
    engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False, "timeout": 30}, hide_parameters=True)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base(
    metadata=MetaData(
        naming_convention={
            "pk": "pk_%(table_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
            "uq": "uq_%(table_name)s_%(column_0_name)s",
            "ix": "ix_%(table_name)s_%(column_0_name)s",
        }
    )
)


def connect_sqlite(path: str, **kwargs) -> sqlite3.Connection:
    """Open a raw SQLite connection with the same foreign-key policy as ORM connections."""
    kwargs.setdefault("timeout", 10.0)
    connection = sqlite3.connect(path, **kwargs)
    connection.execute("PRAGMA foreign_keys=ON")
    connection.execute("PRAGMA recursive_triggers=ON")
    connection.execute("PRAGMA journal_mode=WAL")
    connection.execute("PRAGMA busy_timeout=10000")
    return connection


def sinh_ma_benh_nhan(db: Any = None) -> str:
    """Generate unique patient directory code: PID-YYMM-XXXX."""
    date_part = datetime.now(UTC).strftime("%y%m")
    if db is not None:
        for _ in range(30):
            random_part = secrets.token_hex(2).upper()
            code = f"PID-{date_part}-{random_part}"
            exists = db.query(PatientModel.id).filter_by(patient_code=code).first()
            if not exists:
                return code
    random_part = secrets.token_hex(2).upper()
    return f"PID-{date_part}-{random_part}"


class FacilityModel(Base):
    __tablename__ = "co_so_y_te"
    __table_args__ = (
        CheckConstraint("typeof(kich_hoat) = 'integer' AND kich_hoat IN (0, 1)", name="ck_co_so_y_te_kich_hoat").ddl_if(
            dialect="sqlite"
        ),
        CheckConstraint("cau_hinh_json IS NULL OR json_valid(cau_hinh_json)", name="ck_co_so_y_te_cau_hinh_json").ddl_if(
            dialect="sqlite"
        ),
    )

    id = Column("co_so_y_te_id", String(36), primary_key=True)
    facility_id = synonym("id")
    ma_co_so_viet_tat = Column(String(32), unique=True, nullable=False)
    facility_code = synonym("ma_co_so_viet_tat")
    ten = Column(String(128), nullable=False)
    name = synonym("ten")
    kich_hoat = Column(Boolean, default=True, nullable=False)
    is_active = synonym("kich_hoat")
    cau_hinh_json = Column(JSON, nullable=True)
    config = synonym("cau_hinh_json")
    tao_luc = Column(DateTime, default=lambda: datetime.now(UTC))
    created_at = synonym("tao_luc")

    users = relationship("UserModel", back_populates="facility")


THU_MUC_CO_SO_VINMEC = (
    {
        "id": "fac-vinmec-times-city",
        "facility_code": "FAC-VINMEC-TC",
        "name": "Bệnh viện Đa khoa Quốc tế Vinmec Times City",
        "facility_type": "HOSPITAL",
        "address": "Số 458 Minh Khai, Phường Vĩnh Tuy, Thành phố Hà Nội, Việt Nam",
        "phone": "024 3974 3556",
    },
    {
        "id": "fac-vinmec-smart-city",
        "facility_code": "FAC-VINMEC-SC",
        "name": "Bệnh viện Đa khoa Quốc tế Vinmec Smart City",
        "facility_type": "HOSPITAL",
        "address": "Số 2A, đường Tây Mỗ, phường Tây Mỗ, thành phố Hà Nội",
        "phone": "0243 2085 678",
    },
    {
        "id": "fac-vinmec-central-park",
        "facility_code": "FAC-VINMEC-CP",
        "name": "Bệnh viện Đa khoa Quốc tế Vinmec Central Park",
        "facility_type": "HOSPITAL",
        "address": "720A Điện Biên Phủ, Phường Thạnh Mỹ Tây, TP. Hồ Chí Minh",
        "phone": "0283 6221 166",
    },
    {
        "id": "fac-vinmec-ha-long",
        "facility_code": "FAC-VINMEC-HL",
        "name": "Bệnh viện Đa khoa Quốc tế Vinmec Hạ Long",
        "facility_type": "HOSPITAL",
        "address": "Số 10A đường Lê Thánh Tông, Phường Hồng Gai, thành phố Quảng Ninh, Việt Nam",
        "phone": "0203 3828 188",
    },
    {
        "id": "fac-vinmec-hai-phong",
        "facility_code": "FAC-VINMEC-HP",
        "name": "Bệnh viện Đa khoa Quốc tế Vinmec Hải Phòng",
        "facility_type": "HOSPITAL",
        "address": "Đường Bùi Viện, Phường An Biên, Thành phố Hải Phòng, Việt Nam",
        "phone": "0225 7309 888",
    },
    {
        "id": "fac-vinmec-nha-trang",
        "facility_code": "FAC-VINMEC-NT",
        "name": "Bệnh viện Đa khoa Quốc tế Vinmec Nha Trang",
        "facility_type": "HOSPITAL",
        "address": "Đường Trần Phú, Tổ dân phố 1 Tây Sơn, Phường Nha Trang, tỉnh Khánh Hòa, Việt Nam",
        "phone": "0258 3900 168",
    },
    {
        "id": "fac-vinmec-phu-quoc",
        "facility_code": "FAC-VINMEC-PQ",
        "name": "Bệnh viện Đa khoa Quốc tế Vinmec Phú Quốc",
        "facility_type": "HOSPITAL",
        "address": "Khu Bãi Dài, Đặc khu Phú Quốc, tỉnh An Giang, Việt Nam",
        "phone": "0297 3985 588",
    },
    {
        "id": "fac-vinmec-da-nang",
        "facility_code": "FAC-VINMEC-DN",
        "name": "Bệnh viện Đa khoa Quốc tế Vinmec Đà Nẵng",
        "facility_type": "HOSPITAL",
        "address": "Đường 30 tháng 4, Khu dân cư số 4, phường Hòa Cường, Thành phố Đà Nẵng",
        "phone": "0236 3711 111",
    },
    {
        "id": "fac-vinmec-can-tho",
        "facility_code": "FAC-VINMEC-CT",
        "name": "Bệnh viện Đa khoa Quốc tế Vinmec Cần Thơ",
        "facility_type": "HOSPITAL",
        "address": "Số 150A Đường 3/2, Phường Ninh Kiều, TP.Cần Thơ, Việt Nam",
        "phone": "0292 3683 003",
    },
    {
        "id": "fac-vinmec-ocean-park-2",
        "facility_code": "FAC-VINMEC-OP2",
        "name": "Bệnh viện Đa khoa Quốc tế Vinmec Ocean Park 2",
        "facility_type": "HOSPITAL",
        "address": "Khu đô thị Vinhomes Ocean Park 2, xã Nghĩa Trụ, tỉnh Hưng Yên",
        "phone": "024 3975 1800",
    },
    {
        "id": "fac-vinmec-riverside",
        "facility_code": "FAC-VINMEC-RS",
        "name": "Bệnh viện Đa khoa Quốc tế Vinmec Riverside",
        "facility_type": "HOSPITAL",
        "address": "Lô đất H1-YT, Đường Trần Danh Tuyên, Phường Phúc Lợi, Hà Nội",
        "phone": "02439756888",
    },
    {
        "id": "fac-vinmec-tuyen-quang",
        "facility_code": "FAC-VINMEC-TQ",
        "name": "Bệnh viện Đa khoa Quốc tế Vinmec Tuyên Quang",
        "facility_type": "HOSPITAL",
        "address": "Lô đất ký hiệu YT, Khu vui chơi giải trí nghỉ dưỡng công cộng thuộc Khu du lịch suối khoáng Mỹ Lâm, Phường Mỹ Lâm, Tỉnh Tuyên Quang, Việt Nam.",
        "phone": "0207 3800868",
    },
    {
        "id": "fac-vinmec-duong-dong",
        "facility_code": "FAC-VINMEC-DD",
        "name": "Phòng khám Đa khoa Vinmec Dương Đông (Phú Quốc)",
        "facility_type": "CLINIC",
        "address": "Số 114 Đường Nguyễn Trung Trực, Khu Phố 4, Đặc khu Phú Quốc, tỉnh An Giang",
        "phone": "0297 3985 588",
    },
    {
        "id": "fac-vinmec-times-city-clinic",
        "facility_code": "FAC-VINMEC-TC-PK",
        "name": "Phòng khám Đa khoa Quốc tế Vinmec Times City",
        "facility_type": "CLINIC",
        "address": "Số 458 Minh Khai, P. Vĩnh Tuy, Hà Nội",
        "phone": "024 3974 3556",
    },
    {
        "id": "fac-vinmec-ocean-park",
        "facility_code": "FAC-VINMEC-OP",
        "name": "Phòng khám Đa khoa Quốc tế Vinmec Ocean Park",
        "facility_type": "CLINIC",
        "address": "Tầng 1, Tòa nhà Hải Âu, KDT Vinhomes Ocean Park, Xã Gia Lâm, thành phố Hà Nội, Việt Nam",
        "phone": "02439751800",
    },
    {
        "id": "fac-vinmec-royal-city",
        "facility_code": "FAC-VINMEC-RC",
        "name": "Phòng khám Đa khoa Vinmec Royal City",
        "facility_type": "CLINIC",
        "address": "72A Đ. Nguyễn Trãi, Khu đô thị Royal City, phường Thượng Đình, Hà Nội",
        "phone": "024 3975 6887",
    },
    {
        "id": "fac-vinmec-grand-park",
        "facility_code": "FAC-VINMEC-GP",
        "name": "Phòng khám Đa khoa Quốc tế Vinmec Grand Park",
        "facility_type": "CLINIC",
        "address": "L2-15, tầng L2, Trung tâm Thương mại Vincom, Tòa nhà Vincom Mega Mall Grand Park thuộc Khu dân cư và công viên Phước Thiện, Số 8 đường Phước Thiện, Khu phố Phước Thiện, Phường Long Bình, thành phố Hồ Chí Minh, Việt Nam",
        "phone": "02836221166",
    },
    {
        "id": "fac-vinmec-royal-island",
        "facility_code": "FAC-VINMEC-RI",
        "name": "Phòng khám Đa khoa Quốc tế Vinmec Royal Island",
        "facility_type": "CLINIC",
        "address": "Tầng 2, Lô 2-13, TTTM Vincom Mega Mall Royal Island, Đảo Vũ Yên, Thuỷ Nguyên, Hải Phòng",
        "phone": "0225 7309 888",
    },
)


class PatientModel(Base):
    """Facility-scoped clinical patient record."""

    __tablename__ = "benh_nhan"
    __table_args__ = (
        UniqueConstraint("benh_nhan_id", "co_so_y_te_id", name="uq_benh_nhan_id_co_so_y_te_id"),
        CheckConstraint("kich_hoat IN (0, 1)", name="ck_benh_nhan_kich_hoat"),
        CheckConstraint("typeof(phien_ban) = 'integer' AND phien_ban >= 1", name="ck_benh_nhan_phien_ban").ddl_if(
            dialect="sqlite"
        ),
        CheckConstraint(
            "ngay_sinh IS NULL OR (date(ngay_sinh, '+0 days') IS NOT NULL "
            "AND date(ngay_sinh, '+0 days') = ngay_sinh)",
            name="ck_benh_nhan_ngay_sinh_duong_lich",
        ).ddl_if(dialect="sqlite"),
        UniqueConstraint("co_so_y_te_id", "ma_bam_cccd_hmac", name="uq_benh_nhan_co_so_cccd"),
    )

    id = Column("benh_nhan_id", String(36), primary_key=True)
    patient_id = synonym("id")
    co_so_y_te_id = Column(String(36), ForeignKey("co_so_y_te.co_so_y_te_id"), nullable=False, index=True)
    facility_id = synonym("co_so_y_te_id")
    ma_benh_nhan = Column(String(32), unique=True, nullable=True)
    patient_code = synonym("ma_benh_nhan")
    ten_hien_thi = Column(String(120), nullable=True)
    display_name = synonym("ten_hien_thi")
    ngay_sinh = Column(String(10), nullable=True)
    birth_date = synonym("ngay_sinh")
    so_dien_thoai = Column(String(13), nullable=True)
    phone = synonym("so_dien_thoai")
    gioi_tinh = Column(String(10), nullable=True)
    gender = synonym("gioi_tinh")
    ma_bam_cccd_hmac = Column(String(64), nullable=True)
    national_id_hmac = synonym("ma_bam_cccd_hmac")
    nguoi_tiep_nhan_id = Column(String(36), ForeignKey("nguoi_dung.nguoi_dung_id"), nullable=True)
    received_by_user_id = synonym("nguoi_tiep_nhan_id")
    received_by_id = synonym("nguoi_tiep_nhan_id")
    phien_ban = Column(Integer, default=1, server_default="1", nullable=False)
    version = synonym("phien_ban")
    kich_hoat = Column(Boolean, default=True, server_default=text("1"), nullable=False)
    is_active = synonym("kich_hoat")
    tao_luc = Column(DateTime, default=lambda: datetime.now(UTC), nullable=True)
    created_at = synonym("tao_luc")
    cap_nhat_luc = Column(DateTime, default=lambda: datetime.now(UTC), onupdate=lambda: datetime.now(UTC), nullable=True)
    updated_at = synonym("cap_nhat_luc")

    @hybrid_property
    def birth_year(self) -> int | None:
        if self.birth_date and len(self.birth_date) >= 4 and self.birth_date[:4].isdigit():
            return int(self.birth_date[:4])
        return None

    @birth_year.inplace.expression
    @classmethod
    def _birth_year_expression(cls):
        return sa_case(
            (cls.birth_date.is_not(None), cast(func.substr(cls.birth_date, 1, 4), Integer)),
            else_=None,
        )

    visits = relationship(
        "VisitModel", back_populates="patient", passive_deletes="all",
        primaryjoin="and_(PatientModel.id == foreign(VisitModel.benh_nhan_id), "
        "PatientModel.co_so_y_te_id == VisitModel.co_so_y_te_id)",
    )
    studies = synonym("visits")


class VisitAge(TypeDecorator):
    """Store whole years and preserve the existing string API representation."""

    impl = Integer
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if isinstance(value, str):
            value = value.strip()
            if not value:
                return None
            years = value.removesuffix(" tuổi")
            if years.isascii() and years.isdecimal():
                return int(years)
        return value

    def process_result_value(self, value, dialect):
        return None if value is None else str(value)


class VisitModel(Base):
    __tablename__ = "ca_kham"
    __table_args__ = (
        ForeignKeyConstraint(
            ("benh_nhan_id", "co_so_y_te_id"), ("benh_nhan.benh_nhan_id", "benh_nhan.co_so_y_te_id"),
            name="fk_ca_kham_benh_nhan_co_so",
        ),
        CheckConstraint("la_ca_demo IN (0, 1)", name="ck_ca_kham_la_ca_mo_phong"),
        Index("uq_ca_kham_ma_bam_khoa_luy_thua", "ma_bam_khoa_luy_thua", unique=True),
        Index("uq_ca_kham_ma_ca_kham", "ma_ca_kham", unique=True),
        Index("ix_ca_kham_co_so_trang_thai_tao", "co_so_y_te_id", "trang_thai_kham", "tao_luc"),
        Index("ix_ca_kham_co_so_bac_si_trang_thai", "co_so_y_te_id", "bac_si_phu_trach_id", "trang_thai_kham"),
        CheckConstraint(
            f"trang_thai_kham IS NOT NULL AND trang_thai_kham IN ({_SQL_TRANG_THAI_CA_CHUP})",
            name="ck_ca_kham_trang_thai_kham",
        ),
        CheckConstraint(
            f"trang_thai_bao_cao IS NOT NULL AND trang_thai_bao_cao IN ({_SQL_TRANG_THAI_BAO_CAO})",
            name="ck_ca_kham_trang_thai_bao_cao",
        ),
        CheckConstraint(
            f"ben_buong_trung IS NOT NULL AND ben_buong_trung IN ({_SQL_BEN_BUONG_TRUNG_CA_CHUP})",
            name="ck_ca_kham_ben_buong_trung",
        ),
        CheckConstraint(
            f"trang_thai_doi_ben IS NOT NULL AND trang_thai_doi_ben IN ({_SQL_TRANG_THAI_DOI_BEN})",
            name="ck_ca_kham_trang_thai_doi_ben",
        ),
        CheckConstraint(
            "typeof(phien_ban_danh_gia) = 'integer' AND phien_ban_danh_gia >= 0",
            name="ck_ca_kham_phien_ban_danh_gia",
        ).ddl_if(dialect="sqlite"),
        CheckConstraint(
            "(substr(ngay_kham, 1, 10) BETWEEN '0001-01-01' AND '9999-12-31' "
            "AND date(substr(ngay_kham, 1, 10), '+0 days') IS substr(ngay_kham, 1, 10)) "
            "AND (length(ngay_kham) = 10 OR (length(ngay_kham) = 16 AND substr(ngay_kham, 11, 1) = ' ' "
            "AND substr(ngay_kham, 12, 5) GLOB '[0-2][0-9]:[0-5][0-9]' AND substr(ngay_kham, 12, 2) < '24'))",
            name="ck_ca_kham_ngay_kham_duong_lich",
        ).ddl_if(dialect="sqlite"),
    )

    id = Column("ca_kham_id", String(36), primary_key=True)
    visit_id = synonym("id")
    study_id = synonym("id")
    benh_nhan_id = Column(String(36), nullable=True, index=True)
    patient_id = synonym("benh_nhan_id")
    tuoi_benh_nhan = Column(VisitAge(), nullable=True)
    patient_age = synonym("tuoi_benh_nhan")
    tinh_trang_man_kinh = Column(String(10), nullable=True)
    menopausal_status = synonym("tinh_trang_man_kinh")
    ma_ca_kham = Column(String(6), nullable=True)
    visit_no = synonym("ma_ca_kham")
    la_ca_demo = Column(Boolean, nullable=False, default=False, server_default=text("0"))
    is_demo = synonym("la_ca_demo")
    ma_bam_khoa_luy_thua = Column(String(64), nullable=True)
    idempotency_key_digest = synonym("ma_bam_khoa_luy_thua")
    ma_bam_yeu_cau_luy_thua = Column(String(64), nullable=True)
    idempotency_request_digest = synonym("ma_bam_yeu_cau_luy_thua")
    ngay_kham = Column(String(20), nullable=False)
    visit_date = synonym("ngay_kham")
    study_date = synonym("ngay_kham")
    trang_thai_kham = Column(String(30), default=ExamStatus.WAITING, server_default="WAITING", nullable=False)
    exam_status = synonym("trang_thai_kham")
    trang_thai_bao_cao = Column(String(30), default="PENDING", server_default="PENDING", nullable=False)
    report_status = synonym("trang_thai_bao_cao")
    status = synonym("trang_thai_bao_cao")  # Compatibility for existing report-workflow ORM callers.
    loai_dau_do = Column(String(50), nullable=True)
    probe_type = synonym("loai_dau_do")
    ben_buong_trung = Column(String(10), default="UNKNOWN", nullable=False)
    ovary_side = synonym("ben_buong_trung")
    trang_thai_doi_ben = Column(String(30), default="UNKNOWN", nullable=False)
    contralateral_status = synonym("trang_thai_doi_ben")
    chi_dinh_lam_sang = Column(Text, nullable=True)
    clinical_indication = synonym("chi_dinh_lam_sang")
    phien_ban_danh_gia = Column(Integer, default=0, nullable=False)
    review_revision = synonym("phien_ban_danh_gia")
    cap_nhat_luc = Column(DateTime, nullable=True)
    updated_at = synonym("cap_nhat_luc")
    visit_updated_at = synonym("cap_nhat_luc")
    co_so_y_te_id = Column(String(36), ForeignKey("co_so_y_te.co_so_y_te_id"), nullable=False)
    facility_id = synonym("co_so_y_te_id")
    bac_si_phu_trach_id = Column(String(36), ForeignKey("nguoi_dung.nguoi_dung_id"), nullable=True)
    assignee_user_id = synonym("bac_si_phu_trach_id")
    assignee_id = synonym("bac_si_phu_trach_id")
    tao_luc = Column(DateTime, default=lambda: datetime.now(UTC), server_default=func.current_timestamp(), nullable=False)
    created_at = synonym("tao_luc")

    patient = relationship(
        "PatientModel", back_populates="visits",
        primaryjoin="and_(PatientModel.id == foreign(VisitModel.benh_nhan_id), "
        "PatientModel.co_so_y_te_id == VisitModel.co_so_y_te_id)",
    )
    facility = relationship("FacilityModel")
    images = relationship("ImageModel", back_populates="visit", passive_deletes="all")



    @validates("ngay_kham")
    def _coerce_visit_date(self, _key: str, value: Any) -> Any:
        if isinstance(value, date):
            return value.strftime("%Y-%m-%d")
        return value


StudyModel = VisitModel


class VisitNumberSequenceModel(Base):
    __tablename__ = "bo_dem_ca_kham"
    __table_args__ = (
        CheckConstraint("bo_dem_ca_kham_id = 1", name="ck_bo_dem_ca_kham_don_ban_ghi"),
        CheckConstraint(
            "gia_tri_tiep_theo BETWEEN 1 AND 1000000",
            name="ck_bo_dem_ca_kham_pham_vi",
        ),
    )

    id = Column("bo_dem_ca_kham_id", Integer, primary_key=True)
    visit_number_sequence_id = synonym("id")
    gia_tri_tiep_theo = Column(Integer, nullable=False)
    next_value = synonym("gia_tri_tiep_theo")


class VisitNumberCapacityExceeded(RuntimeError):
    """Raised after all six-digit Visit No values have been issued."""


def _allocate_visit_no_from_connection(connection) -> str:
    insp = sa_inspect(connection)
    seq_tbl = "bo_dem_ca_kham" if insp.has_table("bo_dem_ca_kham") else "visit_number_sequences"
    case_tbl = "ca_kham" if insp.has_table("ca_kham") else "visits"

    cols = {c["name"] for c in insp.get_columns(seq_tbl)}
    pk_col = next(
        (name for name in ("bo_dem_ca_kham_id", "id", "visit_number_sequence_id") if name in cols),
        "bo_dem_ca_kham_id",
    )
    val_col = "gia_tri_tiep_theo" if "gia_tri_tiep_theo" in cols else "next_value"

    case_cols = {c["name"] for c in insp.get_columns(case_tbl)}
    no_col = "ma_ca_kham" if "ma_ca_kham" in case_cols else "visit_no"

    sequence = connection.execute(
        text(f"SELECT {val_col} FROM {seq_tbl} WHERE {pk_col} = 1")
    ).scalar_one_or_none()
    if sequence is None:
        current_max = connection.execute(
            text(f"SELECT COALESCE(MAX(CAST({no_col} AS INTEGER)), 0) FROM {case_tbl}")
        ).scalar_one()
        connection.execute(
            text(
                f"INSERT INTO {seq_tbl} ({pk_col}, {val_col}) VALUES (1, :next_value) "
                f"ON CONFLICT ({pk_col}) DO NOTHING"
            ),
            {"next_value": int(current_max or 0) + 1},
        )

    issued = connection.execute(
        text(
            f"UPDATE {seq_tbl} "
            f"SET {val_col} = {val_col} + 1 "
            f"WHERE {pk_col} = 1 AND {val_col} <= 999999 "
            f"RETURNING {val_col} - 1"
        )
    ).scalar_one_or_none()
    if issued is None:
        raise VisitNumberCapacityExceeded("The six-digit Visit No range has been exhausted.")
    return f"{int(issued):06d}"


@event.listens_for(VisitModel, "before_insert")
def _assign_server_visit_no(_mapper, connection, target) -> None:
    if target.visit_no is not None:
        raise ValueError("Visit No is generated by the server and cannot be supplied by callers.")
    target.visit_no = _allocate_visit_no_from_connection(connection)


class CaseLeaseModel(Base):
    __tablename__ = "khoa_ca_kham"

    id = Column("ca_kham_id", String(36), ForeignKey("ca_kham.ca_kham_id", ondelete="CASCADE"), primary_key=True)
    visit_id = synonym("id")
    study_id = synonym("id")
    nguoi_so_huu_id = Column(String(36), ForeignKey("nguoi_dung.nguoi_dung_id", ondelete="CASCADE"), nullable=False)
    owner_user_id = synonym("nguoi_so_huu_id")
    the_id = Column(String(128), nullable=False)
    tab_id = synonym("the_id")
    phien_trang_id = Column(String(128), nullable=False)
    page_instance_id = synonym("phien_trang_id")
    ma_bam_token = Column(String(64), nullable=False, unique=True)
    token_hash = synonym("ma_bam_token")
    khoa_luc = Column(DateTime, nullable=False)
    acquired_at = synonym("khoa_luc")
    het_han_luc = Column(DateTime, nullable=False, index=True)
    expires_at = synonym("het_han_luc")


class ImageModel(Base):
    __tablename__ = "hinh_anh"
    __table_args__ = (
        CheckConstraint(
            "ben_ton_thuong IS NULL OR ben_ton_thuong IN ('R', 'L')",
            name="ck_hinh_anh_ben_ton_thuong",
        ),
        CheckConstraint(
            "trang_thai_chat_luong IN ('PENDING_REVIEW', 'ACCEPTED', 'NEEDS_REUPLOAD', 'REJECTED')",
            name="ck_hinh_anh_trang_thai_chat_luong",
        ),
        CheckConstraint(
            "(chieu_rong IS NULL OR (typeof(chieu_rong) = 'integer' AND chieu_rong >= 1)) "
            "AND (chieu_cao IS NULL OR (typeof(chieu_cao) = 'integer' AND chieu_cao >= 1))",
            name="ck_hinh_anh_kich_thuoc",
        ).ddl_if(dialect="sqlite"),
        CheckConstraint(
            "nguon_hieu_chuan IS NULL OR upper(nguon_hieu_chuan) IN ('NONE', 'UNKNOWN', 'MANUAL', 'MANUAL_CALIPER', 'DICOM', 'ESTIMATED', 'OCR_DEVICE')",
            name="ck_hinh_anh_nguon_hieu_chuan",
        ).ddl_if(dialect="sqlite"),
        UniqueConstraint("ca_kham_id", "ma_bam_noi_dung_sha256", name="uq_hinh_anh_ca_kham_noi_dung_sha256"),
        Index("uq_hinh_anh_ma_bam_khoa_tai_len", "ma_bam_khoa_tai_len", unique=True),
        Index(
            "uq_hinh_anh_anh_thay_the",
            "anh_thay_the_id",
            unique=True,
            sqlite_where=text("anh_thay_the_id IS NOT NULL"),
            postgresql_where=text("anh_thay_the_id IS NOT NULL"),
        ),
        Index("ix_hinh_anh_ca_kham_id", "ca_kham_id"),
    )

    id = Column("hinh_anh_id", String(36), primary_key=True)
    image_id = synonym("id")
    ca_kham_id = Column(String(36), ForeignKey("ca_kham.ca_kham_id"), nullable=False)
    visit_id = synonym("ca_kham_id")
    study_id = synonym("ca_kham_id")
    ten_tep = Column(String(255), nullable=False)
    filename = synonym("ten_tep")
    ben_ton_thuong = Column(String(1), nullable=True)  # R/L; null for legacy single-image studies
    laterality = synonym("ben_ton_thuong")
    duong_dan_goc = Column(String(500), nullable=False)
    raw_path = synonym("duong_dan_goc")
    ma_bam_noi_dung_sha256 = Column(String(64), nullable=True)
    source_content_sha256 = synonym("ma_bam_noi_dung_sha256")
    ma_bam_khoa_tai_len = Column(String(64), nullable=True)
    upload_idempotency_key_digest = synonym("ma_bam_khoa_tai_len")
    ma_bam_yeu_cau_tai_len = Column(String(64), nullable=True)
    upload_idempotency_request_digest = synonym("ma_bam_yeu_cau_tai_len")
    trang_thai_chat_luong = Column(
        String(24),
        nullable=False,
        default="PENDING_REVIEW",
        server_default=text("'PENDING_REVIEW'"),
    )
    quality_status = synonym("trang_thai_chat_luong")
    ly_do_chat_luong = Column(String(240), nullable=True)
    quality_reason = synonym("ly_do_chat_luong")
    anh_thay_the_id = Column(String(36), ForeignKey("hinh_anh.hinh_anh_id"), nullable=True)
    replaces_image_id = synonym("anh_thay_the_id")
    chieu_rong = Column(Integer, default=512)
    width = synonym("chieu_rong")
    chieu_cao = Column(Integer, default=512)
    height = synonym("chieu_cao")
    khoang_cach_pixel_mm = Column(Float, nullable=True)
    pixel_spacing_mm = synonym("khoang_cach_pixel_mm")
    nguon_hieu_chuan = Column(String(16), nullable=True)
    calibration_source = synonym("nguon_hieu_chuan")
    tao_luc = Column(DateTime, default=lambda: datetime.now(UTC), server_default=func.current_timestamp(), nullable=False)
    created_at = synonym("tao_luc")

    visit = relationship("VisitModel", back_populates="images")
    study = synonym("visit")
    predictions = relationship("PredictionModel", back_populates="image", passive_deletes="all")
    reviews = relationship("ReviewModel", back_populates="image", passive_deletes="all")



class PendingFileDeletionModel(Base):
    """Durable retry record for uploaded files whose case was deleted."""

    __tablename__ = "hang_doi_xoa_tep"

    id = Column("hang_doi_xoa_tep_id", String(36), primary_key=True)
    pending_file_deletion_id = synonym("id")
    duong_dan_tuong_doi = Column(String(500), nullable=False, index=True)
    relative_path = synonym("duong_dan_tuong_doi")
    tao_luc = Column(DateTime, default=lambda: datetime.now(UTC), nullable=False)
    created_at = synonym("tao_luc")


class PredictionModel(Base):
    __tablename__ = "ket_qua_ai"
    __table_args__ = (
        UniqueConstraint("ket_qua_ai_id", "hinh_anh_id", name="uq_ket_qua_ai_hinh_anh"),
        Index("uq_ket_qua_ai_ma_bam_khoa_luy_thua", "ma_bam_khoa_luy_thua", unique=True),
        Index("ix_ket_qua_ai_hinh_anh_tao", "hinh_anh_id", "tao_luc"),
        CheckConstraint(
            "thoi_gian_suy_luan_ms IS NULL OR (typeof(thoi_gian_suy_luan_ms) = 'integer' AND thoi_gian_suy_luan_ms >= 0)",
            name="ck_ket_qua_ai_thoi_gian_suy_luan",
        ).ddl_if(dialect="sqlite"),
        CheckConstraint(
            "(diem_tin_cay IS NULL OR (typeof(diem_tin_cay) IN ('integer', 'real') "
            "AND diem_tin_cay >= 0 AND diem_tin_cay <= 1)) "
            "AND (diem_chat_luong_iqa IS NULL OR (typeof(diem_chat_luong_iqa) IN ('integer', 'real') "
            "AND diem_chat_luong_iqa >= 0 AND diem_chat_luong_iqa <= 1))",
            name="ck_ket_qua_ai_diem_so",
        ).ddl_if(dialect="sqlite"),
    )

    id = Column("ket_qua_ai_id", String(36), primary_key=True)
    prediction_id = synonym("id")
    hinh_anh_id = Column(String(36), ForeignKey("hinh_anh.hinh_anh_id"), nullable=False)
    image_id = synonym("hinh_anh_id")
    phien_ban_mo_hinh = Column(String(100), nullable=True)
    model_version = synonym("phien_ban_mo_hinh")
    thoi_gian_suy_luan_ms = Column(Integer, nullable=True)
    inference_time_ms = synonym("thoi_gian_suy_luan_ms")
    diem_tin_cay = Column(Float, nullable=True)
    confidence_score = synonym("diem_tin_cay")
    diem_chat_luong_iqa = Column(Float, nullable=True)
    iqa_score = synonym("diem_chat_luong_iqa")
    mat_na_rle_goc = Column(JSON, nullable=False)
    raw_mask_rle = synonym("mat_na_rle_goc")
    thong_so_do_dac_json = Column(JSON, nullable=False)
    measurements = synonym("thong_so_do_dac_json")
    nguon_goc_json = Column(JSON, nullable=True)
    provenance_json = synonym("nguon_goc_json")
    ma_bam_khoa_luy_thua = Column(String(64), nullable=True)
    idempotency_key_digest = synonym("ma_bam_khoa_luy_thua")
    ma_bam_yeu_cau_luy_thua = Column(String(64), nullable=True)
    idempotency_request_digest = synonym("ma_bam_yeu_cau_luy_thua")
    du_lieu_bo_sung_json = Column(JSON, nullable=True)
    response_extras_json = synonym("du_lieu_bo_sung_json")
    tao_luc = Column(DateTime, default=lambda: datetime.now(UTC))
    created_at = synonym("tao_luc")

    image = relationship("ImageModel", back_populates="predictions")


class ReviewModel(Base):
    __tablename__ = "danh_gia"
    __table_args__ = (
        CheckConstraint(
            "hanh_dong_bac_si IS NOT NULL AND hanh_dong_bac_si IN ('ACCEPTED_RAW', 'MODIFIED', 'REJECTED_ALL')",
            name="ck_danh_gia_hanh_dong_bac_si",
        ),
        ForeignKeyConstraint(
            ["ket_qua_ai_id", "hinh_anh_id"],
            ["ket_qua_ai.ket_qua_ai_id", "ket_qua_ai.hinh_anh_id"],
            name="fk_danh_gia_ket_qua_ai_hinh_anh",
        ),
        Index("ix_danh_gia_hinh_anh_tao", "hinh_anh_id", "tao_luc"),
        CheckConstraint(
            "(duong_kinh_lon_nhat_mm IS NULL OR (typeof(duong_kinh_lon_nhat_mm) IN ('integer', 'real') AND duong_kinh_lon_nhat_mm >= 0 "
            "AND duong_kinh_lon_nhat_mm <= 1.7976931348623157e308)) "
            "AND (duong_kinh_truc_giao_mm IS NULL OR (typeof(duong_kinh_truc_giao_mm) IN ('integer', 'real') AND duong_kinh_truc_giao_mm >= 0 "
            "AND duong_kinh_truc_giao_mm <= 1.7976931348623157e308)) "
            "AND (tong_dien_tich_cm2 IS NULL OR (typeof(tong_dien_tich_cm2) IN ('integer', 'real') AND tong_dien_tich_cm2 >= 0 "
            "AND tong_dien_tich_cm2 <= 1.7976931348623157e308))",
            name="ck_danh_gia_thong_so_do_dac",
        ).ddl_if(dialect="sqlite"),
        CheckConstraint(
            "thoi_gian_danh_gia_giay IS NULL OR (typeof(thoi_gian_danh_gia_giay) = 'integer' AND thoi_gian_danh_gia_giay >= 0)",
            name="ck_danh_gia_thoi_gian",
        ).ddl_if(dialect="sqlite"),
        CheckConstraint(
            "(nguoi_xac_nhan_ground_truth_id IS NOT NULL "
            "AND julianday(xac_nhan_ground_truth_luc) IS NOT NULL "
            "AND ma_bam_mat_na_ground_truth IS NOT NULL AND length(ma_bam_mat_na_ground_truth) = 64 "
            "AND ma_bam_mat_na_ground_truth NOT GLOB '*[^0-9a-f]*') OR "
            "(nguoi_xac_nhan_ground_truth_id IS NULL "
            "AND xac_nhan_ground_truth_luc IS NULL AND ma_bam_mat_na_ground_truth IS NULL)",
            name="ck_danh_gia_nhan_chuan",
        ).ddl_if(dialect="sqlite"),
    )

    id = Column("danh_gia_id", String(36), primary_key=True)
    review_id = synonym("id")
    hinh_anh_id = Column(String(36), ForeignKey("hinh_anh.hinh_anh_id"), nullable=False)
    image_id = synonym("hinh_anh_id")
    ket_qua_ai_id = Column(String(36), nullable=True)
    prediction_id = synonym("ket_qua_ai_id")
    bac_si_id = Column(String(36), ForeignKey("nguoi_dung.nguoi_dung_id"), nullable=True, index=True)
    doctor_user_id = synonym("bac_si_id")
    doctor_id = synonym("bac_si_id")
    hanh_dong_bac_si = Column(String(30), default="ACCEPTED_RAW", nullable=True)
    doctor_action = synonym("hanh_dong_bac_si")
    mat_na_rle_xac_nhan = Column(JSON, nullable=False)
    verified_mask_rle = synonym("mat_na_rle_xac_nhan")
    duong_kinh_lon_nhat_mm = Column(Float().evaluates_none(), nullable=True)
    max_diameter_mm = synonym("duong_kinh_lon_nhat_mm")
    duong_kinh_truc_giao_mm = Column(Float().evaluates_none(), nullable=True)
    ortho_diameter_mm = synonym("duong_kinh_truc_giao_mm")
    tong_dien_tich_cm2 = Column(Float().evaluates_none(), nullable=True)
    total_area_cm2 = synonym("tong_dien_tich_cm2")
    loai_ton_thuong = Column(String(100), default="UNSPECIFIED")
    lesion_type = synonym("loai_ton_thuong")
    ghi_chu_lam_sang = Column(Text, default="")
    clinical_notes = synonym("ghi_chu_lam_sang")
    thoi_gian_danh_gia_giay = Column(Integer, nullable=True, default=None)
    time_spent_seconds = synonym("thoi_gian_danh_gia_giay")
    phan_hoi_hitl_json = Column(JSON, nullable=True)
    hitl_feedback = synonym("phan_hoi_hitl_json")
    nguoi_xac_nhan_ground_truth_id = Column(
        String(36), ForeignKey("nguoi_dung.nguoi_dung_id"), nullable=True
    )
    ground_truth_confirmed_by_user_id = synonym("nguoi_xac_nhan_ground_truth_id")
    ground_truth_confirmed_by = synonym("nguoi_xac_nhan_ground_truth_id")
    xac_nhan_ground_truth_luc = Column(DateTime, nullable=True)
    ground_truth_confirmed_at = synonym("xac_nhan_ground_truth_luc")
    ma_bam_mat_na_ground_truth = Column(String(64), nullable=True)
    ground_truth_mask_sha256 = synonym("ma_bam_mat_na_ground_truth")
    tao_luc = Column(DateTime, default=lambda: datetime.now(UTC))
    created_at = synonym("tao_luc")

    image = relationship("ImageModel", back_populates="reviews")

    @hybrid_property
    def is_official_ground_truth(self) -> bool:
        return bool(
            self.ground_truth_confirmed_by is not None
            and self.ground_truth_confirmed_at is not None
            and self.ground_truth_mask_sha256 is not None
        )

    @is_official_ground_truth.inplace.setter
    def _is_official_ground_truth_setter(self, value: bool) -> None:
        if not value:
            self.ground_truth_confirmed_by = None
            self.ground_truth_confirmed_at = None
            self.ground_truth_mask_sha256 = None

    @is_official_ground_truth.inplace.expression
    @classmethod
    def _is_official_ground_truth_expression(cls):
        return and_(
            cls.ground_truth_confirmed_by.is_not(None),
            cls.ground_truth_confirmed_at.is_not(None),
            cls.ground_truth_mask_sha256.is_not(None),
        )



class AuditLogModel(Base):
    __tablename__ = "nhat_ky_kiem_toan"
    __table_args__ = (
        Index(
            "ix_nhat_ky_kiem_toan_lich_su_thuc_the",
            "ten_thuc_the",
            "thuc_the_id",
            "tao_luc",
            "nhat_ky_kiem_toan_id",
        ),
    )

    id = Column("nhat_ky_kiem_toan_id", Integer, primary_key=True, autoincrement=True)
    audit_log_id = synonym("id")
    ten_thuc_the = Column(String(50), nullable=False)
    entity_name = synonym("ten_thuc_the")
    thuc_the_id = Column(String(36), nullable=False)
    entity_id = synonym("thuc_the_id")
    loai_hanh_dong = Column(String(50), nullable=False)
    action_type = synonym("loai_hanh_dong")
    nguoi_thao_tac_id = Column(String(64), nullable=False)
    actor_id = synonym("nguoi_thao_tac_id")
    chi_tiet_json = Column(JSON, nullable=True)
    details = synonym("chi_tiet_json")
    tao_luc = Column(DateTime, default=lambda: datetime.now(UTC))
    created_at = synonym("tao_luc")
    timestamp = synonym("tao_luc")


class UserModel(Base):
    __tablename__ = "nguoi_dung"
    __table_args__ = (
        Index(
            "uq_nguoi_dung_email_thuong",
            func.lower(text("email")),
            unique=True,
            sqlite_where=text("email IS NOT NULL"),
        ),
        Index(
            "uq_nguoi_dung_dinh_danh_google",
            "dinh_danh_google_subject",
            unique=True,
            sqlite_where=text("dinh_danh_google_subject IS NOT NULL"),
            postgresql_where=text("dinh_danh_google_subject IS NOT NULL"),
        ),
        Index("ix_nguoi_dung_co_so_y_te_id", "co_so_y_te_id"),
        Index("ix_nguoi_dung_khoa_phong", "khoa_phong"),
        Index("ix_nguoi_dung_kich_hoat", "kich_hoat"),
        Index("ix_nguoi_dung_tao_luc", "tao_luc"),
        Index("ix_nguoi_dung_ho_va_ten", "ho_va_ten"),
        CheckConstraint(
            "typeof(kich_hoat) = 'integer' AND kich_hoat IN (0, 1) "
            "AND typeof(email_da_xac_thuc) = 'integer' AND email_da_xac_thuc IN (0, 1)",
            name="ck_nguoi_dung_truong_bat_tat",
        ).ddl_if(dialect="sqlite"),
        CheckConstraint("typeof(phien_ban_token) = 'integer' AND phien_ban_token >= 0", name="ck_nguoi_dung_phien_ban_token").ddl_if(
            dialect="sqlite"
        ),
    )

    id = Column("nguoi_dung_id", String(36), primary_key=True)
    user_id = synonym("id")
    email = Column(String(254), nullable=True)
    email_da_xac_thuc = Column(Boolean, default=False, server_default="0", nullable=False)
    email_verified = synonym("email_da_xac_thuc")
    dinh_danh_google_subject = Column(String(255), nullable=True)
    google_subject = synonym("dinh_danh_google_subject")
    ho_va_ten = Column(String(100), nullable=False)
    full_name = synonym("ho_va_ten")
    khoa_phong = Column(String(100), default="Khoa Chẩn đoán Hình ảnh & Sản Phụ khoa")
    department = synonym("khoa_phong")
    tieu_de = Column(String(50), default="")
    title = synonym("tieu_de")
    co_so_y_te_id = Column(String(36), ForeignKey("co_so_y_te.co_so_y_te_id"), nullable=True)
    facility_id = synonym("co_so_y_te_id")
    kich_hoat = Column(Boolean, default=True, nullable=False)
    is_active = synonym("kich_hoat")
    phien_ban_token = Column(Integer, default=1, nullable=False)
    token_version = synonym("phien_ban_token")
    tao_luc = Column(DateTime, default=lambda: datetime.now(UTC))
    created_at = synonym("tao_luc")

    facility = relationship("FacilityModel", back_populates="users")
    role_grants = relationship("UserRoleGrantModel", back_populates="user", cascade="all, delete-orphan")

    @property
    def roles(self) -> list[str]:
        return sorted({grant.role for grant in self.role_grants})

    # Authorization has one source of truth: user_role_grants. ``role`` and ``is_global_admin``
    # are projections of it. Assigning them only *requests* a grant: the before_commit hook below
    # inserts the missing user_role_grants row, so no second copy of authority is ever stored.
    def _granted_roles(self) -> set[str]:
        return {grant.role for grant in self.role_grants} | set(self.__dict__.get("_pending_role_grants", ()))

    def _request_grant(self, role: str) -> None:
        if role not in ("ADMIN", "DOCTOR"):
            raise ValueError(f"Unsupported role grant: {role!r}")
        self.__dict__.setdefault("_pending_role_grants", set()).add(role)

    @hybrid_property
    def role(self) -> str | None:
        """Primary display role: ADMIN outranks DOCTOR."""
        granted = self._granted_roles()
        return "ADMIN" if "ADMIN" in granted else "DOCTOR" if "DOCTOR" in granted else None

    @role.inplace.setter
    def _role_setter(self, value: str | None) -> None:
        if value is not None:
            self._request_grant(value)

    @role.inplace.expression
    @classmethod
    def _role_expression(cls):
        def granted(role):
            return (
                select(UserRoleGrantModel.id)
                .where(UserRoleGrantModel.user_id == cls.id, UserRoleGrantModel.role == role)
                .exists()
            )

        return sa_case((granted("ADMIN"), "ADMIN"), (granted("DOCTOR"), "DOCTOR"), else_=None)

    @hybrid_property
    def is_global_admin(self) -> bool:
        """The single ADMIN grant (enforced by uq_user_role_grants_admin) is the global administrator."""
        return "ADMIN" in self._granted_roles()

    @is_global_admin.inplace.setter
    def _is_global_admin_setter(self, value: bool) -> None:
        if value:
            self._request_grant("ADMIN")
        elif "ADMIN" in self._granted_roles():
            raise ValueError("Revoke the ADMIN grant explicitly; is_global_admin is derived from it.")

    @is_global_admin.inplace.expression
    @classmethod
    def _is_global_admin_expression(cls):
        return (
            select(UserRoleGrantModel.id)
            .where(UserRoleGrantModel.user_id == cls.id, UserRoleGrantModel.role == "ADMIN")
            .exists()
        )

    @property
    def hospital(self) -> str | None:
        """Workplace name, derived from the facility instead of a second copy on the user row."""
        return self.facility.name if self.facility is not None else None

    @property
    def google_linked(self) -> bool:
        return bool(self.google_subject)

    @hybrid_property
    def username(self) -> str | None:
        return self.email or self.id

    @username.inplace.setter
    def _username_setter(self, value: str | None) -> None:
        if value and not self.email:
            self.email = f"{value}@example.test" if "@" not in value else value

    @username.inplace.expression
    @classmethod
    def _username_expression(cls):
        return func.coalesce(cls.email, cls.id)

    @property
    def password_hash(self) -> str | None:
        return None

    @password_hash.setter
    def password_hash(self, value: str | None) -> None:
        pass

    @property
    def must_change_password(self) -> bool:
        return False

    @must_change_password.setter
    def must_change_password(self, value: bool) -> None:
        pass



class UserRoleGrantModel(Base):
    __tablename__ = "phan_quyen_nguoi_dung"
    __table_args__ = (
        UniqueConstraint("nguoi_dung_id", "vai_tro", name="uq_phan_quyen_nguoi_dung_vai_tro"),
        CheckConstraint("vai_tro IN ('ADMIN', 'DOCTOR')", name="ck_phan_quyen_nguoi_dung_vai_tro"),
        Index(
            "uq_phan_quyen_nguoi_dung_admin",
            "vai_tro",
            unique=True,
            sqlite_where=text("vai_tro = 'ADMIN'"),
            postgresql_where=text("vai_tro = 'ADMIN'"),
        ),
    )

    id = Column("phan_quyen_nguoi_dung_id", String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_role_grant_id = synonym("id")
    nguoi_dung_id = Column(String(36), ForeignKey("nguoi_dung.nguoi_dung_id", ondelete="CASCADE"), nullable=False)
    user_id = synonym("nguoi_dung_id")
    vai_tro = Column(String(20), nullable=False)
    role = synonym("vai_tro")
    tao_luc = Column(DateTime, nullable=False, default=lambda: datetime.now(UTC))
    created_at = synonym("tao_luc")

    user = relationship("UserModel", back_populates="role_grants")


def _collect_requested_role_grants(session) -> dict[str, set[str]]:
    """Move role requests off user instances into session.info (instances may be GC'd after flush)."""
    pending = session.info.setdefault("pending_role_grants", {})
    for user in list(session.new) + list(session.identity_map.values()):
        if isinstance(user, UserModel) and user.__dict__.get("_pending_role_grants"):
            if user.id is None:
                raise ValueError("A user needs an id before roles can be granted.")
            pending.setdefault(user.id, set()).update(user.__dict__.pop("_pending_role_grants"))
    return pending


@event.listens_for(Session, "before_flush")
def _hold_requested_role_grants(session, flush_context, instances) -> None:
    _collect_requested_role_grants(session)


@event.listens_for(Session, "before_commit")
def _materialize_requested_role_grants(session) -> None:
    """Turn role requests made through UserModel.role / is_global_admin into grant rows, once.

    Runs at commit so that grants written explicitly in the same transaction win (no duplicates).
    """
    pending = _collect_requested_role_grants(session)
    if not pending:
        return
    session.flush()
    for user_id, requested in sorted(session.info.pop("pending_role_grants", {}).items()):
        existing = {
            role for (role,) in session.query(UserRoleGrantModel.role).filter(UserRoleGrantModel.user_id == user_id)
        }
        for role in sorted(requested - existing):
            session.add(UserRoleGrantModel(user_id=user_id, role=role))
    session.flush()
    for obj in list(session.identity_map.values()):
        if isinstance(obj, UserModel):
            session.expire(obj, ["role_grants"])


@event.listens_for(Session, "after_rollback")
def _drop_requested_role_grants(session) -> None:
    session.info.pop("pending_role_grants", None)


class PendingGoogleIdentityLinkModel(Base):
    __tablename__ = "yeu_cau_lien_ket_google"
    __table_args__ = (
        UniqueConstraint("dinh_danh_google_subject", name="uq_yeu_cau_lien_ket_google_dinh_danh_google"),
        Index("ix_yeu_cau_lien_ket_google_nguoi_dung_trang_thai", "nguoi_dung_id", "trang_thai"),
    )

    id = Column("yeu_cau_lien_ket_google_id", String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    pending_google_identity_link_id = synonym("id")
    nguoi_dung_id = Column(String(36), ForeignKey("nguoi_dung.nguoi_dung_id", ondelete="CASCADE"), nullable=False)
    user_id = synonym("nguoi_dung_id")
    dinh_danh_google_subject = Column(String(255), nullable=False)
    google_subject = synonym("dinh_danh_google_subject")
    email = Column(String(254), nullable=False)
    trang_thai = Column(String(16), nullable=False, default="PENDING", server_default="PENDING")
    status = synonym("trang_thai")
    tao_luc = Column(DateTime, nullable=False, default=lambda: datetime.now(UTC))
    created_at = synonym("tao_luc")
    duyet_luc = Column(DateTime, nullable=True)
    reviewed_at = synonym("duyet_luc")
    nguoi_duyet_id = Column(String(36), ForeignKey("nguoi_dung.nguoi_dung_id"), nullable=True)
    reviewed_by_user_id = synonym("nguoi_duyet_id")

    user = relationship("UserModel", foreign_keys=[nguoi_dung_id])
    reviewed_by = relationship("UserModel", foreign_keys=[nguoi_duyet_id])


def _reconcile_image_exam_status(connection, study_ids=None):
    """Derive unfinished status from durable image rows in the same transaction."""
    inspector = sa_inspect(connection)
    table_name = StudyModel.__table__.name
    if not inspector.has_table(table_name):
        return
    img_tbl_name = "hinh_anh" if inspector.has_table("hinh_anh") else ("images" if inspector.has_table("images") else None)
    if not img_tbl_name:
        return
    img_cols = {c["name"] for c in inspector.get_columns(img_tbl_name)}
    image_fk_name = "ca_kham_id" if "ca_kham_id" in img_cols else ("visit_id" if "visit_id" in img_cols else ("study_id" if "study_id" in img_cols else None))
    if not image_fk_name:
        return
    image_pk_name = next((name for name in ("hinh_anh_id", "id", "image_id") if name in img_cols), "hinh_anh_id")
    visit_cols = {c["name"] for c in inspector.get_columns(table_name)}
    visit_pk_name = next((name for name in ("ca_kham_id", "id", "visit_id") if name in visit_cols), "ca_kham_id")
    status_col_name = "trang_thai_kham" if "trang_thai_kham" in visit_cols else "status"
    from sqlalchemy import column, table, case
    visits_tbl = table(table_name, column(visit_pk_name), column(status_col_name))
    visit_pk = getattr(visits_tbl.c, visit_pk_name)
    status_col = getattr(visits_tbl.c, status_col_name)
    images = table(img_tbl_name, column(image_pk_name), column(image_fk_name))
    image_fk = getattr(images.c, image_fk_name)
    image_pk = getattr(images.c, image_pk_name)
    has_images = select(image_pk).where(image_fk == visit_pk).exists()
    statement = visits_tbl.update().where(status_col != ExamStatus.COMPLETED).values(
        {status_col_name: case((has_images, ExamStatus.IN_PROGRESS), else_=ExamStatus.WAITING)}
    )
    if study_ids is not None:
        statement = statement.where(visit_pk.in_(study_ids))
    connection.execute(statement)


@event.listens_for(Session, "before_flush")
def _track_image_exam_status(session, flush_context, instances):
    ids = {item.study_id for item in session.new | session.dirty | session.deleted
           if isinstance(item, ImageModel) and item.study_id}
    ids.update(item.id for item in session.new | session.dirty
               if isinstance(item, StudyModel) and item.id)
    if ids:
        # Serialize image writers on the parent, including PostgreSQL deployments.
        pk_col = next(
            (
                StudyModel.__table__.c.get(name)
                for name in ("ca_kham_id", "id", "visit_id")
                if StudyModel.__table__.c.get(name) is not None
            ),
            None,
        )
        col_name = "cap_nhat_luc" if "cap_nhat_luc" in StudyModel.__table__.c else "updated_at"
        session.connection().execute(
            StudyModel.__table__.update().where(pk_col.in_(sorted(ids))).values(
                {col_name: getattr(StudyModel.__table__.c, col_name)}
            )
        )
        session.info.setdefault("image_status_studies", set()).update(ids)


@event.listens_for(Session, "after_flush_postexec")
def _sync_image_exam_status(session, flush_context):
    ids = session.info.pop("image_status_studies", set())
    if ids:
        _reconcile_image_exam_status(session.connection(), ids)
        for item in list(session.identity_map.values()):
            if isinstance(item, StudyModel) and item.id in ids:
                session.expire(item, ["trang_thai_kham"])


@event.listens_for(Session, "before_flush")
def _enrich_audit_actor_context(session, flush_context, instances) -> None:
    """Write trusted role and facility context into every new audit event."""
    for audit in (item for item in session.new if isinstance(item, AuditLogModel)):
        actor = session.get(UserModel, audit.actor_id)
        if actor is None:
            continue

        actor_roles = sorted(
            {
                role
                for (role,) in session.query(UserRoleGrantModel.role)
                .filter(UserRoleGrantModel.user_id == actor.id)
                .all()
            }
        )
        is_global = "ADMIN" in actor_roles
        details = dict(audit.details or {})
        details.update(
            {
                "actor_role_grants": actor_roles,
                "actor_is_global_admin": is_global,
                "actor_facility_context": "ALL" if is_global else actor.facility_id,
            }
        )
        audit.details = details


class RegionAssignmentBatchModel(Base):
    """Immutable clinician-confirmed geometric identities for one review."""

    __tablename__ = "dot_gan_vung"
    __table_args__ = (
        CheckConstraint(
            "typeof(phien_ban_danh_gia) = 'integer' AND phien_ban_danh_gia >= 0",
            name="ck_dot_gan_vung_phien_ban",
        ).ddl_if(dialect="sqlite"),
        CheckConstraint("json_valid(du_lieu_phan_hoi_json)", name="ck_dot_gan_vung_json").ddl_if(dialect="sqlite"),
    )

    id = Column("dot_gan_vung_id", String(36), primary_key=True)
    assignment_request_id = synonym("id")
    request_id = synonym("id")
    danh_gia_id = Column(String(36), ForeignKey("danh_gia.danh_gia_id"), nullable=False, index=True)
    review_id = synonym("danh_gia_id")
    nguoi_thao_tac_id = Column(String(36), ForeignKey("nguoi_dung.nguoi_dung_id"), nullable=False)
    actor_user_id = synonym("nguoi_thao_tac_id")
    actor_id = synonym("nguoi_thao_tac_id")
    ma_bam_yeu_cau = Column(String(64), nullable=False)
    request_hash = synonym("ma_bam_yeu_cau")
    phien_ban_danh_gia = Column(Integer, nullable=False)
    review_revision = synonym("phien_ban_danh_gia")
    du_lieu_phan_hoi_json = Column(JSON, nullable=False)
    response_json = synonym("du_lieu_phan_hoi_json")
    tao_luc = Column(DateTime, default=lambda: datetime.now(UTC), nullable=False)
    created_at = synonym("tao_luc")

    review = relationship("ReviewModel")

    # review_id -> image_id -> study_id: derived, never stored a second time.
    @hybrid_property
    def image_id(self):
        return self.review.image_id if self.review is not None else None

    @image_id.inplace.expression
    @classmethod
    def _image_id_expression(cls):
        return select(ReviewModel.image_id).where(ReviewModel.id == cls.review_id).scalar_subquery()

    @hybrid_property
    def study_id(self):
        return self.review.image.study_id if self.review is not None else None

    @study_id.inplace.expression
    @classmethod
    def _study_id_expression(cls):
        return (
            select(ImageModel.study_id)
            .join(ReviewModel, ReviewModel.image_id == ImageModel.id)
            .where(ReviewModel.id == cls.review_id)
            .scalar_subquery()
        )


class RegionCaliperEventModel(Base):
    """Immutable, image-source-coordinate caliper measurements for one confirmed region snapshot."""

    __tablename__ = "su_kien_do_vung"
    __table_args__ = (
        CheckConstraint("nhan IN ('D1', 'D2')", name="ck_su_kien_do_vung_nhan"),
        CheckConstraint("phien_ban_do >= 1", name="ck_su_kien_do_vung_phien_ban"),
        CheckConstraint(
            "nguon_hieu_chuan IN ('NONE', 'UNKNOWN', 'MANUAL', 'DICOM')",
            name="ck_su_kien_do_vung_nguon_hieu_chuan",
        ),
        CheckConstraint(
            "typeof(duong_kinh_pixel) IN ('integer', 'real') AND duong_kinh_pixel >= 0 AND duong_kinh_pixel <= 1.7976931348623157e308 "
            "AND (duong_kinh_mm IS NULL OR (typeof(duong_kinh_mm) IN ('integer', 'real') "
            "AND duong_kinh_mm >= 0 AND duong_kinh_mm <= 1.7976931348623157e308))",
            name="ck_su_kien_do_vung_duong_kinh",
        ).ddl_if(dialect="sqlite"),
        CheckConstraint(
            "(khoang_cach_pixel_mm IS NULL OR (typeof(khoang_cach_pixel_mm) IN ('integer', 'real') "
            "AND khoang_cach_pixel_mm > 0 AND khoang_cach_pixel_mm <= 1.7976931348623157e308))",
            name="ck_su_kien_do_vung_khoang_cach",
        ).ddl_if(dialect="sqlite"),
        CheckConstraint("json_valid(toa_do_diem_json)", name="ck_su_kien_do_vung_json").ddl_if(dialect="sqlite"),
        UniqueConstraint(
            "dot_gan_vung_id",
            "vung_id",
            "nhan",
            "phien_ban_do",
            name="uq_su_kien_do_vung_phien_ban",
        ),
        Index("ix_su_kien_do_vung_dot_gan_vung_id", "dot_gan_vung_id"),
        Index("ix_su_kien_do_vung_vung_id", "vung_id"),
        Index("ix_su_kien_do_vung_ma_bam_mat_na_sha256", "ma_bam_mat_na_sha256"),
    )

    id = Column("su_kien_do_vung_id", String(36), primary_key=True)
    caliper_request_id = synonym("id")
    request_id = synonym("id")
    dot_gan_vung_id = Column(
        String(36),
        ForeignKey("dot_gan_vung.dot_gan_vung_id"),
        nullable=False,
    )
    assignment_request_id = synonym("dot_gan_vung_id")
    vung_id = Column(String(36), nullable=False)
    region_id = synonym("vung_id")
    ma_bam_mat_na_sha256 = Column(String(64), nullable=False)
    mask_sha256 = synonym("ma_bam_mat_na_sha256")
    nhan = Column(String(2), nullable=False)
    label = synonym("nhan")
    phien_ban_do = Column(Integer, nullable=False)
    measurement_revision = synonym("phien_ban_do")
    toa_do_diem_json = Column(JSON, nullable=False)
    points_json = synonym("toa_do_diem_json")
    duong_kinh_pixel = Column(Float, nullable=False)
    diameter_px = synonym("duong_kinh_pixel")
    duong_kinh_mm = Column(Float, nullable=True)
    diameter_mm = synonym("duong_kinh_mm")
    khoang_cach_pixel_mm = Column(Float, nullable=True)
    pixel_spacing_mm = synonym("khoang_cach_pixel_mm")
    nguon_hieu_chuan = Column(String(16), nullable=False)
    calibration_source = synonym("nguon_hieu_chuan")
    ma_bam_hieu_chuan = Column(String(64), nullable=False)
    calibration_hash = synonym("ma_bam_hieu_chuan")
    nguoi_thao_tac_id = Column(String(36), ForeignKey("nguoi_dung.nguoi_dung_id"), nullable=False)
    actor_user_id = synonym("nguoi_thao_tac_id")
    actor_id = synonym("nguoi_thao_tac_id")
    ma_bam_yeu_cau = Column(String(64), nullable=False)
    request_hash = synonym("ma_bam_yeu_cau")
    tao_luc = Column(DateTime, default=lambda: datetime.now(UTC), nullable=False)
    created_at = synonym("tao_luc")

    assignment = relationship("RegionAssignmentBatchModel")

    @property
    def coordinate_space(self) -> str:
        return "decoded-source-image"

    @property
    def source_width(self):
        return self.assignment.review.image.width if self.assignment and self.assignment.review and self.assignment.review.image else None

    @property
    def source_height(self):
        return self.assignment.review.image.height if self.assignment and self.assignment.review and self.assignment.review.image else None

    # The confirmed assignment snapshot fixes review, revision, image and study.
    @hybrid_property
    def review_id(self):
        return self.assignment.review_id if self.assignment is not None else None

    @review_id.inplace.expression
    @classmethod
    def _review_id_expression(cls):
        return (
            select(RegionAssignmentBatchModel.review_id)
            .where(RegionAssignmentBatchModel.request_id == cls.assignment_request_id)
            .scalar_subquery()
        )

    @hybrid_property
    def review_revision(self):
        return self.assignment.review_revision if self.assignment is not None else None

    @review_revision.inplace.expression
    @classmethod
    def _review_revision_expression(cls):
        return (
            select(RegionAssignmentBatchModel.review_revision)
            .where(RegionAssignmentBatchModel.request_id == cls.assignment_request_id)
            .scalar_subquery()
        )

    @property
    def image_id(self):
        return self.assignment.image_id if self.assignment is not None else None

    @property
    def study_id(self):
        return self.assignment.study_id if self.assignment is not None else None

    @property
    def visit_id(self):
        return self.study_id


class ReviewBatchModel(Base):
    __tablename__ = "dot_danh_gia"
    __table_args__ = (
        CheckConstraint("json_valid(du_lieu_phan_hoi_json)", name="ck_dot_danh_gia_json").ddl_if(dialect="sqlite"),
        Index("ix_dot_danh_gia_ca_kham_tao", "ca_kham_id", "tao_luc"),
    )

    id = Column("dot_danh_gia_id", String(36), primary_key=True)
    review_batch_id = synonym("id")
    ma_yeu_cau = Column(String(36), unique=True, nullable=False)
    request_id = synonym("ma_yeu_cau")
    nguoi_thao_tac_id = Column(String(64), nullable=False)
    actor_id = synonym("nguoi_thao_tac_id")
    ca_kham_id = Column(String(36), ForeignKey("ca_kham.ca_kham_id"), nullable=False)
    visit_id = synonym("ca_kham_id")
    study_id = synonym("ca_kham_id")
    ma_bam_yeu_cau = Column(String(64), nullable=False)
    request_hash = synonym("ma_bam_yeu_cau")
    du_lieu_phan_hoi_json = Column(JSON, nullable=False)
    response_json = synonym("du_lieu_phan_hoi_json")
    tao_luc = Column(DateTime, default=lambda: datetime.now(UTC))
    created_at = synonym("tao_luc")


class HITLSessionModel(Base):
    __tablename__ = "phien_tuong_tac"
    __table_args__ = (
        CheckConstraint(
            f"vai_tro_nguoi_tham_gia IN ({_HITL_SESSION_ROLE_SQL})",
            name="ck_phien_tuong_tac_vai_tro",
        ),
        CheckConstraint(
            f"nguon_goc_du_lieu IN ({_HITL_SESSION_DATA_ORIGIN_SQL})",
            name="ck_phien_tuong_tac_nguon_goc",
        ),
        CheckConstraint(
            f"trang_thai IS NOT NULL AND trang_thai IN ({_HITL_SESSION_STATUS_SQL})",
            name="ck_phien_tuong_tac_trang_thai",
        ),
        Index("ix_phien_tuong_tac_dot_danh_gia_id", "dot_danh_gia_id"),
    )

    id = Column("phien_tuong_tac_id", String(36), primary_key=True)
    hitl_session_id = synonym("id")
    ca_kham_id = Column(String(36), ForeignKey("ca_kham.ca_kham_id"), nullable=False, index=True)
    visit_id = synonym("ca_kham_id")
    study_id = synonym("ca_kham_id")
    nguoi_thao_tac_id = Column(String(64), nullable=False)
    actor_id = synonym("nguoi_thao_tac_id")
    vai_tro_nguoi_tham_gia = Column(String(30), nullable=False)
    participant_role = synonym("vai_tro_nguoi_tham_gia")
    nguon_goc_du_lieu = Column(String(30), nullable=False)
    data_origin = synonym("nguon_goc_du_lieu")
    trang_thai = Column(String(30), default="IN_PROGRESS", nullable=False)
    status = synonym("trang_thai")
    dot_danh_gia_id = Column(String(36), ForeignKey("dot_danh_gia.dot_danh_gia_id"), nullable=True)
    review_batch_id = synonym("dot_danh_gia_id")
    tao_luc = Column(DateTime, default=lambda: datetime.now(UTC))
    created_at = synonym("tao_luc")
    hoan_thanh_luc = Column(DateTime, nullable=True)
    completed_at = synonym("hoan_thanh_luc")

    @property
    def participant_code(self) -> str:
        return self.actor_id

    visit = relationship("VisitModel")
    study = synonym("visit")
    review_batch = relationship("ReviewBatchModel")
    events = relationship("HITLEventModel", back_populates="session", cascade="all, delete-orphan")


class HITLEventModel(Base):
    __tablename__ = "su_kien_tuong_tac"

    id = Column("su_kien_tuong_tac_id", String(36), primary_key=True)
    hitl_event_id = synonym("id")
    event_id = synonym("id")
    phien_tuong_tac_id = Column(String(36), ForeignKey("phien_tuong_tac.phien_tuong_tac_id"), nullable=False)
    hitl_session_id = synonym("phien_tuong_tac_id")
    session_id = synonym("phien_tuong_tac_id")
    nhiem_vu_id = Column(String(36), nullable=False, index=True)
    task_id = synonym("nhiem_vu_id")
    hinh_anh_id = Column(String(36), nullable=False)
    image_id = synonym("hinh_anh_id")
    ket_qua_ai_id = Column(String(36), nullable=True)
    prediction_id = synonym("ket_qua_ai_id")
    so_thu_tu = Column(Integer, nullable=False)
    seq = synonym("so_thu_tu")
    loai_su_kien = Column(String(50), nullable=False)
    event_type = synonym("loai_su_kien")
    thoi_gian_client_utc = Column(String(50), nullable=False)
    client_utc = synonym("thoi_gian_client_utc")
    thoi_gian_troi_qua_ms = Column(Float, nullable=False)
    elapsed_ms = synonym("thoi_gian_troi_qua_ms")
    thoi_gian_phien_ms = Column(Float, nullable=False)
    session_elapsed_ms = synonym("thoi_gian_phien_ms")
    ma_bam_payload = Column(String(64), nullable=False)
    payload_hash = synonym("ma_bam_payload")
    du_lieu_payload_json = Column(JSON, nullable=True)
    payload = synonym("du_lieu_payload_json")
    nguoi_thao_tac_id = Column(String(64), nullable=True)
    actor_id = synonym("nguoi_thao_tac_id")
    tiep_nhan_luc = Column(DateTime, default=lambda: datetime.now(UTC))
    received_at = synonym("tiep_nhan_luc")

    session = relationship("HITLSessionModel", back_populates="events")

    __table_args__ = (
        UniqueConstraint("phien_tuong_tac_id", "nhiem_vu_id", "so_thu_tu", name="uq_su_kien_tuong_tac_thu_tu"),
        CheckConstraint(
            f"loai_su_kien IN ({_SQL_LOAI_SU_KIEN_HITL})",
            name="ck_su_kien_tuong_tac_loai",
        ),
        CheckConstraint(
            "typeof(so_thu_tu) = 'integer' AND (so_thu_tu >= 0 OR loai_su_kien = 'CONFIRM_SUCCEEDED')",
            name="ck_su_kien_tuong_tac_thu_tu",
        ).ddl_if(dialect="sqlite"),
        CheckConstraint(
            "typeof(thoi_gian_troi_qua_ms) IN ('integer', 'real') AND thoi_gian_troi_qua_ms >= 0 AND thoi_gian_troi_qua_ms <= 1.7976931348623157e308 "
            "AND typeof(thoi_gian_phien_ms) IN ('integer', 'real') AND thoi_gian_phien_ms >= 0 "
            "AND thoi_gian_phien_ms <= 1.7976931348623157e308",
            name="ck_su_kien_tuong_tac_thoi_gian",
        ).ddl_if(dialect="sqlite"),
        CheckConstraint("du_lieu_payload_json IS NULL OR json_valid(du_lieu_payload_json)", name="ck_su_kien_tuong_tac_json").ddl_if(dialect="sqlite"),
        ForeignKeyConstraint(["hinh_anh_id"], ["hinh_anh.hinh_anh_id"], name="fk_su_kien_tuong_tac_hinh_anh"),
        ForeignKeyConstraint(
            ["ket_qua_ai_id", "hinh_anh_id"],
            ["ket_qua_ai.ket_qua_ai_id", "ket_qua_ai.hinh_anh_id"],
            name="fk_su_kien_tuong_tac_ket_qua_ai_hinh_anh",
        ),
    )


class NotificationModel(Base):
    __tablename__ = "thong_bao"
    __table_args__ = (
        Index("ix_thong_bao_ca_kham_id", "ca_kham_id"),
        Index("ix_thong_bao_nguoi_nhan_doc_luc", "nguoi_nhan_id", "doc_luc"),
    )

    id = Column("thong_bao_id", String(36), primary_key=True)
    notification_id = synonym("id")
    nguoi_nhan_id = Column(String(36), ForeignKey("nguoi_dung.nguoi_dung_id"), nullable=False)
    recipient_user_id = synonym("nguoi_nhan_id")
    recipient_id = synonym("nguoi_nhan_id")
    ca_kham_id = Column(String(36), ForeignKey("ca_kham.ca_kham_id"), nullable=True)
    visit_id = synonym("ca_kham_id")
    study_id = synonym("ca_kham_id")
    loai_su_kien = Column(String(64), nullable=False)
    event_type = synonym("loai_su_kien")
    tieu_de = Column(String(255), nullable=False)
    title = synonym("tieu_de")
    noi_dung = Column(Text, nullable=False)
    message = synonym("noi_dung")
    doc_luc = Column(DateTime, nullable=True)
    read_at = synonym("doc_luc")
    tao_luc = Column(DateTime, default=lambda: datetime.now(UTC), nullable=False)
    created_at = synonym("tao_luc")

    visit = relationship("VisitModel")
    recipient = relationship("UserModel")

    @hybrid_property
    def facility_id(self) -> str | None:
        if self.visit is not None:
            return self.visit.facility_id
        if self.recipient is not None:
            return self.recipient.facility_id
        return None

    @facility_id.inplace.expression
    @classmethod
    def _facility_id_expression(cls):
        return func.coalesce(
            select(VisitModel.facility_id).where(VisitModel.id == cls.visit_id).scalar_subquery(),
            select(UserModel.facility_id).where(UserModel.id == cls.recipient_id).scalar_subquery(),
        )

    @hybrid_property
    def is_read(self) -> bool:
        return self.read_at is not None

    @is_read.inplace.expression
    @classmethod
    def _is_read_expression(cls):
        return cls.read_at.is_not(None)


def _ensure_audit_immutability_postgres(engine_or_conn) -> None:
    """Enforce append-only immutability for audit_logs in PostgreSQL (FDA 21 CFR Part 11 / ISO 27799)."""
    trigger_func_sql = (
        "CREATE OR REPLACE FUNCTION trg_audit_logs_immutable() "
        "RETURNS TRIGGER AS $$ "
        "BEGIN "
        "    RAISE EXCEPTION 'Audit log is append-only and immutable; UPDATE and DELETE are forbidden under FDA 21 CFR Part 11 / ISO 27799.'; "
        "END; "
        "$$ LANGUAGE plpgsql;"
    )
    do_block_sql = (
        "DO $$ "
        "BEGIN "
        "    IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname = 'trg_audit_logs_no_update') THEN "
        "        CREATE TRIGGER trg_audit_logs_no_update "
        "        BEFORE UPDATE ON audit_logs "
        "        FOR EACH ROW EXECUTE FUNCTION trg_audit_logs_immutable(); "
        "    END IF; "
        "    IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname = 'trg_audit_logs_no_delete') THEN "
        "        CREATE TRIGGER trg_audit_logs_no_delete "
        "        BEFORE DELETE ON audit_logs "
        "        FOR EACH ROW EXECUTE FUNCTION trg_audit_logs_immutable(); "
        "    END IF; "
        "END $$;"
    )
    with engine_or_conn.begin() as tx_conn:
        tx_conn.execute(text(trigger_func_sql))
        tx_conn.execute(text(do_block_sql))


# Retired tables are cleaned up at startup only while empty.
RETIRED_TABLES: tuple[str, ...] = (
    "auth_rate_limits",
    "correction_requests",
    "email_verification_challenges",
    "consumed_password_reset_tokens",
    "active_learning_queue",
)


def _drop_retired_schema(connection) -> None:
    quote = connection.dialect.identifier_preparer.quote
    for ten_bang in RETIRED_TABLES:
        if not sa_inspect(connection).has_table(ten_bang):
            continue
        if connection.dialect.name == "postgresql":
            connection.exec_driver_sql(f"LOCK TABLE {quote(ten_bang)} IN ACCESS EXCLUSIVE MODE")
        so_dong = connection.execute(text(f"SELECT COUNT(*) FROM {quote(ten_bang)}")).scalar()
        if so_dong:
            logging.getLogger(__name__).warning(
                "Retired table %s still holds %d rows; keeping it untouched.", ten_bang, so_dong
            )
            continue
        connection.execute(text(f"DROP TABLE {quote(ten_bang)}"))


def _ensure_region_snapshot_guards(connection: sqlite3.Connection) -> None:
    cursor = connection.cursor() if hasattr(connection, "cursor") else connection
    if cursor.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='dot_gan_vung'").fetchone():
        return
    if not cursor.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='region_assignment_batches'").fetchone():
        return
    rb_cols = {r[1] for r in cursor.execute("PRAGMA table_info(region_assignment_batches)").fetchall()}
    rev_cols = {r[1] for r in cursor.execute("PRAGMA table_info(reviews)").fetchall()}
    req_col = "assignment_request_id" if "assignment_request_id" in rb_cols else "request_id"
    rev_pk = "review_id" if "review_id" in rev_cols else "id"
    connection.execute(
        "CREATE TRIGGER IF NOT EXISTS trg_region_assignment_snapshot_immutable "
        "BEFORE UPDATE ON region_assignment_batches "
        "BEGIN SELECT RAISE(ABORT, 'Region assignment snapshots are immutable.'); END"
    )
    connection.execute("DROP TRIGGER IF EXISTS trg_region_assignment_snapshot_no_replace")
    connection.execute(
        "CREATE TRIGGER IF NOT EXISTS trg_region_assignment_snapshot_no_replace "
        "BEFORE INSERT ON region_assignment_batches "
        f"WHEN EXISTS (SELECT 1 FROM region_assignment_batches WHERE {req_col} = NEW.{req_col}) "
        "BEGIN SELECT RAISE(ABORT, 'Existing region assignment snapshots cannot be replaced.'); END"
    )
    connection.execute("DROP TRIGGER IF EXISTS trg_review_region_image_immutable")
    connection.execute(
        "CREATE TRIGGER IF NOT EXISTS trg_review_region_image_immutable "
        "BEFORE UPDATE OF image_id ON reviews WHEN OLD.image_id IS NOT NEW.image_id "
        f"AND EXISTS (SELECT 1 FROM region_assignment_batches b WHERE b.review_id = OLD.{rev_pk}) "
        "BEGIN SELECT RAISE(ABORT, 'A review with a region assignment cannot change images.'); END"
    )


def _ensure_audit_immutability(connection: sqlite3.Connection) -> None:
    """Enforce append-only immutability for audit_logs / nhat_ky_kiem_toan (F06: FDA 21 CFR Part 11 / ISO 27799)."""
    cursor = connection.cursor() if hasattr(connection, "cursor") else connection
    has_vn = cursor.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='nhat_ky_kiem_toan'").fetchone()
    table_name = "nhat_ky_kiem_toan" if has_vn else "audit_logs"
    if not cursor.execute(f"SELECT 1 FROM sqlite_master WHERE type='table' AND name='{table_name}'").fetchone():
        return
    audit_cols = {r[1] for r in cursor.execute(f"PRAGMA table_info({table_name})").fetchall()}
    pk_col = next(
        (name for name in ("nhat_ky_kiem_toan_id", "audit_log_id", "id") if name in audit_cols),
        "nhat_ky_kiem_toan_id",
    )
    connection.execute(f"DROP TRIGGER IF EXISTS trg_{table_name}_no_replace")
    triggers = (
        f"CREATE TRIGGER IF NOT EXISTS trg_{table_name}_no_replace "
        f"BEFORE INSERT ON {table_name} WHEN EXISTS (SELECT 1 FROM {table_name} WHERE {pk_col} = NEW.{pk_col}) "
        "BEGIN SELECT RAISE(ABORT, 'Audit log is append-only; existing IDs cannot be replaced.'); END",
        f"CREATE TRIGGER IF NOT EXISTS trg_{table_name}_no_update "
        f"BEFORE UPDATE ON {table_name} "
        "BEGIN SELECT RAISE(ABORT, 'Audit log is append-only and immutable; UPDATE is forbidden.'); END",
        f"CREATE TRIGGER IF NOT EXISTS trg_{table_name}_no_delete "
        f"BEFORE DELETE ON {table_name} "
        "BEGIN SELECT RAISE(ABORT, 'Audit log is append-only and immutable; DELETE is forbidden.'); END",
    )
    for statement in triggers:
        connection.execute(statement)


def _run_sqlite_schema_migrations(conn) -> None:
    try:
        raw_conn = conn.connection.driver_connection
        cursor = raw_conn.cursor()
        if cursor.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='ca_kham'").fetchone():
            _drop_retired_schema(conn)
            _ensure_operational_indexes(conn)
            conn.commit()
            return
        _repair_legacy_image_view(conn)
        _migrate_auth_email_schema_on_connection(raw_conn)
        cursor = raw_conn.cursor()
        has_visits = cursor.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='visits'").fetchone()
        has_studies = cursor.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='studies'").fetchone()
        case_tbl = "visits" if has_visits else ("studies" if has_studies else None)
        if has_visits:
            for trg in ("trg_studies_view_insert", "trg_studies_view_update", "trg_studies_view_delete"):
                raw_conn.execute(f'DROP TRIGGER IF EXISTS "{trg}"')
            raw_conn.execute("DROP VIEW IF EXISTS studies")
        if cursor.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='patients'").fetchone():
            _migrate_dinh_danh_benh_nhan_tren_ket_noi(cursor)  # legacy table, merged by schema normalization
        has_legacy_directory = cursor.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'patient_directory'"
        ).fetchone() is not None
        if case_tbl:
            cursor.execute(f"PRAGMA table_info({case_tbl});")
            columns = [col[1] for col in cursor.fetchall()]
            is_canonical_case = "visit_id" in columns
            if "status" not in columns:
                cursor.execute(f"ALTER TABLE {case_tbl} ADD COLUMN status VARCHAR(30);")
            if "ovary_side" not in columns:
                cursor.execute(f"ALTER TABLE {case_tbl} ADD COLUMN ovary_side VARCHAR(10);")
            if "contralateral_status" not in columns:
                cursor.execute(f"ALTER TABLE {case_tbl} ADD COLUMN contralateral_status VARCHAR(30);")
            if "review_revision" not in columns:
                cursor.execute(f"ALTER TABLE {case_tbl} ADD COLUMN review_revision INTEGER DEFAULT 0;")
            if "assignee_user_id" not in columns and "assignee_id" not in columns:
                u_cols = {c[1] for c in cursor.execute("PRAGMA table_info(users);").fetchall()}
                user_pk = "user_id" if "user_id" in u_cols else "id"
                assignee_col = "assignee_user_id" if is_canonical_case else "assignee_id"
                cursor.execute(f"ALTER TABLE {case_tbl} ADD COLUMN {assignee_col} VARCHAR(36) REFERENCES users({user_pk});")
            if has_legacy_directory and "patient_directory_id" not in columns:
                cursor.execute(
                    f"ALTER TABLE {case_tbl} ADD COLUMN patient_directory_id VARCHAR(36) REFERENCES patient_directory(id);"
                )
            if "patient_age" not in columns:
                cursor.execute(f"ALTER TABLE {case_tbl} ADD COLUMN patient_age VARCHAR(20);")
            if "menopausal_status" not in columns:
                cursor.execute(f"ALTER TABLE {case_tbl} ADD COLUMN menopausal_status VARCHAR(10);")
            if "facility_id" not in columns:
                f_cols = {c[1] for c in cursor.execute("PRAGMA table_info(facilities);").fetchall()}
                fac_pk = "facility_id" if "facility_id" in f_cols else "id"
                cursor.execute(f"ALTER TABLE {case_tbl} ADD COLUMN facility_id VARCHAR(36) REFERENCES facilities({fac_pk});")
        # Legacy upgrade steps for the pre-merge directory table (renamed to patients by normalization).
        if has_legacy_directory:
            cursor.execute("PRAGMA table_info(patient_directory);")
            pd_cols = [col[1] for col in cursor.fetchall()]
            if "patient_code" not in pd_cols:
                cursor.execute("ALTER TABLE patient_directory ADD COLUMN patient_code VARCHAR(32);")
            for column, definition in {
                "birth_date": "VARCHAR(10)",
                "phone": "VARCHAR(13)",
                "gender": "VARCHAR(10) NOT NULL DEFAULT 'female'",
                "national_id_hmac": "VARCHAR(64)",
                "received_by_id": "VARCHAR(36) REFERENCES users(id)",
            }.items():
                if column not in pd_cols:
                    cursor.execute(f"ALTER TABLE patient_directory ADD COLUMN {column} {definition};")
            cursor.execute("SELECT id FROM patient_directory WHERE patient_code IS NULL OR patient_code = '';")
            unlabeled_rows = cursor.fetchall()
            for idx, (p_id,) in enumerate(unlabeled_rows, start=1):
                cursor.execute("UPDATE patient_directory SET patient_code = ? WHERE id = ?;", (f"PID-2611-{idx:04d}", p_id))
            cursor.execute("SELECT id, patient_code FROM patient_directory WHERE patient_code LIKE 'BN-%';")
            bn_rows = cursor.fetchall()
            for p_id, p_code in bn_rows:
                if p_code.startswith("BN-2026-"):
                    new_code = "PID-2610-" + p_code[8:]
                else:
                    new_code = "PID-" + p_code[3:]
                cursor.execute("UPDATE patient_directory SET patient_code = ? WHERE id = ?;", (new_code, p_id))
            if cursor.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='patients'").fetchone():
                p_cols = {col[1] for col in cursor.execute("PRAGMA table_info(patients);").fetchall()}
                target_pk = "patient_id" if "patient_id" in p_cols else "id"
                target_recv = "received_by_user_id" if "received_by_user_id" in p_cols else "received_by_id"
                cursor.execute(f"""
                    INSERT OR IGNORE INTO patients (
                        {target_pk}, facility_id, patient_code, display_name,
                        birth_date, phone, gender, national_id_hmac,
                        {target_recv}, version, is_active, created_at, updated_at
                    )
                    SELECT
                        id, facility_id, patient_code, display_name,
                        birth_date, phone, COALESCE(gender, 'female'), national_id_hmac,
                        received_by_id, version, is_active, created_at, updated_at
                    FROM patient_directory;
                """)
                cursor.execute("DROP TABLE patient_directory;")
                has_legacy_directory = False
        _migrate_idempotency_ca_benh_tren_ket_noi(cursor)
        _migrate_visit_numbers_on_connection(cursor)
        _retire_study_code(conn)
        cursor.execute("PRAGMA table_info(images);")
        image_columns = [col[1] for col in cursor.fetchall()]
        if "laterality" not in image_columns:
            cursor.execute("ALTER TABLE images ADD COLUMN laterality VARCHAR(1);")
        if "source_content_sha256" not in image_columns:
            cursor.execute("ALTER TABLE images ADD COLUMN source_content_sha256 VARCHAR(64);")
        _migrate_idempotency_tai_len_anh_tren_ket_noi(cursor)
        _migrate_vong_doi_chat_luong_anh_tren_ket_noi(cursor)
        if "calibration_source" not in image_columns:
            cursor.execute("ALTER TABLE images ADD COLUMN calibration_source VARCHAR(16);")
        # create_all already supplies this UNIQUE constraint on current schemas.
        # Legacy schemas still need an index; never add a second identical one.
        for index in cursor.execute("PRAGMA index_list(images)").fetchall():
            if index[2] and not index[4]:
                columns = raw_conn.execute(
                    "SELECT name, coll FROM pragma_index_xinfo(?) WHERE key = 1 ORDER BY seqno",
                    (index[1],),
                ).fetchall()
                if columns in (
                    [("study_id", "BINARY"), ("source_content_sha256", "BINARY")],
                    [("visit_id", "BINARY"), ("source_content_sha256", "BINARY")],
                ):
                    break
        else:
            image_fk_col = "visit_id" if "visit_id" in image_columns else "study_id"
            idx_name = "uq_images_visit_content_hash" if "visit_id" in image_columns else "uq_study_source_content_sha256"
            cursor.execute(
                f"CREATE UNIQUE INDEX IF NOT EXISTS {idx_name} "
                f"ON images({image_fk_col}, source_content_sha256)"
            )
        _scrub_client_upload_filenames(cursor)
        cursor.execute("DROP INDEX IF EXISTS uq_study_laterality;")
        cursor.execute("PRAGMA table_info(reviews);")
        review_columns = [col[1] for col in cursor.fetchall()]
        if review_columns and "hitl_feedback" not in review_columns:
            cursor.execute("ALTER TABLE reviews ADD COLUMN hitl_feedback JSON;")
        if review_columns:
            gt_by_col = "ground_truth_confirmed_by_user_id" if "review_id" in review_columns else "ground_truth_confirmed_by"
            gt_user_pk = "user_id" if "review_id" in review_columns else "id"
            for column, definition in {
                gt_by_col: f"VARCHAR(36) REFERENCES users({gt_user_pk})",
                "ground_truth_confirmed_at": "DATETIME",
                "ground_truth_mask_sha256": "VARCHAR(64)",
            }.items():
                if column not in review_columns:
                    cursor.execute(f"ALTER TABLE reviews ADD COLUMN {column} {definition};")
        cursor.execute("PRAGMA table_info(predictions);")
        pred_columns = [col[1] for col in cursor.fetchall()]
        if pred_columns and "provenance_json" not in pred_columns:
            cursor.execute("ALTER TABLE predictions ADD COLUMN provenance_json JSON;")
        _migrate_idempotency_du_doan_tren_ket_noi(cursor)
        cursor.execute("PRAGMA table_info(users);")
        user_columns = [col[1] for col in cursor.fetchall()]
        if user_columns and "facility_id" not in user_columns:
            cursor.execute("ALTER TABLE users ADD COLUMN facility_id VARCHAR(36);")
        _migrate_toan_ven_tham_chieu_tren_ket_noi(conn)
        _drop_retired_schema(conn)
        _ensure_audit_immutability(raw_conn)
        if case_tbl:
            case_cols = {col[1] for col in cursor.execute(f"PRAGMA table_info({case_tbl});").fetchall()}
            assignee_col = "assignee_user_id" if "assignee_user_id" in case_cols else "assignee_id"
            if case_tbl == "visits" and "visit_id" in case_cols:
                cursor.execute(
                    f"CREATE INDEX IF NOT EXISTS ix_visits_facility_status_created ON {case_tbl}(facility_id, status, created_at);"
                )
                cursor.execute(
                    f"CREATE INDEX IF NOT EXISTS ix_visits_facility_assignee_status "
                    f"ON {case_tbl}(facility_id, {assignee_col}, status);"
                )
            else:
                cursor.execute(
                    f"CREATE INDEX IF NOT EXISTS ix_studies_facility_status_created ON {case_tbl}(facility_id, status, created_at);"
                )
                cursor.execute(
                    f"CREATE INDEX IF NOT EXISTS ix_studies_facility_assignee_status "
                    f"ON {case_tbl}(facility_id, {assignee_col}, status);"
                )
        if pred_columns:
            cursor.execute("CREATE INDEX IF NOT EXISTS ix_predictions_image_created ON predictions(image_id, created_at);")
        if review_columns:
            cursor.execute("CREATE INDEX IF NOT EXISTS ix_reviews_image_created ON reviews(image_id, created_at);")
        if user_columns:
            cursor.execute("CREATE INDEX IF NOT EXISTS ix_users_facility_id ON users(facility_id);")
            cursor.execute("CREATE INDEX IF NOT EXISTS ix_users_department ON users(department);")
            cursor.execute("CREATE INDEX IF NOT EXISTS ix_users_is_active ON users(is_active);")
            cursor.execute("CREATE INDEX IF NOT EXISTS ix_users_created_at ON users(created_at);")
            cursor.execute("CREATE INDEX IF NOT EXISTS ix_users_full_name ON users(full_name);")
        _ensure_operational_indexes(conn)
        if sa_inspect(conn).has_table("visits"):
            v_cols = {c["name"] for c in sa_inspect(conn).get_columns("visits")}
            if "visit_code" in v_cols and "visit_date" not in v_cols and "study_date" not in v_cols:
                _validate_study_domains(raw_conn)
                conn.commit()
                _merge_sqlite_visits(raw_conn)
                conn.exec_driver_sql("BEGIN IMMEDIATE")
        _migrate_exam_status(conn)
        _reconcile_image_exam_status(conn)
        _validate_study_domains(raw_conn)
        conn.commit()
        _migrate_study_contralateral_constraint(raw_conn)
        _migrate_fold_image_file_hash(raw_conn)
        from backend.db.schema_normalization import ap_dung_chuan_hoa_khi_khoi_dong, tao_view_tieng_viet

        ap_dung_chuan_hoa_khi_khoi_dong(raw_conn)
        tao_view_tieng_viet(raw_conn)
        _ensure_region_snapshot_guards(raw_conn)
        if cursor.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='images'").fetchone():
            for statement in IMAGE_LINEAGE_TRIGGERS_SQLITE:
                raw_conn.execute(statement)
    except Exception as exc:
        if conn is not None:
            conn.rollback()
        from backend.db.schema_normalization import LoiChuanHoa

        if isinstance(exc, LoiChuanHoa):
            raise
        raise RuntimeError("SQLite schema migration failed") from exc
    finally:
        if conn is not None:
            conn.close()


def init_db():
    conn = None
    try:
        if engine.dialect.name == "sqlite":
            os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
            conn = engine.connect()
            from backend.db import clinical_hardening
            from backend.db.schema_normalization import ap_dung_chuan_hoa_khi_khoi_dong

            raw = conn.connection.driver_connection
            conn.exec_driver_sql("BEGIN IMMEDIATE")
            ap_dung_chuan_hoa_khi_khoi_dong(raw)
            if not sa_inspect(conn).has_table("ca_kham"):
                _restore_legacy_prediction_provenance(conn)
            if raw.execute("SELECT 1 FROM sqlite_schema WHERE type='table' AND name='ca_kham'").fetchone():
                for table, column in (("danh_gia", "phan_hoi_hitl_json"), ("ket_qua_ai", "nguon_goc_json")):
                    columns = {row[1] for row in raw.execute(f'PRAGMA table_info("{table}")')}
                    if columns and column not in columns:
                        raw.execute(f'ALTER TABLE "{table}" ADD COLUMN "{column}" JSON')
                clinical_hardening._install_guards(raw)
                foreign_key_errors = raw.execute("PRAGMA foreign_key_check").fetchall()
                if foreign_key_errors:
                    raise RuntimeError(
                        f"SQLite schema migration failed: database contains foreign key violations: {foreign_key_errors[:5]}"
                    )
            if clinical_hardening.applied(raw):
                conn.commit()
                _migrate_fold_image_file_hash(raw)
                _scrub_client_upload_filenames(raw.cursor())
                _ensure_operational_indexes(conn)
                conn.commit()
                conn.close()
                conn = None
            else:
                new_schema = not raw.execute(
                    "SELECT 1 FROM sqlite_schema WHERE type='table' AND name NOT LIKE 'sqlite_%'"
                ).fetchone()
                if new_schema:
                    clinical_hardening.create_schema(conn, Base.metadata)
                    conn.commit()
                    conn.close()
                    conn = None
                else:
                    Base.metadata.create_all(bind=conn, checkfirst=True)
                    migration_conn = conn
                    conn = None
                    _run_sqlite_schema_migrations(migration_conn)
        else:
            from backend.db.schema_normalization import kiem_tra_postgres

            with engine.connect() as connection:
                if sa_inspect(connection).has_table("users"):
                    kiem_tra_postgres(connection)
            Base.metadata.create_all(bind=engine, checkfirst=True)
            with engine.begin() as connection:
                _retire_study_code(connection)
                _merge_postgres_visits(connection)
                _migrate_auth_email_schema_postgres(connection)
                _migrate_google_auth_schema_postgres(connection)
                connection.execute(text("ALTER TABLE studies ADD COLUMN IF NOT EXISTS patient_age VARCHAR(20)"))
                connection.execute(
                    text("ALTER TABLE studies ADD COLUMN IF NOT EXISTS assignee_id VARCHAR(36) REFERENCES users(id)")
                )
                connection.execute(
                    text(
                        "CREATE INDEX IF NOT EXISTS ix_studies_facility_assignee_status "
                        "ON studies(facility_id, assignee_id, status)"
                    )
                )
                for column, definition in {
                    "ground_truth_confirmed_by": "VARCHAR(36) REFERENCES users(id)",
                    "ground_truth_confirmed_at": "TIMESTAMP",
                    "ground_truth_mask_sha256": "VARCHAR(64)",
                }.items():
                    connection.execute(text(f"ALTER TABLE reviews ADD COLUMN IF NOT EXISTS {column} {definition}"))
                _migrate_exam_status(connection)
                _reconcile_image_exam_status(connection)
                # patients (merged directory) columns come from create_all; the pre-merge shape is refused above.
            _ensure_audit_immutability_postgres(engine)
            with engine.begin() as connection:
                _drop_retired_schema(connection)
                _ensure_operational_indexes(connection)
            _fold_image_file_hash_postgres(engine)
    except Exception as exc:
        if conn is not None:
            try:
                conn.rollback()
            except Exception:
                pass
            conn.close()
        from backend.db.schema_normalization import LoiChuanHoa

        if isinstance(exc, LoiChuanHoa):
            raise
        if "SQLite schema migration failed" in str(exc) or "PostgreSQL auth email migration failed" in str(exc):
            raise
        raise RuntimeError("Database schema creation failed") from exc

    _migrate_pham_vi_co_so_benh_nhan(engine)

    admin_email = os.environ.get("APP_ADMIN_EMAIL", "").strip().lower()
    if not admin_email:
        raise RuntimeError("APP_ADMIN_EMAIL is required; configure the one authorized administrator before startup.")

    with SessionLocal() as db:
        if engine.dialect.name == "sqlite":
            db.connection().exec_driver_sql("BEGIN IMMEDIATE")
        for facility_data in THU_MUC_CO_SO_VINMEC:
            co_so = (
                db.query(FacilityModel).filter(FacilityModel.facility_code == facility_data["facility_code"]).first()
            )
            if co_so is None:
                co_so = FacilityModel(
                    id=facility_data["id"],
                    facility_code=facility_data["facility_code"],
                    name=facility_data["name"],
                    is_active=True,
                    config={},
                )
                db.add(co_so)
            elif facility_data["facility_code"] == "FAC-VINMEC-TC" and co_so.name == "Vinmec Times City (Cơ sở Chính)":
                co_so.name = facility_data["name"]

            if co_so.config is not None and not isinstance(co_so.config, dict):
                continue
            config = dict(co_so.config) if isinstance(co_so.config, dict) else {}
            directory_value = config.get("directory")
            if directory_value is not None and not isinstance(directory_value, dict):
                continue
            directory = dict(directory_value) if isinstance(directory_value, dict) else {}
            directory.update(
                {
                    "facility_type": facility_data["facility_type"],
                    "address": facility_data["address"],
                    "phone": facility_data["phone"],
                }
            )
            config["directory"] = directory
            if config != co_so.config:
                co_so.config = config
        db.commit()

    from backend.services.user_roles import bootstrap_configured_admin

    with SessionLocal() as db:
        bootstrap_configured_admin(
            db,
            admin_email,
            full_name=os.environ.get("APP_ADMIN_FULL_NAME", "Quản trị viên"),
        )
        db.commit()


def migrate_auth_email_schema(db_path: str) -> None:
    """Add registration email fields to existing SQLite databases without losing users."""
    conn = connect_sqlite(db_path)
    try:
        conn.execute("BEGIN IMMEDIATE")
        _migrate_auth_email_schema_on_connection(conn)
        conn.commit()
    except Exception as exc:
        conn.rollback()
        raise RuntimeError(f"SQLite auth email migration failed: {exc}") from exc
    finally:
        conn.close()


def _migrate_google_auth_schema_postgres(connection) -> None:
    """Add and repair google auth schema on existing PostgreSQL databases."""
    connection.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS google_subject VARCHAR(255)"))
    duplicate_subject = connection.execute(
        text(
            "SELECT google_subject FROM users WHERE google_subject IS NOT NULL "
            "GROUP BY google_subject HAVING COUNT(*) > 1 LIMIT 1"
        )
    ).first()
    if duplicate_subject:
        raise RuntimeError("PostgreSQL auth migration failed: duplicate Google subject.")

    connection.execute(
        text(
            "CREATE UNIQUE INDEX IF NOT EXISTS uq_users_google_subject "
            "ON users (google_subject) WHERE google_subject IS NOT NULL"
        )
    )


def _migrate_auth_email_schema_postgres(connection) -> None:
    """Add and repair auth-email schema on existing PostgreSQL databases."""
    connection.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS email VARCHAR(254)"))
    connection.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS email_verified BOOLEAN NOT NULL DEFAULT FALSE"))

    duplicate = connection.execute(
        text("SELECT lower(email) FROM users WHERE email IS NOT NULL GROUP BY lower(email) HAVING COUNT(*) > 1 LIMIT 1")
    ).first()
    if duplicate:
        raise RuntimeError(
            "PostgreSQL auth email migration failed: Duplicate case-insensitive user emails prevent migration."
        )

    index_sql = connection.execute(
        text("SELECT pg_get_indexdef(to_regclass(:index_name))"),
        {"index_name": "uq_users_email_lower"},
    ).scalar_one_or_none()
    has_email_expression = bool(
        index_sql
        and re.search(
            r"lower\s*\(\s*\(*\s*email\s*\)*\s*(?:::\s*(?:text|character\s+varying))?\s*\)",
            index_sql,
            re.IGNORECASE,
        )
    )
    has_email_predicate = bool(
        index_sql
        and re.search(
            r"\bwhere\s+\(*\s*email\s+is\s+not\s+null\s*\)*",
            index_sql,
            re.IGNORECASE,
        )
    )
    is_unique_index = bool(index_sql and re.search(r"\bCREATE\s+UNIQUE\s+INDEX\b", index_sql, re.IGNORECASE))
    if index_sql and not (has_email_expression and has_email_predicate and is_unique_index):
        connection.execute(text("DROP INDEX IF EXISTS uq_users_email_lower"))
        index_sql = None
    if not index_sql:
        connection.execute(
            text(
                "CREATE UNIQUE INDEX IF NOT EXISTS uq_users_email_lower ON users (lower(email)) WHERE email IS NOT NULL"
            )
        )


def _migrate_auth_email_schema_on_connection(conn: sqlite3.Connection) -> None:
    cursor = conn.cursor()
    cursor.execute("PRAGMA table_info(users);")
    columns = {column[1] for column in cursor.fetchall()}
    if columns:
        if "email" not in columns:
            cursor.execute("ALTER TABLE users ADD COLUMN email VARCHAR(254);")
        if "email_verified" not in columns:
            cursor.execute("ALTER TABLE users ADD COLUMN email_verified BOOLEAN NOT NULL DEFAULT 0;")
        if "google_subject" not in columns:
            cursor.execute("ALTER TABLE users ADD COLUMN google_subject VARCHAR(255);")

        duplicates = cursor.execute(
            "SELECT 1 FROM users WHERE email IS NOT NULL GROUP BY lower(email) HAVING COUNT(*) > 1 LIMIT 1;"
        ).fetchone()
        if duplicates:
            raise RuntimeError("Duplicate case-insensitive user emails prevent auth email index migration.")

        duplicate_subject = cursor.execute(
            "SELECT 1 FROM users WHERE google_subject IS NOT NULL GROUP BY google_subject HAVING COUNT(*) > 1 LIMIT 1;"
        ).fetchone()
        if duplicate_subject:
            raise RuntimeError("Duplicate Google subjects prevent auth identity index migration.")

        existing_index = cursor.execute(
            "SELECT sql FROM sqlite_master WHERE type = 'index' AND name = ?;",
            ("uq_users_email_lower",),
        ).fetchone()
        index_sql = existing_index[0] if existing_index else None
        normalized_sql = re.sub(r'[\s"`\[\]]+', "", (index_sql or "").lower())
        expected_sql = "createuniqueindexuq_users_email_loweronusers(lower(email))whereemailisnotnull"
        if index_sql and normalized_sql != expected_sql:
            cursor.execute("DROP INDEX uq_users_email_lower;")
            index_sql = None
        if not index_sql:
            cursor.execute("CREATE UNIQUE INDEX uq_users_email_lower ON users(lower(email)) WHERE email IS NOT NULL;")
        cursor.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS uq_users_google_subject "
            "ON users(google_subject) WHERE google_subject IS NOT NULL;"
        )


def _migrate_dinh_danh_benh_nhan_tren_ket_noi(cursor: sqlite3.Cursor) -> None:
    """Add identity columns and validate HMAC metadata without rewriting legacy IDs."""
    from backend.core.patient_identity import (
        bi_mat_pid_benh_nhan,
        la_ma_benh_nhan_tong_hop,
        ma_khoa_pid_benh_nhan,
    )

    columns = {row[1] for row in cursor.execute("PRAGMA table_info(patients)").fetchall()}
    if "anonymized_pid" not in columns or "display_name" in columns:
        return
    if "source_pid_hmac" not in columns:
        cursor.execute("ALTER TABLE patients ADD COLUMN source_pid_hmac VARCHAR(64);")
    if "pid_hmac_key_id" not in columns:
        cursor.execute("ALTER TABLE patients ADD COLUMN pid_hmac_key_id VARCHAR(64);")
    if "facility_id" not in columns:
        fac_cols = {row[1] for row in cursor.execute("PRAGMA table_info(facilities)").fetchall()}
        fac_pk = "facility_id" if "facility_id" in fac_cols else "id"
        cursor.execute(f"ALTER TABLE patients ADD COLUMN facility_id VARCHAR(36) REFERENCES facilities({fac_pk});")

    indexes = cursor.execute("PRAGMA index_list(patients)").fetchall()
    has_digest_index = False
    for index in indexes:
        if index[2]:
            name = index[1].replace('"', '""')
            indexed_columns = [row[2] for row in cursor.execute(f'PRAGMA index_info("{name}")')]
            if indexed_columns == ["source_pid_hmac"]:
                has_digest_index = True
                break
    if not has_digest_index:
        cursor.execute("CREATE UNIQUE INDEX uq_patients_source_pid_hmac ON patients(source_pid_hmac)")

    secret = bi_mat_pid_benh_nhan()
    key_id = ma_khoa_pid_benh_nhan(secret)
    pat_pk = "patient_id" if "patient_id" in columns else "id"
    rows = cursor.execute(
        f"SELECT {pat_pk}, anonymized_pid, source_pid_hmac, pid_hmac_key_id FROM patients ORDER BY {pat_pk}"
    ).fetchall()
    for _ma_benh_nhan, stored_pid, stored_digest, stored_key_id in rows:
        if stored_digest is not None:
            if stored_key_id != key_id or not (la_ma_benh_nhan_tong_hop(stored_pid) or stored_pid == stored_digest):
                raise RuntimeError("Stored patient pseudonyms do not match the configured HMAC key.")
            continue
        if stored_key_id is not None:
            raise RuntimeError("Patient identity mapping is incomplete; refusing to continue.")


def _migrate_pham_vi_co_so_benh_nhan(engine) -> None:
    """Refuse to start when a patient record is linked to a study of another facility (isolation breach)."""
    with engine.connect() as connection:
        inspector = sa_inspect(connection)
        if inspector.has_table("benh_nhan") and inspector.has_table("ca_kham"):
            pat_cols = {c["name"] for c in inspector.get_columns("benh_nhan")}
            visit_cols = {c["name"] for c in inspector.get_columns("ca_kham")}
            pat_pk = "benh_nhan_id" if "benh_nhan_id" in pat_cols else "id"
            visit_patient_fk = "benh_nhan_id" if "benh_nhan_id" in visit_cols else "patient_id"
            facility_fk = "co_so_y_te_id" if "co_so_y_te_id" in visit_cols else "facility_id"
            facility_pk = "co_so_y_te_id" if "co_so_y_te_id" in pat_cols else "facility_id"
            conflict = connection.execute(
                text(
                    f"SELECT p.{pat_pk} FROM benh_nhan AS p "
                    f"JOIN ca_kham AS v ON v.{visit_patient_fk} = p.{pat_pk} "
                    f"WHERE v.{facility_fk} IS NOT p.{facility_pk} LIMIT 1"
                )
            ).first()
        elif inspector.has_table("patients"):
            table = "visits" if inspector.has_table("visits") else "studies"
            pat_cols = {c["name"] for c in inspector.get_columns("patients")}
            pat_pk = "patient_id" if "patient_id" in pat_cols else "id"
            conflict = connection.execute(
                text(
                    f"SELECT p.{pat_pk} FROM patients AS p JOIN {table} AS v ON v.patient_id = p.{pat_pk} "
                    "WHERE v.facility_id IS DISTINCT FROM p.facility_id LIMIT 1"
                )
            ).first()
        else:
            conflict = None
    if conflict is not None:
        raise RuntimeError(
            "A patient identity is linked to multiple facilities; reviewed reconciliation is required."
        )


def _retire_study_code(connection) -> None:
    """Preserve legacy demo flags before removing the public study code."""
    is_sqlite = connection.dialect.name == "sqlite"
    inspector = sa_inspect(connection)
    case_tbl = "visits" if inspector.has_table("visits") else "studies"
    if not inspector.has_table(case_tbl):
        return
    if not is_sqlite:
        connection.exec_driver_sql(f"LOCK TABLE {case_tbl} IN ACCESS EXCLUSIVE MODE")
    columns = {column["name"] for column in inspector.get_columns(case_tbl)}
    case_pk = "visit_id" if "visit_id" in columns else "id"
    if "is_demo" not in columns:
        connection.exec_driver_sql(f"ALTER TABLE {case_tbl} ADD COLUMN is_demo BOOLEAN NOT NULL DEFAULT false")
    if "study_code" in columns:
        connection.exec_driver_sql(
            f"UPDATE {case_tbl} SET is_demo = true WHERE UPPER(study_code) LIKE '%DEMO%' OR {case_pk} LIKE 'demo-study-%'"
        )
        if is_sqlite:
            objects = connection.exec_driver_sql(
                "SELECT name, sql FROM sqlite_schema WHERE sql IS NOT NULL "
                f"AND NOT (type = 'table' AND name = '{case_tbl}')"
            )
            for name, sql in objects:
                if re.search(r"\bstudy_code\b", sql, re.IGNORECASE):
                    raise RuntimeError(f"Schema object {name} still references {case_tbl}.study_code")
            # SQLite otherwise refuses ALTER TABLE when it encounters an unrelated stale view.
            writable_schema = connection.exec_driver_sql("PRAGMA writable_schema").scalar_one()
            connection.exec_driver_sql("PRAGMA writable_schema = ON")
            try:
                connection.exec_driver_sql(f"ALTER TABLE {case_tbl} DROP COLUMN study_code")
            finally:
                connection.exec_driver_sql(f"PRAGMA writable_schema = {writable_schema}")
        else:
            connection.exec_driver_sql(f"ALTER TABLE {case_tbl} DROP COLUMN study_code")
    elif "is_demo" not in columns:
        connection.exec_driver_sql(f"UPDATE {case_tbl} SET is_demo = true WHERE {case_pk} LIKE 'demo-study-%'")


def _migrate_visit_numbers_on_connection(cursor: sqlite3.Cursor) -> None:
    """Backfill persistent six-digit encounter numbers and install uniqueness."""
    has_seq = cursor.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='visit_number_sequences'").fetchone()
    if not has_seq:
        cursor.execute(
            "CREATE TABLE IF NOT EXISTS visit_number_sequences ("
            "visit_number_sequence_id INTEGER PRIMARY KEY CHECK (visit_number_sequence_id = 1), "
            "next_value INTEGER NOT NULL CHECK (next_value BETWEEN 1 AND 1000000)"
            ")"
        )
    seq_cols = {row[1] for row in cursor.execute("PRAGMA table_info(visit_number_sequences)").fetchall()}
    seq_pk = "visit_number_sequence_id" if "visit_number_sequence_id" in seq_cols else "id"

    has_visits = cursor.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='visits'").fetchone()
    has_studies = cursor.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='studies'").fetchone()
    case_tbl = "visits" if has_visits else ("studies" if has_studies else None)
    if not case_tbl:
        return
    columns = {row[1] for row in cursor.execute(f"PRAGMA table_info({case_tbl})").fetchall()}
    case_pk = "visit_id" if "visit_id" in columns else "id"
    if "visit_no" not in columns:
        cursor.execute(f"ALTER TABLE {case_tbl} ADD COLUMN visit_no VARCHAR(6);")

    rows = cursor.execute(f"SELECT {case_pk}, visit_no FROM {case_tbl} ORDER BY {case_pk}").fetchall()
    used: set[str] = set()
    missing: list[str] = []
    for study_id, raw_visit_no in rows:
        if raw_visit_no in (None, ""):
            missing.append(study_id)
            continue
        visit_no = str(raw_visit_no)
        if len(visit_no) != 6 or not visit_no.isascii() or not visit_no.isdigit():
            raise RuntimeError("Stored Visit No is not a six-digit ASCII number; refusing to migrate.")
        if visit_no in used:
            raise RuntimeError("Duplicate Visit No exists; refusing to migrate silently.")
        used.add(visit_no)

    counter = cursor.execute(f"SELECT next_value FROM visit_number_sequences WHERE {seq_pk} = 1").fetchone()
    largest_used = max((int(value) for value in used), default=0)
    next_value = max(int(counter[0]) if counter else 1, largest_used + 1)
    for study_id in missing:
        if next_value > 999999:
            raise RuntimeError("The six-digit Visit No range cannot cover existing studies.")
        visit_no = f"{next_value:06d}"
        cursor.execute(f"UPDATE {case_tbl} SET visit_no = ? WHERE {case_pk} = ?", (visit_no, study_id))
        used.add(visit_no)
        next_value += 1

    if next_value > 1000000:
        raise RuntimeError("Visit No sequence state is outside the supported six-digit range.")
    if counter:
        cursor.execute(
            f"UPDATE visit_number_sequences SET next_value = ? WHERE {seq_pk} = 1",
            (next_value,),
        )
    else:
        cursor.execute(
            f"INSERT INTO visit_number_sequences ({seq_pk}, next_value) VALUES (1, ?)",
            (next_value,),
        )
    idx_name = "uq_visits_visit_no" if (case_tbl == "visits" and "visit_id" in columns) else "uq_studies_visit_no"
    cursor.execute(f"CREATE UNIQUE INDEX IF NOT EXISTS {idx_name} ON {case_tbl}(visit_no)")


_VISIT_COMPAT_COLUMNS = {
    "visit_updated_at": "TIMESTAMP",
}


def _check_visit_merge(execute, visit_columns: set[str]) -> None:
    """Refuse ambiguous historical data before changing the schema."""
    expected = {"id", "visit_code", "facility_id", "patient_id", "status", "is_locked", "created_at", "updated_at"}
    if visit_columns != expected:
        raise RuntimeError("Cannot merge visits: unexpected visits columns. Review the legacy schema before upgrading.")
    checks = (
        (
            "SELECT 1 FROM visits WHERE status IS NULL OR status NOT IN ('ACTIVE', 'COMPLETED', 'LOCKED')",
            "unknown visit status would be lost",
        ),
        (
            "SELECT 1 FROM visits v LEFT JOIN studies s ON s.visit_id = v.id GROUP BY v.id HAVING count(s.id) <> 1",
            "each existing visit must be linked to exactly one study",
        ),
        (
            "SELECT 1 FROM visits v JOIN studies linked ON linked.visit_id = v.id "
            "JOIN studies other ON other.visit_no = v.visit_code AND other.id <> linked.id",
            "a legacy visit code identifies a different study by its Visit No",
        ),
        (
            "SELECT 1 FROM studies s LEFT JOIN visits v ON v.id = s.visit_id "
            "WHERE s.visit_id IS NOT NULL AND v.id IS NULL",
            "some studies reference a missing visit",
        ),
        (
            "SELECT 1 FROM studies s JOIN visits v ON v.id = s.visit_id "
            "WHERE (s.facility_id <> v.facility_id) OR (s.patient_id <> v.patient_id)",
            "some visit and study facility or patient assignments disagree",
        ),
        (
            "SELECT 1 FROM studies s JOIN visits v ON v.id = s.visit_id "
            "WHERE v.status = 'COMPLETED' AND NOT v.is_locked "
            "AND s.status NOT IN ('REVIEWED', 'SIGNED_PRELIM', 'APPROVED', 'LOCKED')",
            "some completed visits have an unfinished study",
        ),
    )
    for query, reason in checks:
        if execute(query).fetchone():
            raise RuntimeError(f"Cannot merge visits: {reason}.")


_COPY_LEGACY_VISIT = """
    UPDATE studies AS s SET
        visit_updated_at = v.updated_at,
        facility_id = coalesce(s.facility_id, v.facility_id),
        patient_id = coalesce(s.patient_id, v.patient_id),
        status = CASE WHEN v.is_locked OR v.status = 'LOCKED' THEN 'LOCKED' ELSE s.status END
    FROM visits v WHERE s.visit_id = v.id
"""


def _merge_postgres_visits(connection) -> None:
    if not sa_inspect(connection).has_table("visits"):
        return
    connection.exec_driver_sql("LOCK TABLE visits, studies IN ACCESS EXCLUSIVE MODE")
    if not sa_inspect(connection).has_table("visits"):
        return
    _check_visit_merge(
        connection.exec_driver_sql, {column["name"] for column in sa_inspect(connection).get_columns("visits")}
    )
    for column, type_name in _VISIT_COMPAT_COLUMNS.items():
        connection.exec_driver_sql(f"ALTER TABLE studies ADD COLUMN {column} {type_name}")
    connection.exec_driver_sql(_COPY_LEGACY_VISIT)
    connection.exec_driver_sql("ALTER TABLE studies DROP COLUMN visit_id")
    connection.exec_driver_sql("DROP TABLE visits")


def _merge_sqlite_visits(connection: sqlite3.Connection) -> None:
    if not connection.execute("SELECT 1 FROM sqlite_schema WHERE type='table' AND name='visits'").fetchone():
        return
    if connection.in_transaction:
        raise RuntimeError("Visit migration needs a committed SQLite connection.")

    foreign_keys = connection.execute("PRAGMA foreign_keys").fetchone()[0]
    legacy_alter = connection.execute("PRAGMA legacy_alter_table").fetchone()[0]
    try:
        # A table rebuild with foreign-key actions enabled could delete child rows.
        connection.execute("PRAGMA foreign_keys=OFF")
        connection.execute("PRAGMA legacy_alter_table=ON")
        connection.execute("BEGIN IMMEDIATE")
        if not connection.execute("SELECT 1 FROM sqlite_schema WHERE type='table' AND name='visits'").fetchone():
            connection.rollback()
            return
        _check_visit_merge(connection.execute, {row[1] for row in connection.execute("PRAGMA table_xinfo(visits)")})
        if connection.execute(
            "SELECT 1 FROM sqlite_schema m JOIN pragma_foreign_key_list(m.name) f "
            "WHERE m.type='table' AND f.[table]='visits' "
            "AND NOT (m.name='studies' AND f.[from]='visit_id')"
        ).fetchone():
            raise RuntimeError("Cannot merge visits: another foreign key references visits.")
        for name, sql in connection.execute(
            "SELECT name,sql FROM sqlite_schema "
            "WHERE type IN ('view','trigger','index') AND sql IS NOT NULL "
            "AND NOT (type='index' AND tbl_name='visits')"
        ):
            if re.search(r"\b(?:visits|visit_id)\b", sql, re.IGNORECASE):
                raise RuntimeError(f"Cannot merge visits: {name} still references the old schema.")

        for column, type_name in _VISIT_COMPAT_COLUMNS.items():
            connection.execute(f"ALTER TABLE studies ADD COLUMN {column} {type_name}")
        connection.execute(_COPY_LEGACY_VISIT)
        ddl = connection.execute("SELECT sql FROM sqlite_schema WHERE name='studies'").fetchone()[0]
        ddl, renamed = re.subn(
            r'(?i)^CREATE TABLE (?:studies|"studies")(?=\s*\()',
            "CREATE TABLE studies__visit_merge",
            ddl,
            count=1,
        )
        ddl, removed = re.subn(
            r'(?i),\s*"?visit_id"?\s+VARCHAR\(36\)(?:\s+REFERENCES\s+visits\s*\(id\))?(?=\s*[,\)])',
            "",
            ddl,
            count=1,
        )
        ddl = re.sub(
            r'(?i),\s*FOREIGN KEY\s*\("?visit_id"?\)\s*REFERENCES\s+visits\s*\(id\)(?=\s*[,\)])',
            "",
            ddl,
            count=1,
        )
        if not renamed or not removed or re.search(r"\b(?:visits|visit_id)\b", ddl, re.IGNORECASE):
            raise RuntimeError("Cannot safely remove the SQLite studies.visit_id declaration.")

        columns = ", ".join(
            _quote_sqlite_identifier(name)
            for (name,) in connection.execute("SELECT name FROM pragma_table_info('studies') WHERE name <> 'visit_id'")
        )
        objects = connection.execute(
            "SELECT sql FROM sqlite_schema WHERE tbl_name='studies' AND type IN ('index','trigger') AND sql IS NOT NULL"
        ).fetchall()
        connection.execute(ddl)
        connection.execute(f"INSERT INTO studies__visit_merge ({columns}) SELECT {columns} FROM studies")
        connection.execute("DROP TABLE studies")
        connection.execute("ALTER TABLE studies__visit_merge RENAME TO studies")
        for (sql,) in objects:
            connection.execute(sql)
        connection.execute("DROP TABLE visits")
        if connection.execute("PRAGMA foreign_key_check").fetchone():
            raise RuntimeError("Visit migration would leave an invalid foreign key.")
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.execute(f"PRAGMA foreign_keys={foreign_keys}")
        connection.execute(f"PRAGMA legacy_alter_table={legacy_alter}")


def _migrate_idempotency_ca_benh_tren_ket_noi(cursor: sqlite3.Cursor) -> None:
    """Add durable, unique intake retry identifiers to existing SQLite databases."""
    has_visits = cursor.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='visits'").fetchone()
    has_studies = cursor.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='studies'").fetchone()
    case_tbl = "visits" if has_visits else ("studies" if has_studies else None)
    if not case_tbl:
        return
    columns = {row[1] for row in cursor.execute(f"PRAGMA table_info({case_tbl})").fetchall()}
    if "idempotency_key_digest" not in columns:
        cursor.execute(f"ALTER TABLE {case_tbl} ADD COLUMN idempotency_key_digest VARCHAR(64);")
    if "idempotency_request_digest" not in columns:
        cursor.execute(f"ALTER TABLE {case_tbl} ADD COLUMN idempotency_request_digest VARCHAR(64);")
    idx_name = "uq_visits_idempotency_key_digest" if (case_tbl == "visits" and "visit_id" in columns) else "uq_studies_idempotency_key_digest"
    cursor.execute(
        f"CREATE UNIQUE INDEX IF NOT EXISTS {idx_name} ON {case_tbl}(idempotency_key_digest)"
    )


def _migrate_idempotency_tai_len_anh_tren_ket_noi(cursor: sqlite3.Cursor) -> None:
    """Add durable, unique upload retry identifiers to existing SQLite databases."""
    columns = {row[1] for row in cursor.execute("PRAGMA table_info(images)").fetchall()}
    if "upload_idempotency_key_digest" not in columns:
        cursor.execute("ALTER TABLE images ADD COLUMN upload_idempotency_key_digest VARCHAR(64);")
    if "upload_idempotency_request_digest" not in columns:
        cursor.execute("ALTER TABLE images ADD COLUMN upload_idempotency_request_digest VARCHAR(64);")
    cursor.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_images_upload_idempotency_key_digest "
        "ON images(upload_idempotency_key_digest)"
    )


def _migrate_vong_doi_chat_luong_anh_tren_ket_noi(cursor: sqlite3.Cursor) -> None:
    """Add default-safe quality and replacement metadata to existing image tables."""
    columns = {row[1] for row in cursor.execute("PRAGMA table_info(images)").fetchall()}
    img_pk = "image_id" if "image_id" in columns else "id"
    if "quality_status" not in columns:
        cursor.execute("ALTER TABLE images ADD COLUMN quality_status VARCHAR(24) NOT NULL DEFAULT 'PENDING_REVIEW'")
    if "quality_reason" not in columns:
        cursor.execute("ALTER TABLE images ADD COLUMN quality_reason VARCHAR(240)")
    if "replaces_image_id" not in columns:
        cursor.execute(f"ALTER TABLE images ADD COLUMN replaces_image_id VARCHAR(36) REFERENCES images({img_pk})")
    # Lineage lookups use uq_images_replacement_target (created by the ORM / schema normalization).


def _migrate_idempotency_du_doan_tren_ket_noi(cursor: sqlite3.Cursor) -> None:
    """Add durable, unique prediction retry identifiers to existing SQLite databases."""
    columns = {row[1] for row in cursor.execute("PRAGMA table_info(predictions)").fetchall()}
    if not columns:
        return
    if "idempotency_key_digest" not in columns:
        cursor.execute("ALTER TABLE predictions ADD COLUMN idempotency_key_digest VARCHAR(64);")
    if "idempotency_request_digest" not in columns:
        cursor.execute("ALTER TABLE predictions ADD COLUMN idempotency_request_digest VARCHAR(64);")
    if "response_extras_json" not in columns:
        cursor.execute("ALTER TABLE predictions ADD COLUMN response_extras_json JSON;")
    cursor.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_predictions_idempotency_key_digest ON predictions(idempotency_key_digest)"
    )


def _scrub_client_upload_filenames(cursor: sqlite3.Cursor) -> None:
    """Replace legacy client filenames and remove them from upload audit details."""
    image_table = ImageModel.__table__.name
    img_pk = ImageModel.__table__.primary_key.columns[0].name
    filename_column = "ten_tep"
    image_columns = {row[1] for row in cursor.execute(f'PRAGMA table_info("{image_table}")')}
    if {img_pk, filename_column} <= image_columns:
        rows = cursor.execute(f'SELECT "{img_pk}", "{filename_column}" FROM "{image_table}"').fetchall()
        for ma_anh, filename in rows:
            extension = os.path.splitext(str(filename or ""))[1].lower()
            if extension not in {".png", ".jpg", ".jpeg", ".dcm"}:
                extension = ""
            try:
                filename_stem = str(uuid.UUID(str(ma_anh)))
            except (AttributeError, TypeError, ValueError):
                filename_stem = hashlib.sha256(str(ma_anh).encode("utf-8")).hexdigest()
            sanitized_filename = f"{filename_stem}{extension}"
            if filename != sanitized_filename:
                cursor.execute(
                    f'UPDATE "{image_table}" SET "{filename_column}" = ? WHERE "{img_pk}" = ?',
                    (sanitized_filename, ma_anh),
                )

    audit_table = AuditLogModel.__table__.name
    audit_pk = AuditLogModel.__table__.primary_key.columns[0].name
    action_column, details_column = "loai_hanh_dong", "chi_tiet_json"
    audit_columns = {row[1] for row in cursor.execute(f'PRAGMA table_info("{audit_table}")')}
    if not {audit_pk, action_column, details_column} <= audit_columns:
        return
    audit_rows = cursor.execute(
        f'SELECT "{audit_pk}", "{details_column}" FROM "{audit_table}" '
        f'WHERE "{action_column}" = \'UPLOAD_IMAGE\' AND "{details_column}" IS NOT NULL'
    ).fetchall()
    audit_updates = []
    for audit_id, raw_details in audit_rows:
        try:
            details = json.loads(raw_details)
        except (TypeError, UnicodeDecodeError, json.JSONDecodeError):
            # Keep the audit event envelope, but clear an opaque payload that cannot
            # be inspected for a legacy client-supplied filename.
            audit_updates.append((None, audit_id))
            continue
        if isinstance(details, dict) and "filename" in details:
            details.pop("filename")
            audit_updates.append((json.dumps(details, ensure_ascii=False), audit_id))

    if audit_updates:
        # The caller holds an IMMEDIATE transaction. Restore the application
        # trigger before commit so other connections cannot change audit rows.
        for trigger in (
            "trg_audit_logs_no_update",
            "trg_nhat_ky_kiem_toan_no_update",
            "trg_nhat_ky_kiem_toan_khong_cap_nhat",
        ):
            cursor.execute(f'DROP TRIGGER IF EXISTS "{trigger}"')
        cursor.executemany(
            f'UPDATE "{audit_table}" SET "{details_column}" = ? WHERE "{audit_pk}" = ?',
            audit_updates,
        )
        if audit_table == "nhat_ky_kiem_toan":
            from backend.db.schema_normalization import TRIGGER_TIENG_VIET

            for statement in TRIGGER_TIENG_VIET:
                if " ON nhat_ky_kiem_toan" in statement:
                    cursor.execute(statement.replace("CREATE TRIGGER ", "CREATE TRIGGER IF NOT EXISTS ", 1))
        else:
            _ensure_audit_immutability(cursor.connection)


def _migrate_exam_status(connection) -> None:
    """Reuse studies.status for the exam and keep the existing report workflow evidence."""
    inspector = sa_inspect(connection)
    case_tbl = "visits" if inspector.has_table("visits") else "studies"
    if not inspector.has_table(case_tbl):
        return
    if connection.dialect.name == "postgresql":
        connection.exec_driver_sql(f"LOCK TABLE {case_tbl} IN ACCESS EXCLUSIVE MODE")
    columns = {column["name"] for column in inspector.get_columns(case_tbl)}
    if "report_status" in columns:
        return

    unexpected = connection.exec_driver_sql(
        f"SELECT 1 FROM {case_tbl} WHERE status IS NULL OR status NOT IN ({_SQL_TRANG_THAI_BAO_CAO}) LIMIT 1"
    ).first()
    if unexpected:
        raise RuntimeError("Cannot migrate exam status: an unknown legacy study status requires review.")

    connection.exec_driver_sql(f"ALTER TABLE {case_tbl} RENAME COLUMN status TO report_status")
    if "exam_status" in columns:
        connection.exec_driver_sql(f"ALTER TABLE {case_tbl} RENAME COLUMN exam_status TO status")
        connection.exec_driver_sql("DROP INDEX IF EXISTS ix_studies_facility_assignee_exam_status")
    else:
        connection.exec_driver_sql(
            f"ALTER TABLE {case_tbl} ADD COLUMN status VARCHAR(30) NOT NULL DEFAULT 'WAITING' "
            f"CONSTRAINT ck_studies_exam_status CHECK (status IN ({_SQL_TRANG_THAI_CA_CHUP}))"
        )
    if connection.dialect.name == "postgresql":
        connection.exec_driver_sql(f"ALTER TABLE {case_tbl} ALTER COLUMN report_status SET DEFAULT 'PENDING'")
    for name, fields in {
        "ix_studies_facility_status_created": "facility_id, status, created_at",
        "ix_studies_facility_assignee_status": "facility_id, assignee_id, status",
    }.items():
        connection.exec_driver_sql(f"DROP INDEX IF EXISTS {name}")
        connection.exec_driver_sql(f"CREATE INDEX {name} ON {case_tbl} ({fields})")
    if "exam_status" in columns:
        return

    metadata = MetaData()
    visits = Table(case_tbl, metadata, autoload_with=connection, resolve_fks=False)
    images = Table("images", metadata, autoload_with=connection, resolve_fks=False)
    reviews = Table("reviews", metadata, autoload_with=connection, resolve_fks=False)
    visit_pk_col = visits.c.visit_id if "visit_id" in {c.name for c in visits.columns} else visits.c.id
    img_pk_col = images.c.image_id if "image_id" in {c.name for c in images.columns} else images.c.id
    rev_pk_col = reviews.c.review_id if "review_id" in {c.name for c in reviews.columns} else reviews.c.id
    image_visit = images.c.get("visit_id", images.c.get("study_id"))
    reviewer = reviews.c.get("doctor_user_id", reviews.c.get("doctor_id"))
    rows = connection.execute(
        select(
            visit_pk_col.label("id"),
            visits.c.report_status,
            visits.c.ovary_side,
            img_pk_col.label("image_id"),
            images.c.laterality,
            reviewer.label("doctor_id"),
            reviews.c.hitl_feedback,
        )
        .select_from(
            visits.outerjoin(images, image_visit == visit_pk_col).outerjoin(reviews, reviews.c.image_id == img_pk_col)
        )
        .order_by(visit_pk_col, img_pk_col, reviews.c.created_at.desc().nulls_last(), rev_pk_col.desc())
    )
    from itertools import groupby

    updates = []
    unresolved = 0
    for study_id, study_rows in groupby(rows, key=lambda row: row.id):
        images = []
        has_progress = False
        for _, image_rows in groupby(study_rows, key=lambda row: row.image_id):
            history = list(image_rows)
            images.append(history[0])
            has_progress = has_progress or any(
                has_completed_review(row.doctor_id, row.hitl_feedback) for row in history
            )
        report_status, side = images[0].report_status, images[0].ovary_side
        reviewed = [row for row in images if has_completed_review(row.doctor_id, row.hitl_feedback)]
        full_review = len(reviewed) == len(images) and (
            side != "BOTH" or {"L", "R"}.issubset(row.laterality for row in reviewed)
        )
        if report_status in REPORT_REVIEWED_STATUSES and full_review:
            updates.append({"study_id": study_id, "exam_status": ExamStatus.COMPLETED})
        elif has_progress:
            updates.append({"study_id": study_id, "exam_status": ExamStatus.IN_PROGRESS})
        elif any(row.image_id for row in images) or report_status != "PENDING":
            unresolved += 1
    case_pk = "visit_id" if "visit_id" in {col.name for col in visits.columns} else "id"
    if updates:
        connection.execute(text(f"UPDATE {case_tbl} SET status = :exam_status WHERE {case_pk} = :study_id"), updates)
    if unresolved:
        logging.getLogger(__name__).warning("Legacy exam progress needs reconciliation for %s studies", unresolved)


def _validate_study_domains(connection: sqlite3.Connection) -> None:
    """Refuse to upgrade study rows outside the domains the rebuilt CHECK constraints enforce."""
    has_visits = connection.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='visits'").fetchone()
    has_studies = connection.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='studies'").fetchone()
    case_tbl = "visits" if has_visits else ("studies" if has_studies else None)
    if not case_tbl:
        return
    columns = {row[1] for row in connection.execute(f"PRAGMA table_info({case_tbl})")}
    case_pk = "visit_id" if "visit_id" in columns else "id"
    domains = {"ovary_side": _SQL_BEN_BUONG_TRUNG_CA_CHUP, "contralateral_status": _SQL_TRANG_THAI_DOI_BEN}
    if "report_status" in columns:
        domains.update(status=_SQL_TRANG_THAI_CA_CHUP, report_status=_SQL_TRANG_THAI_BAO_CAO)
    else:
        domains["status"] = _SQL_TRANG_THAI_BAO_CAO

    def invalid_values(prefix=""):
        return " OR ".join(
            f"{prefix}{column} IS NULL OR {prefix}{column} NOT IN ({values})" for column, values in domains.items()
        )

    invalid_row = connection.execute(
        f"SELECT {case_pk} FROM {case_tbl} WHERE {invalid_values()} ORDER BY {case_pk} LIMIT 1"
    ).fetchone()
    if invalid_row:
        raise RuntimeError(
            "Study rows contain unsupported study status, side, or contralateral status; refusing to migrate."
        )


def _migrate_study_contralateral_constraint(connection: sqlite3.Connection) -> bool:
    """Rebuild an older SQLite studies table whose CHECK omits surgical absence."""
    row = connection.execute("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'studies'").fetchone()
    table_sql = row[0] if row else None
    if not table_sql or "SURGICALLY_ABSENT" in table_sql.upper():
        return False

    status_check = re.compile(r"(?is)(\bcontralateral_status\s+IN\s*\()([^)]*)(\))")
    if not status_check.search(table_sql):
        return False
    table_name = re.compile(
        r"(?is)^(\s*CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?)(?:\"studies\"|`studies`|\[studies\]|studies)(?=\s|\()"
    )
    migrated_sql, table_matches = table_name.subn(
        lambda match: f'{match.group(1)}"studies__contralateral_migration"',
        table_sql,
        count=1,
    )
    if table_matches != 1:
        raise RuntimeError("Could not prepare the studies table for contralateral status migration.")
    migrated_sql, status_matches = status_check.subn(
        lambda match: f"{match.group(1)}{match.group(2)}, 'SURGICALLY_ABSENT'{match.group(3)}",
        migrated_sql,
        count=1,
    )
    if status_matches != 1:
        raise RuntimeError("Could not extend the studies contralateral status constraint.")

    foreign_keys_enabled = bool(connection.execute("PRAGMA foreign_keys").fetchone()[0])
    indexes = connection.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'index' AND tbl_name = 'studies' AND sql IS NOT NULL ORDER BY name"
    ).fetchall()
    triggers = connection.execute(
        "SELECT name, sql FROM sqlite_master WHERE type = 'trigger' AND tbl_name = 'studies' "
        "AND sql IS NOT NULL ORDER BY name"
    ).fetchall()
    if connection.in_transaction:
        raise RuntimeError("Contralateral status migration requires a committed SQLite connection.")

    try:
        connection.execute("PRAGMA foreign_keys = OFF")
        connection.execute("BEGIN IMMEDIATE")
        connection.execute(migrated_sql)
        connection.execute('INSERT INTO "studies__contralateral_migration" SELECT * FROM "studies"')
        connection.execute("DROP TABLE studies")
        connection.execute('ALTER TABLE "studies__contralateral_migration" RENAME TO studies')
        for (index_sql,) in indexes:
            connection.execute(index_sql)
        for trigger_name, trigger_sql in triggers:
            if trigger_name not in {"trg_studies_domain_insert", "trg_studies_domain_update"}:
                connection.execute(trigger_sql)
        _validate_study_domains(connection)
        violations = connection.execute("PRAGMA foreign_key_check").fetchall()
        if violations:
            raise RuntimeError("Contralateral status migration would violate existing foreign keys.")
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        if foreign_keys_enabled:
            connection.execute("PRAGMA foreign_keys = ON")

    return True


def _sha256_tep(duong_dan) -> str | None:
    try:
        with open(duong_dan, "rb") as tep:
            return hashlib.file_digest(tep, "sha256").hexdigest()
    except (OSError, TypeError, ValueError):
        return None


def _phan_loai_file_hash_anh(rows) -> tuple[list[tuple[str, str]], list[str]]:
    """Classify legacy (id, study_id, filename, raw_path, file_hash, source_content_sha256) rows.

    Returns (backfill, problems). backfill holds (sha, id) pairs verified against the stored file;
    problems lists ids whose hashes cannot be reconciled, in which case file_hash must be kept.
    """
    claimed = {(study_id, sha) for _, study_id, _, _, _, sha in rows if sha}
    backfill: list[tuple[str, str]] = []
    problems: list[str] = []
    for ma_anh, study_id, ten_tep, duong_dan, file_hash, sha in rows:
        if not file_hash or file_hash == sha:
            continue
        if _sha256_tep(duong_dan) != file_hash:
            problems.append(ma_anh)
        elif any(str(value or "").lower().endswith(".dcm") for value in (ten_tep, duong_dan)):
            # DICOM: file_hash is the sanitized stored bytes, recomputable from disk; the
            # original-upload hash is either already set or unknowable, never guessed.
            continue
        elif sha or (study_id, file_hash) in claimed:
            problems.append(ma_anh)
        else:
            backfill.append((file_hash, ma_anh))
            claimed.add((study_id, file_hash))
    return backfill, problems


def _migrate_fold_image_file_hash(connection: sqlite3.Connection) -> bool:
    """Fold legacy hinh_anh.file_hash into ma_bam_noi_dung_sha256, then rebuild the table.

    The column is kept untouched (and logged) unless every row is verifiable.
    """
    model_table = ImageModel.__table__
    table_name = model_table.name
    columns = [row[1] for row in connection.execute(f'PRAGMA table_info("{table_name}")')]
    if "file_hash" not in columns:
        return False
    log = logging.getLogger(__name__)
    model_columns = [col.name for col in model_table.columns]
    if set(columns) - {"file_hash"} != set(model_columns):
        log.warning("hinh_anh has columns outside the model; keeping legacy file_hash untouched.")
        return False
    case_fk_col = "ca_kham_id"
    img_pk_col = model_table.primary_key.columns[0].name
    rows = connection.execute(
        f'SELECT "{img_pk_col}", "{case_fk_col}", "ten_tep", "duong_dan_goc", '
        f'"file_hash", "ma_bam_noi_dung_sha256" FROM "{table_name}"'
    ).fetchall()
    backfill, problems = _phan_loai_file_hash_anh(rows)
    if problems:
        log.warning(
            "Keeping hinh_anh.file_hash: %d image rows need manual hash review: %s",
            len(problems),
            ", ".join(problems[:20]),
        )
        return False
    if connection.in_transaction:
        raise RuntimeError("Image hash migration requires a committed SQLite connection.")

    from sqlalchemy.dialects import sqlite as sqlite_dialect

    dialect = sqlite_dialect.dialect()
    metadata = MetaData()
    for table in Base.metadata.sorted_tables:
        if table is not model_table:
            table.to_metadata(metadata)
    temporary_name = f"{table_name}__file_hash_migration"
    create_sql = str(CreateTable(model_table.to_metadata(metadata, name=temporary_name)).compile(dialect=dialect))
    # to_metadata retargets the self-FK (replaces_image_id) at the temporary name; point it back.
    create_sql = create_sql.replace(f"REFERENCES {temporary_name} (", f"REFERENCES {table_name} (")
    if temporary_name in create_sql.split("(", 1)[1]:
        raise RuntimeError("Image hash migration could not build the replacement hinh_anh table.")
    saved_objects = connection.execute(
        "SELECT type, name, sql FROM sqlite_master WHERE tbl_name = ? "
        "AND type IN ('index', 'trigger') AND sql IS NOT NULL ORDER BY type, name",
        (table_name,),
    ).fetchall()
    model_index_names = {index.name for index in model_table.indexes}
    column_list = ", ".join(_quote_sqlite_identifier(column) for column in model_columns)
    foreign_keys_enabled = bool(connection.execute("PRAGMA foreign_keys").fetchone()[0])
    legacy_alter_table = int(connection.execute("PRAGMA legacy_alter_table").fetchone()[0])
    try:
        # FKs off so dropping the parent table cannot cascade into predictions/reviews.
        connection.execute("PRAGMA foreign_keys = OFF")
        connection.execute("PRAGMA legacy_alter_table = ON")
        connection.execute("BEGIN IMMEDIATE")
        connection.executemany(
            f'UPDATE "{table_name}" SET "ma_bam_noi_dung_sha256" = ? '
            f'WHERE "{img_pk_col}" = ? AND "ma_bam_noi_dung_sha256" IS NULL',
            backfill,
        )
        connection.execute(create_sql)
        connection.execute(
            f'INSERT INTO "{temporary_name}" ({column_list}) SELECT {column_list} FROM "{table_name}"'
        )
        connection.execute(f'DROP TABLE "{table_name}"')
        connection.execute(f'ALTER TABLE "{temporary_name}" RENAME TO "{table_name}"')
        for index in model_table.indexes:
            connection.execute(str(CreateIndex(index).compile(dialect=dialect)))
        for object_type, object_name, object_sql in saved_objects:
            if (object_type == "index" and object_name in model_index_names) or "file_hash" in object_sql:
                continue
            connection.execute(object_sql)
        if connection.execute(f'SELECT COUNT(*) FROM "{table_name}"').fetchone()[0] != len(rows):
            raise RuntimeError("Image hash migration changed the number of image rows.")
        if connection.execute("PRAGMA foreign_key_check").fetchall():
            raise RuntimeError("Image hash migration would violate existing foreign keys.")
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.execute(f"PRAGMA legacy_alter_table = {legacy_alter_table}")
        if foreign_keys_enabled:
            connection.execute("PRAGMA foreign_keys = ON")
    log.info("Folded hinh_anh.file_hash into ma_bam_noi_dung_sha256 (%d rows backfilled).", len(backfill))
    return True


def _fold_image_file_hash_postgres(engine) -> None:
    table = ImageModel.__table__
    table_name = table.name
    image_id = table.primary_key.columns[0].name
    case_id = "ca_kham_id"
    source_hash = "ma_bam_noi_dung_sha256"
    with engine.begin() as connection:
        if not any(column["name"] == "file_hash" for column in sa_inspect(connection).get_columns(table_name)):
            return
        rows = connection.execute(
            text(
                f'SELECT "{image_id}", "{case_id}", "ten_tep", "duong_dan_goc", '
                f'"file_hash", "{source_hash}" FROM "{table_name}"'
            )
        ).all()
        backfill, problems = _phan_loai_file_hash_anh(rows)
        if problems:
            logging.getLogger(__name__).warning(
                "Keeping hinh_anh.file_hash: %d image rows need manual hash review: %s",
                len(problems),
                ", ".join(problems[:20]),
            )
            return
        for sha, ma_anh in backfill:
            connection.execute(
                text(
                    f'UPDATE "{table_name}" SET "{source_hash}" = :sha '
                    f'WHERE "{image_id}" = :id AND "{source_hash}" IS NULL'
                ),
                {"sha": sha, "id": ma_anh},
            )
        connection.execute(text(f"ALTER TABLE {table_name} DROP CONSTRAINT IF EXISTS uq_hinh_anh_ca_kham_file_hash"))
        connection.execute(text("DROP INDEX IF EXISTS uq_study_file_hash"))
        connection.execute(text("DROP INDEX IF EXISTS uq_visit_file_hash"))
        connection.execute(text(f'ALTER TABLE "{table_name}" DROP COLUMN "file_hash"'))


def _migrate_toan_ven_tham_chieu_tren_ket_noi(connection) -> None:
    """Add review/HITL reference constraints without silently discarding legacy rows."""
    if connection.exec_driver_sql("PRAGMA foreign_keys").scalar_one() != 1:
        raise RuntimeError("SQLite foreign key enforcement is disabled")

    if not sa_inspect(connection).has_table("predictions"):
        return

    pred_cols = {column["name"] for column in sa_inspect(connection).get_columns("predictions")}
    img_cols = {column["name"] for column in sa_inspect(connection).get_columns("images")}
    pred_pk = "prediction_id" if "prediction_id" in pred_cols else "id"
    img_pk = "image_id" if "image_id" in img_cols else "id"
    prediction_table = PredictionModel.__table__
    from backend.db.schema_normalization import COT_NGHI_HUU, INDEX_NGHI_HUU
    pred_retired = pred_cols & set(COT_NGHI_HUU.get("predictions", ()))
    table_aliases = {
        "predictions": {"prediction_id": "id"},
        "reviews": {
            "review_id": "id",
            "ground_truth_confirmed_by_user_id": "ground_truth_confirmed_by",
        },
        "hitl_events": {"hitl_event_id": "id", "hitl_session_id": "session_id"},
    }
    pred_aliases = table_aliases["predictions"]
    _add_missing_nullable_columns(
        connection, prediction_table, retired_columns=pred_retired, column_aliases=pred_aliases
    )
    if not _has_foreign_key(connection, "predictions", ("image_id",), "images", (img_pk,)) or pred_pk == "id":
        _rebuild_sqlite_table(
            connection,
            "predictions",
            prediction_table,
            retired_columns=pred_retired,
            retired_indexes=INDEX_NGHI_HUU,
            column_aliases=pred_aliases,
        )
        pred_pk = "prediction_id"
    if not _has_foreign_key(connection, "predictions", ("image_id",), "images", (img_pk,)):
        raise RuntimeError("Could not add the prediction-to-image foreign key")

    _dam_bao_khoa_tham_chieu_du_doan(connection)
    prediction_violations = connection.exec_driver_sql("PRAGMA foreign_key_check(predictions)").all()
    if prediction_violations:
        raise RuntimeError("Prediction rows contain invalid image references")

    child_tables = (
        (
            ReviewModel.__table__,
            (
                (("image_id",), "images", (img_pk,)),
                (("prediction_id", "image_id"), "predictions", (pred_pk, "image_id")),
            ),
        ),
        (
            HITLEventModel.__table__,
            (
                (("image_id",), "images", (img_pk,)),
                (("prediction_id", "image_id"), "predictions", (pred_pk, "image_id")),
            ),
        ),
    )

    for table, expected_foreign_keys in child_tables:
        if not sa_inspect(connection).has_table(table.name):
            continue
        quoted = _quote_sqlite_identifier(table.name)
        existing = {row[1] for row in connection.exec_driver_sql(f"PRAGMA table_info({quoted})")}
        retired = existing & set(COT_NGHI_HUU.get(table.name, ()))
        aliases = table_aliases.get(table.name, {})
        _add_missing_nullable_columns(connection, table, retired_columns=retired, column_aliases=aliases)
        missing = [
            foreign_key
            for foreign_key in expected_foreign_keys
            if not _has_foreign_key(connection, table.name, *foreign_key)
        ]
        needs_rename = any(new_col not in existing and old_col in existing for new_col, old_col in aliases.items())
        if (missing or needs_rename) and table.name == "reviews" and "doctor_id" in retired:
            _migrate_legacy_reviewer(connection)
        if missing or needs_rename:
            _rebuild_sqlite_table(
                connection,
                table.name,
                table,
                retired_columns=retired,
                retired_indexes=INDEX_NGHI_HUU,
                column_aliases=aliases,
            )
        if any(not _has_foreign_key(connection, table.name, *foreign_key) for foreign_key in expected_foreign_keys):
            raise RuntimeError(f"Could not add required foreign keys to {table.name}")
        violations = connection.exec_driver_sql(
            f"PRAGMA foreign_key_check({_quote_sqlite_identifier(table.name)})"
        ).all()
        if violations:
            raise RuntimeError(f"{table.name} contains invalid references")

    _ensure_hitl_event_study_guards(connection)


def _migrate_legacy_reviewer(connection) -> None:
    """Resolve a retired author ID only when it identifies one local account."""
    user_cols = {column["name"] for column in sa_inspect(connection).get_columns("users")}
    img_cols = {column["name"] for column in sa_inspect(connection).get_columns("images")}
    visit_cols = {column["name"] for column in sa_inspect(connection).get_columns("visits")}
    user_pk = "user_id" if "user_id" in user_cols else "id"
    img_pk = "image_id" if "image_id" in img_cols else "id"
    visit_pk = "visit_id" if "visit_id" in visit_cols else "id"
    username_clause = " OR u.username = reviews.doctor_id" if "username" in user_cols else ""
    local_match = f"""
        SELECT u.{user_pk} FROM users u
        JOIN images i ON i.{img_pk} = reviews.image_id
        JOIN visits v ON v.{visit_pk} = i.visit_id AND v.facility_id = u.facility_id
        WHERE u.{user_pk} = reviews.doctor_id{username_clause}
    """
    known = "doctor_id IS NOT NULL AND doctor_id NOT IN ('', 'UNVERIFIED_REVIEWER')"
    unresolved = connection.exec_driver_sql(f"""
        SELECT 1 FROM reviews WHERE {known}
        AND ((SELECT count(*) FROM ({local_match})) <> 1
             OR (doctor_user_id IS NOT NULL AND doctor_user_id IS NOT ({local_match})))
        LIMIT 1
    """).first()
    if unresolved:
        raise RuntimeError("Legacy review authorship requires reconciliation before reference migration")
    connection.exec_driver_sql(f"""
        UPDATE reviews SET doctor_user_id = ({local_match})
        WHERE {known} AND doctor_user_id IS NULL
    """)


IMAGE_LINEAGE_TRIGGERS_SQLITE = (
    "CREATE TRIGGER IF NOT EXISTS trg_images_active_limit_insert "
    "BEFORE INSERT ON images WHEN NEW.replaces_image_id IS NULL AND ("
    "SELECT COUNT(*) FROM images AS current_image WHERE current_image.study_id = NEW.study_id "
    "AND NOT EXISTS (SELECT 1 FROM images AS replacement WHERE replacement.replaces_image_id = current_image.id)"
    ") >= 2 BEGIN SELECT RAISE(ABORT, 'A study may contain at most two active images.'); END",
    "CREATE TRIGGER IF NOT EXISTS trg_images_replacement_insert "
    "BEFORE INSERT ON images WHEN NEW.replaces_image_id IS NOT NULL AND NOT EXISTS ("
    "SELECT 1 FROM images AS replaced WHERE replaced.id = NEW.replaces_image_id "
    "AND replaced.study_id = NEW.study_id AND replaced.quality_status = 'NEEDS_REUPLOAD' "
    "AND NOT EXISTS (SELECT 1 FROM images AS prior_replacement WHERE prior_replacement.replaces_image_id = replaced.id)"
    ") BEGIN SELECT RAISE(ABORT, 'Replacement must target an unreplaced NEEDS_REUPLOAD image in the same study.'); END",
    "CREATE TRIGGER IF NOT EXISTS trg_images_lineage_immutable "
    "BEFORE UPDATE OF study_id, replaces_image_id ON images "
    "WHEN NEW.study_id IS NOT OLD.study_id OR NEW.replaces_image_id IS NOT OLD.replaces_image_id "
    "BEGIN SELECT RAISE(ABORT, 'Image study and replacement lineage are immutable.'); END",
)


HITL_STUDY_GUARD_TRIGGERS_SQLITE = (
    "CREATE TRIGGER IF NOT EXISTS trg_hitl_event_visit_match_insert "
    "BEFORE INSERT ON hitl_events WHEN NOT EXISTS ("
    "SELECT 1 FROM hitl_sessions AS session "
    "JOIN images AS image ON image.visit_id = session.visit_id "
    "WHERE session.hitl_session_id = NEW.hitl_session_id AND image.image_id = NEW.image_id) "
    "BEGIN SELECT RAISE(ABORT, 'HITL image must belong to the session visit'); END",
    "CREATE TRIGGER IF NOT EXISTS trg_hitl_event_visit_match_update "
    "BEFORE UPDATE OF hitl_session_id, image_id ON hitl_events WHEN NOT EXISTS ("
    "SELECT 1 FROM hitl_sessions AS session "
    "JOIN images AS image ON image.visit_id = session.visit_id "
    "WHERE session.hitl_session_id = NEW.hitl_session_id AND image.image_id = NEW.image_id) "
    "BEGIN SELECT RAISE(ABORT, 'HITL image must belong to the session visit'); END",
    "CREATE TRIGGER IF NOT EXISTS trg_hitl_session_visit_guard "
    "BEFORE UPDATE OF visit_id ON hitl_sessions WHEN EXISTS ("
    "SELECT 1 FROM hitl_events AS event "
    "JOIN images AS image ON image.image_id = event.image_id "
    "WHERE event.hitl_session_id = OLD.hitl_session_id AND image.visit_id <> NEW.visit_id) "
    "BEGIN SELECT RAISE(ABORT, 'HITL session visit is referenced by events'); END",
    # images.visit_id is frozen by trg_images_lineage_immutable, so no image-side guard is needed.
)


def _ensure_hitl_event_study_guards(connection) -> None:
    raw_conn = connection.connection.driver_connection if hasattr(connection, "connection") else connection
    cursor = raw_conn.cursor()
    tables = {r[0] for r in cursor.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    if not {"hitl_events", "hitl_sessions", "images"}.issubset(tables):
        return
    img_cols = {r[1] for r in cursor.execute("PRAGMA table_info(images)").fetchall()}
    sess_cols = {r[1] for r in cursor.execute("PRAGMA table_info(hitl_sessions)").fetchall()}
    evt_cols = {r[1] for r in cursor.execute("PRAGMA table_info(hitl_events)").fetchall()}
    if "visit_id" not in img_cols:
        return
    img_pk = "image_id" if "image_id" in img_cols else "id"
    sess_pk = "hitl_session_id" if "hitl_session_id" in sess_cols else "id"
    evt_pk = "hitl_event_id" if "hitl_event_id" in evt_cols else "id"
    evt_sess_fk = "hitl_session_id" if "hitl_session_id" in evt_cols else "session_id"

    mismatch = connection.exec_driver_sql(
        f"SELECT event.{evt_pk} FROM hitl_events AS event "
        f"JOIN hitl_sessions AS session ON session.{sess_pk} = event.{evt_sess_fk} "
        f"JOIN images AS image ON image.{img_pk} = event.image_id "
        "WHERE session.visit_id <> image.visit_id LIMIT 1"
    ).first()
    if mismatch:
        raise RuntimeError("HITL events contain an image from a different visit than their session")

    for old_name in (
        "trg_hitl_event_study_match_insert",
        "trg_hitl_event_study_match_update",
        "trg_hitl_session_study_guard",
        "trg_hitl_event_visit_match_insert",
        "trg_hitl_event_visit_match_update",
        "trg_hitl_session_visit_guard",
    ):
        connection.exec_driver_sql(f'DROP TRIGGER IF EXISTS "{old_name}"')

    for statement in HITL_STUDY_GUARD_TRIGGERS_SQLITE:
        if evt_sess_fk != "hitl_session_id" or img_pk != "image_id" or sess_pk != "hitl_session_id":
            statement = (
                statement
                .replace("trg_hitl_event_visit_match_insert", "trg_hitl_event_study_match_insert")
                .replace("trg_hitl_event_visit_match_update", "trg_hitl_event_study_match_update")
                .replace("trg_hitl_session_visit_guard", "trg_hitl_session_study_guard")
                .replace("session.hitl_session_id", f"session.{sess_pk}")
                .replace("NEW.hitl_session_id", f"NEW.{evt_sess_fk}")
                .replace("OLD.hitl_session_id", f"OLD.{sess_pk}")
                .replace("event.hitl_session_id", f"event.{evt_sess_fk}")
                .replace("OF hitl_session_id, image_id", f"OF {evt_sess_fk}, image_id")
                .replace("image.image_id", f"image.{img_pk}")
            )
        connection.exec_driver_sql(statement)


def _add_missing_nullable_columns(
    connection, bang_mo_hinh, *, retired_columns=frozenset(), column_aliases=None,
) -> None:
    table_name = bang_mo_hinh.name
    quoted_table = _quote_sqlite_identifier(table_name)
    existing_columns = {row[1] for row in connection.exec_driver_sql(f"PRAGMA table_info({quoted_table})")}
    column_aliases = column_aliases or {}
    alias_sources = {
        old_name
        for new_name, old_name in column_aliases.items()
        if old_name in existing_columns and new_name not in existing_columns
    }
    expected_columns = {c.name for c in bang_mo_hinh.columns}
    unexpected_columns = existing_columns - expected_columns - set(retired_columns) - alias_sources
    if unexpected_columns:
        names = ", ".join(sorted(unexpected_columns))
        raise RuntimeError(f"Cannot safely migrate {table_name}: unknown columns ({names})")

    for column in bang_mo_hinh.columns:
        if column.name in existing_columns:
            continue
        alias_source = column_aliases.get(column.name)
        if alias_source and alias_source in existing_columns:
            continue
        if column.primary_key or not column.nullable:
            raise RuntimeError(f"Cannot safely migrate {table_name}: required column {column.name} is missing")
        quoted_column = _quote_sqlite_identifier(column.name)
        type_name = column.type.compile(dialect=connection.dialect)
        connection.exec_driver_sql(f"ALTER TABLE {quoted_table} ADD COLUMN {quoted_column} {type_name}")


def _dam_bao_khoa_tham_chieu_du_doan(connection) -> None:
    pred_cols = {c["name"] for c in sa_inspect(connection).get_columns("predictions")}
    pred_pk = "prediction_id" if "prediction_id" in pred_cols else "id"
    index_name = "uq_predictions_prediction_image" if pred_pk == "prediction_id" else "uq_prediction_id_image"
    index_rows = connection.exec_driver_sql("PRAGMA index_list(predictions)").all()
    for row in index_rows:
        indexed_columns = [
            column[2] for column in connection.exec_driver_sql(f"PRAGMA index_info({_quote_sqlite_identifier(row[1])})")
        ]
        if row[2] and not row[4] and indexed_columns == [pred_pk, "image_id"]:
            return
        if row[1] == index_name:
            raise RuntimeError(f"Index {index_name} conflicts with the required prediction key")

    connection.exec_driver_sql(f"CREATE UNIQUE INDEX {index_name} ON predictions({pred_pk}, image_id)")


def _has_foreign_key(connection, ten_bang, danh_sach_cot_nguon, bang_muc_tieu, danh_sach_cot_muc_tieu) -> bool:
    groups = {}
    for row in connection.exec_driver_sql(f"PRAGMA foreign_key_list({_quote_sqlite_identifier(ten_bang)})"):
        groups.setdefault(row[0], []).append(row)

    expected = tuple(zip(danh_sach_cot_nguon, danh_sach_cot_muc_tieu, strict=True))
    for rows in groups.values():
        ordered_rows = sorted(rows, key=lambda row: row[1])
        signature = tuple((row[3], row[4]) for row in ordered_rows)
        if ordered_rows[0][2] == bang_muc_tieu and signature == expected:
            return True
    return False


def _repair_legacy_image_view(connection) -> None:
    for view_name in ("hinh_anh", "vw_hinh_anh"):
        view = connection.exec_driver_sql(
            "SELECT sql FROM sqlite_schema WHERE type = 'view' AND name = ?",
            (view_name,),
        ).scalar_one_or_none()
        if not view:
            continue
        columns = {column["name"] for column in sa_inspect(connection).get_columns("images")}
        if "file_path" in columns or "raw_path" not in columns or not re.search(r"\bFROM\s+images\b", view, re.I):
            continue
        repaired, substitutions = re.subn(r"(?im)^([ \t]*)file_path([ \t]+AS[ \t]+duong_dan_tep\b)", r"\1raw_path\2", view)
        if substitutions != 1:
            continue
        triggers = (
            connection.exec_driver_sql(
                "SELECT sql FROM sqlite_schema WHERE type = 'trigger' AND tbl_name = ? ORDER BY name",
                (view_name,),
            )
            .scalars()
            .all()
        )
        connection.exec_driver_sql(f'DROP VIEW "{view_name}"')
        connection.exec_driver_sql(repaired)
        for trigger_sql in triggers:
            connection.exec_driver_sql(trigger_sql)
        connection.exec_driver_sql(f'SELECT duong_dan_tep FROM "{view_name}" LIMIT 0')


def _ensure_operational_indexes(connection) -> None:
    """Bring deployed indexes in line with the ORM without rewriting rows."""
    insp = sa_inspect(connection)
    for table in Base.metadata.sorted_tables:
        if not insp.has_table(table.name):
            continue
        cols = {c["name"] for c in insp.get_columns(table.name)}
        for index in table.indexes:
            if all(col.name in cols for col in index.columns):
                connection.execute(CreateIndex(index, if_not_exists=True))


def _restore_legacy_prediction_provenance(connection) -> None:
    """Repair the old physical tables before creating the current ORM schema."""
    inspector = sa_inspect(connection)
    if inspector.has_table("visits"):
        if "review_revision" not in {column["name"] for column in inspector.get_columns("visits")}:
            connection.exec_driver_sql("ALTER TABLE visits ADD COLUMN review_revision INTEGER DEFAULT 0")
    if not inspector.has_table("predictions") or not inspector.has_table("images"):
        return

    if "provenance_json" not in {column["name"] for column in inspector.get_columns("predictions")}:
        connection.exec_driver_sql("ALTER TABLE predictions ADD COLUMN provenance_json JSON")
    image_columns = {column["name"] for column in inspector.get_columns("images")}
    image_pk = "image_id" if "image_id" in image_columns else "id"
    if _has_foreign_key(connection, "predictions", ("image_id",), "images", (image_pk,)):
        return

    metadata = MetaData()
    Table("images", metadata, autoload_with=connection)
    predictions = Table("predictions", metadata, autoload_with=connection)
    predictions.append_constraint(ForeignKeyConstraint(["image_id"], [f"images.{image_pk}"]))
    _rebuild_sqlite_table(connection, "predictions", predictions)


def _rebuild_sqlite_table(
    connection, ten_bang, bang_mo_hinh, *, retired_columns=frozenset(), retired_indexes=frozenset(),
    preserved_columns=None, column_aliases=None,
) -> None:
    quoted_table = _quote_sqlite_identifier(ten_bang)
    existing_columns = {row[1] for row in connection.exec_driver_sql(f"PRAGMA table_info({quoted_table})")}
    preserved_columns = preserved_columns or {}
    column_aliases = column_aliases or {}
    reverse_aliases = {
        old_name: new_name
        for new_name, old_name in column_aliases.items()
        if old_name in existing_columns and new_name not in existing_columns
    }
    normalized_existing = {reverse_aliases.get(col, col) for col in existing_columns}
    expected_columns = set(bang_mo_hinh.columns.keys()) | set(preserved_columns)
    if normalized_existing != expected_columns | retired_columns:
        raise RuntimeError(f"Cannot safely rebuild {ten_bang}: legacy columns do not match the model")

    _ensure_no_inbound_foreign_keys(connection, ten_bang)
    saved_objects = connection.exec_driver_sql(
        "SELECT type, name, sql FROM sqlite_master "
        "WHERE tbl_name = ? AND type IN ('index', 'trigger') AND sql IS NOT NULL "
        "ORDER BY type, name",
        (ten_bang,),
    ).all()
    temporary_name = f"_migration_{ten_bang}_reference_integrity"
    quoted_temporary = _quote_sqlite_identifier(temporary_name)
    if connection.exec_driver_sql(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
        (temporary_name,),
    ).first():
        raise RuntimeError(f"Temporary migration table already exists: {temporary_name}")

    migration_metadata = MetaData()
    for source_table in bang_mo_hinh.metadata.sorted_tables:
        if source_table is not bang_mo_hinh:
            source_table.to_metadata(migration_metadata)
    migration_table = bang_mo_hinh.to_metadata(migration_metadata, name=temporary_name)
    for name, column_type in preserved_columns.items():
        migration_table.append_column(Column(name, column_type))
    create_table_sql = str(CreateTable(migration_table).compile(dialect=connection.dialect))
    for ref_tbl, ref_pk in (("images", "image_id"), ("predictions", "prediction_id"), ("users", "user_id")):
        if sa_inspect(connection).has_table(ref_tbl):
            live_cols = {r[1] for r in connection.exec_driver_sql(f'PRAGMA table_info("{ref_tbl}")')}
            if "id" in live_cols and ref_pk not in live_cols:
                create_table_sql = create_table_sql.replace(f"REFERENCES {ref_tbl} ({ref_pk})", f"REFERENCES {ref_tbl} (id)")
                create_table_sql = create_table_sql.replace(f"REFERENCES {ref_tbl} ({ref_pk}, ", f"REFERENCES {ref_tbl} (id, ")
    connection.exec_driver_sql(create_table_sql)

    target_cols = list(migration_table.columns.keys())
    column_list = ", ".join(_quote_sqlite_identifier(column) for column in target_cols)
    select_list = ", ".join(
        _quote_sqlite_identifier(column)
        if column in existing_columns
        else f"{_quote_sqlite_identifier(column_aliases[column])} AS {_quote_sqlite_identifier(column)}"
        for column in target_cols
    )
    connection.exec_driver_sql(
        f"INSERT INTO {quoted_temporary} ({column_list}) SELECT {select_list} FROM {quoted_table}"
    )
    connection.exec_driver_sql(f"DROP TABLE {quoted_table}")
    connection.exec_driver_sql(f"ALTER TABLE {quoted_temporary} RENAME TO {_quote_sqlite_identifier(ten_bang)}")

    # Index names come from the real table (to_metadata(name=...) would derive them from the temporary name).
    expected_indexes = {index.name for index in bang_mo_hinh.indexes}
    for index in bang_mo_hinh.indexes:
        connection.exec_driver_sql(str(CreateIndex(index).compile(dialect=connection.dialect)))
    for object_type, object_name, object_sql in saved_objects:
        if object_type == "index" and (object_name in expected_indexes or object_name in retired_indexes):
            continue
        connection.exec_driver_sql(object_sql)

    violations = connection.exec_driver_sql(f"PRAGMA foreign_key_check({quoted_table})").all()
    if violations:
        raise RuntimeError(f"Foreign-key violations remain after rebuilding {ten_bang}")


def _ensure_no_inbound_foreign_keys(connection, bang_muc_tieu) -> None:
    tables = connection.exec_driver_sql(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
    ).scalars()
    for table_name in tables:
        if table_name == bang_muc_tieu:
            continue
        groups = {}
        for row in connection.exec_driver_sql(f"PRAGMA foreign_key_list({_quote_sqlite_identifier(table_name)})"):
            if row[2] == bang_muc_tieu:
                groups.setdefault(row[0], []).append(row)
        for rows in groups.values():
            source_columns = [row[3] for row in sorted(rows, key=lambda row: row[1])]
            referenced = " AND ".join(f"{_quote_sqlite_identifier(column)} IS NOT NULL" for column in source_columns)
            if connection.exec_driver_sql(
                f"SELECT 1 FROM {_quote_sqlite_identifier(table_name)} WHERE {referenced} LIMIT 1"
            ).first():
                raise RuntimeError(f"Cannot rebuild {bang_muc_tieu}: another table has references")


def _quote_sqlite_identifier(identifier: str) -> str:
    return '"' + identifier.replace('"', '""') + '"'


def lay_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


# Vietnamese Model Class Aliases for Querying
MoHinhCaKhaoSat = StudyModel
MoHinhHinhAnh = ImageModel
MoHinhBenhNhan = PatientModel
MoHinhDanhSachBenhNhan = PatientModel
MoHinhDanhBaBenhNhan = MoHinhDanhSachBenhNhan  # Alias duy trì tương thích
MoHinhNguoiDung = UserModel
MoHinhCoSo = FacilityModel
MoHinhDuDoan = PredictionModel
MoHinhDanhGia = ReviewModel
MoHinhNhatKyKiemToan = AuditLogModel
