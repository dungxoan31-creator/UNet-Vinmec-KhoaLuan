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
from datetime import UTC, datetime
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
    Text,
    UniqueConstraint,
    create_engine,
    event,
    func,
    select,
    text,
)
from sqlalchemy import inspect as sa_inspect
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, column_property, declarative_base, relationship, sessionmaker, synonym
from sqlalchemy.schema import CreateIndex, CreateTable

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
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch)).casefold()


def name_contains(db: Any, column: Any, term: str) -> Any:
    """Vietnamese-aware, wildcard-escaped name match on SQLite; other dialects keep icontains."""
    if db.get_bind().dialect.name == "sqlite":
        return func.vn_fold(column).contains(fold_search_text(term), autoescape=True)
    return column.icontains(term, autoescape=True)


@event.listens_for(Engine, "connect")
def set_sqlite_pragma(dbapi_connection, connection_record):
    if isinstance(dbapi_connection, sqlite3.Connection):
        # SQLite lower() only folds ASCII; patient search uses this instead.
        dbapi_connection.create_function("vn_fold", 1, fold_search_text, deterministic=True)
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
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
Base = declarative_base()


def connect_sqlite(path: str, **kwargs) -> sqlite3.Connection:
    """Open a raw SQLite connection with the same foreign-key policy as ORM connections."""
    kwargs.setdefault("timeout", 10.0)
    connection = sqlite3.connect(path, **kwargs)
    connection.execute("PRAGMA foreign_keys=ON")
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
            exists = db.query(PatientDirectoryModel.id).filter_by(patient_code=code).first()
            if not exists:
                return code
    random_part = secrets.token_hex(2).upper()
    return f"PID-{date_part}-{random_part}"


class FacilityModel(Base):
    __tablename__ = "facilities"

    id = Column(String(36), primary_key=True)
    facility_code = Column(String(32), unique=True, nullable=False, index=True)
    name = Column(String(128), nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)
    config = Column(JSON, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(UTC))

    users = relationship("UserModel", back_populates="facility")


THU_MUC_CO_SO_VINMEC = (
    {
        "id": "fac-vinmec-times-city",
        "facility_code": "FAC-VINMEC-TC",
        "name": "Vinmec Times City",
        "facility_type": "HOSPITAL",
        "address": "Số 458 Minh Khai, Phường Vĩnh Tuy, Quận Hai Bà Trưng, Hà Nội.",
    },
    {
        "id": "fac-vinmec-smart-city",
        "facility_code": "FAC-VINMEC-SC",
        "name": "Vinmec Smart City",
        "facility_type": "HOSPITAL",
        "address": "Số 2A đường Tây Mỗ, Phường Tây Mỗ, Quận Nam Từ Liêm, Hà Nội.",
    },
    {
        "id": "fac-vinmec-central-park",
        "facility_code": "FAC-VINMEC-CP",
        "name": "Vinmec Central Park",
        "facility_type": "HOSPITAL",
        "address": "Số 720A Điện Biên Phủ, Phường 22, Quận Bình Thạnh, TP. Hồ Chí Minh.",
    },
    {
        "id": "fac-vinmec-ha-long",
        "facility_code": "FAC-VINMEC-HL",
        "name": "Vinmec Hạ Long",
        "facility_type": "HOSPITAL",
        "address": "Số 10A đường Lê Thánh Tông, Phường Hồng Gai, TP. Hạ Long, Quảng Ninh.",
    },
    {
        "id": "fac-vinmec-hai-phong",
        "facility_code": "FAC-VINMEC-HP",
        "name": "Vinmec Hải Phòng",
        "facility_type": "HOSPITAL",
        "address": "Tổ 31, Phường Vĩnh Niệm, Quận Lê Chân, Hải Phòng.",
    },
    {
        "id": "fac-vinmec-da-nang",
        "facility_code": "FAC-VINMEC-DN",
        "name": "Vinmec Đà Nẵng",
        "facility_type": "HOSPITAL",
        "address": "Đường 30 tháng 4, Phường Hòa Cường Bắc, Quận Hải Châu, Đà Nẵng.",
    },
    {
        "id": "fac-vinmec-nha-trang",
        "facility_code": "FAC-VINMEC-NT",
        "name": "Vinmec Nha Trang",
        "facility_type": "HOSPITAL",
        "address": "Đường Trần Phú, Phường Vĩnh Nguyên, TP. Nha Trang, Khánh Hòa.",
    },
    {
        "id": "fac-vinmec-phu-quoc",
        "facility_code": "FAC-VINMEC-PQ",
        "name": "Vinmec Phú Quốc",
        "facility_type": "HOSPITAL",
        "address": "Khu Bãi Dài, Xã Gành Dầu, TP. Phú Quốc, Kiên Giang.",
    },
    {
        "id": "fac-vinmec-can-tho",
        "facility_code": "FAC-VINMEC-CT",
        "name": "Vinmec Cần Thơ",
        "facility_type": "HOSPITAL",
        "address": "Số 150A Đường 3 tháng 2, Phường Xuân Khánh, Quận Ninh Kiều, Cần Thơ.",
    },
    {
        "id": "fac-vinmec-royal-city",
        "facility_code": "FAC-VINMEC-RC",
        "name": "Vinmec Royal City",
        "facility_type": "CLINIC",
        "address": "Tầng 1, Tòa R2, Khu đô thị Royal City, 72A Nguyễn Trãi, Quận Thanh Xuân, Hà Nội.",
    },
    {
        "id": "fac-vinmec-ocean-park",
        "facility_code": "FAC-VINMEC-OP",
        "name": "Vinmec Ocean Park",
        "facility_type": "CLINIC",
        "address": "Khu đô thị Vinhomes Ocean Park, Huyện Gia Lâm, Hà Nội.",
    },
    {
        "id": "fac-vinmec-ocean-park-2",
        "facility_code": "FAC-VINMEC-OP2",
        "name": "Vinmec Ocean Park 2",
        "facility_type": "CLINIC",
        "address": "Khu đô thị Vinhomes Ocean Park 2, Xã Nghĩa Trụ, Huyện Văn Giang, Hưng Yên.",
    },
    {
        "id": "fac-vinmec-sai-gon",
        "facility_code": "FAC-VINMEC-SG",
        "name": "Vinmec Sài Gòn",
        "facility_type": "CLINIC",
        "address": "Số 2 - 2 Bis Trần Cao Vân, Phường Đa Kao, Quận 1, TP. Hồ Chí Minh.",
    },
    {
        "id": "fac-vinmec-grand-park",
        "facility_code": "FAC-VINMEC-GP",
        "name": "Vinmec Grand Park",
        "facility_type": "CLINIC",
        "address": "Khu đô thị Vinhomes Grand Park, TP. Thủ Đức, TP. Hồ Chí Minh.",
    },
    {
        "id": "fac-vinmec-royal-island",
        "facility_code": "FAC-VINMEC-RI",
        "name": "Vinmec Royal Island",
        "facility_type": "CLINIC",
        "address": "Khu đô thị Vinhomes Royal Island, Đảo Vũ Yên, Huyện Thủy Nguyên, Hải Phòng.",
    },
)


class PatientModel(Base):
    __tablename__ = "patients"
    __table_args__ = (
        Index("uq_patient_facility_source_pid_hmac", "facility_id", "source_pid_hmac", unique=True),
        Index("uq_patient_facility_legacy_source_pid_hmac", "facility_id", "legacy_source_pid_hmac", unique=True),
    )

    id = Column(String(36), primary_key=True)
    anonymized_pid = Column(String(64), unique=True, nullable=False)
    source_pid_hmac = Column(String(64), unique=True, nullable=True)
    legacy_source_pid_hmac = Column(String(64), nullable=True)
    pid_hmac_key_id = Column(String(64), nullable=True)
    pid_hmac_scope_version = Column(Integer, default=0, server_default="0", nullable=False)
    facility_id = Column(String(36), ForeignKey("facilities.id"), nullable=True, index=True)
    age_bucket = Column(String(20), nullable=True)
    menopausal_status = Column(String(20), nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(UTC))

    studies = relationship("StudyModel", back_populates="patient", cascade="all, delete-orphan")


class PatientDirectoryModel(Base):
    """Facility-scoped intake directory with only the minimum review-facing demographics."""

    __tablename__ = "patient_directory"

    id = Column(String(36), primary_key=True)
    facility_id = Column(String(36), ForeignKey("facilities.id"), nullable=False, index=True)
    patient_code = Column(String(32), unique=True, nullable=True, index=True)
    display_name = Column(String(120), nullable=False)
    birth_year = Column(Integer, nullable=True)
    birth_date = Column(String(10), nullable=True)
    nationality = Column(String(60), nullable=True)
    phone = Column(String(13), nullable=True)
    gender = Column(String(10), default="female", server_default="female", nullable=False)
    national_id_hmac = Column(String(64), nullable=True)
    received_by_id = Column(String(36), ForeignKey("users.id"), nullable=True)
    version = Column(Integer, default=1, server_default="1", nullable=False)
    is_active = Column(Boolean, default=True, server_default="true", nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(UTC), nullable=False)
    updated_at = Column(DateTime, default=lambda: datetime.now(UTC), onupdate=lambda: datetime.now(UTC), nullable=False)

    studies = relationship("StudyModel", back_populates="directory_patient")


class StudyModel(Base):
    __tablename__ = "studies"
    __table_args__ = (
        Index("uq_studies_idempotency_key_digest", "idempotency_key_digest", unique=True),
        Index("uq_studies_visit_no", "visit_no", unique=True),
        Index("uq_studies_legacy_visit_code", "legacy_visit_code", unique=True),
        Index("ix_studies_facility_status_created", "facility_id", "status", "created_at"),
        Index("ix_studies_facility_assignee_status", "facility_id", "assignee_id", "status"),
        CheckConstraint(
            f"status IS NOT NULL AND status IN ({_SQL_TRANG_THAI_CA_CHUP})",
            name="ck_studies_exam_status",
        ),
        CheckConstraint(
            f"report_status IS NOT NULL AND report_status IN ({_SQL_TRANG_THAI_BAO_CAO})",
            name="ck_studies_status",
        ),
        CheckConstraint(
            f"ovary_side IS NOT NULL AND ovary_side IN ({_SQL_BEN_BUONG_TRUNG_CA_CHUP})",
            name="ck_studies_ovary_side",
        ),
        CheckConstraint(
            f"contralateral_status IS NOT NULL AND contralateral_status IN ({_SQL_TRANG_THAI_DOI_BEN})",
            name="ck_studies_contralateral_status",
        ),
    )

    id = Column(String(36), primary_key=True)
    patient_id = Column(String(36), ForeignKey("patients.id"), nullable=True)
    patient_directory_id = Column(String(36), ForeignKey("patient_directory.id"), nullable=True, index=True)
    patient_age = Column(String(20), nullable=True)
    # Per-visit menopausal status ("PRE"/"POST"); None means not recorded.
    menopausal_status = Column(String(10), nullable=True)
    visit_no = Column(String(6), nullable=True)
    is_demo = Column(Boolean, nullable=False, default=False, server_default="false")
    idempotency_key_digest = Column(String(64), nullable=True)
    idempotency_request_digest = Column(String(64), nullable=True)
    study_date = Column(String(20), nullable=False)
    exam_status = Column("status", String(30), default=ExamStatus.WAITING, server_default="WAITING", nullable=False)
    report_status = Column(String(30), default="PENDING", server_default="PENDING", nullable=False)
    status = synonym("report_status")  # Compatibility for existing report-workflow ORM callers.
    device_vendor = Column(String(50), nullable=True)
    probe_type = Column(String(50), nullable=True)
    ovary_side = Column(String(10), default="UNKNOWN", nullable=False)
    contralateral_status = Column(String(30), default="UNKNOWN", nullable=False)
    clinical_indication = Column(Text, nullable=True)
    review_revision = Column(Integer, default=0, nullable=False)
    legacy_visit_id = Column(String(36), nullable=True)
    legacy_visit_code = Column(String(32), nullable=True)
    legacy_visit_created_at = Column(DateTime, nullable=True)
    visit_updated_at = Column(DateTime, nullable=True)
    facility_id = Column(String(36), ForeignKey("facilities.id"), nullable=True)
    assignee_id = Column(String(36), ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(UTC))

    patient = relationship("PatientModel", back_populates="studies")
    directory_patient = relationship("PatientDirectoryModel", back_populates="studies")
    facility = relationship("FacilityModel")
    images = relationship("ImageModel", back_populates="study", cascade="all, delete-orphan")

    # Vietnamese synonyms for querying
    ma_dinh_danh = synonym("id")
    ma_benh_nhan = synonym("patient_id")
    trang_thai = synonym("exam_status")
    ngay_khao_sat = synonym("study_date")
    chi_dinh_lam_sang = synonym("clinical_indication")
    thoi_diem_tao = synonym("created_at")


class VisitNumberSequenceModel(Base):
    __tablename__ = "visit_number_sequences"
    __table_args__ = (
        CheckConstraint("id = 1", name="ck_visit_number_sequence_singleton"),
        CheckConstraint(
            "next_value BETWEEN 1 AND 1000000",
            name="ck_visit_number_sequence_range",
        ),
    )

    id = Column(Integer, primary_key=True)
    next_value = Column(Integer, nullable=False)


class VisitNumberCapacityExceeded(RuntimeError):
    """Raised after all six-digit Visit No values have been issued."""


def _allocate_visit_no_from_connection(connection) -> str:
    sequence = connection.execute(
        text("SELECT next_value FROM visit_number_sequences WHERE id = 1")
    ).scalar_one_or_none()
    if sequence is None:
        current_max = connection.execute(
            text("SELECT COALESCE(MAX(CAST(visit_no AS INTEGER)), 0) FROM studies")
        ).scalar_one()
        connection.execute(
            text(
                "INSERT INTO visit_number_sequences (id, next_value) VALUES (1, :next_value) "
                "ON CONFLICT (id) DO NOTHING"
            ),
            {"next_value": int(current_max or 0) + 1},
        )

    issued = connection.execute(
        text(
            "UPDATE visit_number_sequences "
            "SET next_value = next_value + 1 "
            "WHERE id = 1 AND next_value <= 999999 "
            "RETURNING next_value - 1"
        )
    ).scalar_one_or_none()
    if issued is None:
        raise VisitNumberCapacityExceeded("The six-digit Visit No range has been exhausted.")
    return f"{int(issued):06d}"


@event.listens_for(StudyModel, "before_insert")
def _assign_server_visit_no(_mapper, connection, target) -> None:
    if target.visit_no is not None:
        raise ValueError("Visit No is generated by the server and cannot be supplied by callers.")
    target.visit_no = _allocate_visit_no_from_connection(connection)


class CaseLeaseModel(Base):
    __tablename__ = "case_leases"

    study_id = Column(String(36), ForeignKey("studies.id", ondelete="CASCADE"), primary_key=True)
    owner_user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    tab_id = Column(String(128), nullable=False)
    page_instance_id = Column(String(128), nullable=False)
    token_hash = Column(String(64), nullable=False, unique=True)
    acquired_at = Column(DateTime, nullable=False)
    expires_at = Column(DateTime, nullable=False, index=True)


class ImageModel(Base):
    __tablename__ = "images"
    __table_args__ = (
        CheckConstraint(
            "laterality IS NULL OR laterality IN ('R', 'L')",
            name="ck_images_laterality_lr",
        ),
        CheckConstraint(
            "quality_status IN ('PENDING_REVIEW', 'ACCEPTED', 'NEEDS_REUPLOAD', 'REJECTED')",
            name="ck_images_quality_status",
        ),
        UniqueConstraint("study_id", "source_content_sha256", name="uq_study_source_content_sha256"),
        Index("uq_images_upload_idempotency_key_digest", "upload_idempotency_key_digest", unique=True),
        Index("ix_images_replaces_image_id", "replaces_image_id"),
    )

    id = Column(String(36), primary_key=True)
    study_id = Column(String(36), ForeignKey("studies.id"), nullable=False)
    filename = Column(String(255), nullable=False)
    laterality = Column(String(1), nullable=True)  # R/L; null for legacy single-image studies
    raw_path = Column(String(500), nullable=False)
    # SHA-256 of the original uploaded bytes (before DICOM sanitizing); the duplicate-upload key.
    source_content_sha256 = Column(String(64), nullable=True)
    upload_idempotency_key_digest = Column(String(64), nullable=True)
    upload_idempotency_request_digest = Column(String(64), nullable=True)
    quality_status = Column(
        String(24),
        nullable=False,
        default="PENDING_REVIEW",
        server_default=text("'PENDING_REVIEW'"),
    )
    quality_reason = Column(String(240), nullable=True)
    replaces_image_id = Column(String(36), ForeignKey("images.id"), nullable=True)
    width = Column(Integer, default=512)
    height = Column(Integer, default=512)
    pixel_spacing_mm = Column(Float, nullable=True)
    calibration_source = Column(String(16), nullable=True)
    is_empty_mask = Column(Boolean, default=False)
    dataset_split = Column(String(20), default="TRAIN")
    created_at = Column(DateTime, default=lambda: datetime.now(UTC))

    study = relationship("StudyModel", back_populates="images")
    predictions = relationship("PredictionModel", back_populates="image", cascade="all, delete-orphan")
    reviews = relationship("ReviewModel", back_populates="image", cascade="all, delete-orphan")

    # Vietnamese synonyms for querying
    ma_dinh_danh = synonym("id")
    ma_ca_khao_sat = synonym("study_id")
    ben_buong_trung = synonym("laterality")
    duong_dan_tep = synonym("raw_path")
    thoi_diem_tao = synonym("created_at")


class ManualMaskDraftModel(Base):
    """Append-only, non-clinical storage for manually drawn mask drafts."""

    __tablename__ = "manual_mask_drafts"
    __table_args__ = (
        UniqueConstraint(
            "study_id",
            "image_id",
            "revision",
            name="uq_manual_mask_drafts_study_image_revision",
        ),
        UniqueConstraint("request_id", name="uq_manual_mask_drafts_request_id"),
        CheckConstraint("revision >= 1", name="ck_manual_mask_drafts_revision_positive"),
        CheckConstraint("expected_revision >= 0", name="ck_manual_mask_drafts_expected_revision_nonnegative"),
        CheckConstraint("provenance = 'MANUAL_NO_AI'", name="ck_manual_mask_drafts_manual_only"),
    )

    id = Column(String(36), primary_key=True)
    request_id = Column(String(36), nullable=False)
    study_id = Column(String(36), ForeignKey("studies.id"), nullable=False)
    image_id = Column(String(36), ForeignKey("images.id"), nullable=False)
    revision = Column(Integer, nullable=False)
    expected_revision = Column(Integer, nullable=False)
    actor_user_id = Column(String(36), ForeignKey("users.id"), nullable=False)
    provenance = Column(String(32), nullable=False)
    mask_rle = Column(JSON, nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(UTC), nullable=False)


@event.listens_for(ManualMaskDraftModel.__table__, "after_create")
def _create_manual_mask_draft_immutability(_target, connection, **_kw) -> None:
    """Keep draft revisions append-only, including writes made outside the ORM."""
    if connection.dialect.name == "sqlite":
        statements = (
            "CREATE TRIGGER IF NOT EXISTS trg_manual_mask_drafts_no_update "
            "BEFORE UPDATE ON manual_mask_drafts "
            "BEGIN SELECT RAISE(ABORT, 'manual mask drafts are append-only'); END",
            "CREATE TRIGGER IF NOT EXISTS trg_manual_mask_drafts_no_delete "
            "BEFORE DELETE ON manual_mask_drafts "
            "BEGIN SELECT RAISE(ABORT, 'manual mask drafts are append-only'); END",
            "CREATE TRIGGER IF NOT EXISTS trg_manual_mask_drafts_no_replace "
            "BEFORE INSERT ON manual_mask_drafts "
            "WHEN EXISTS (SELECT 1 FROM manual_mask_drafts "
            "WHERE id = NEW.id OR request_id = NEW.request_id "
            "OR (study_id = NEW.study_id AND image_id = NEW.image_id AND revision = NEW.revision)) "
            "BEGIN SELECT RAISE(ABORT, 'manual mask drafts are append-only'); END",
        )
        for statement in statements:
            connection.exec_driver_sql(statement)
    elif connection.dialect.name == "postgresql":
        connection.exec_driver_sql(
            "CREATE OR REPLACE FUNCTION reject_manual_mask_draft_mutation() "
            "RETURNS TRIGGER AS $$ BEGIN "
            "RAISE EXCEPTION 'manual mask drafts are append-only'; END; $$ LANGUAGE plpgsql"
        )
        connection.exec_driver_sql(
            "CREATE TRIGGER trg_manual_mask_drafts_no_update_delete "
            "BEFORE UPDATE OR DELETE ON manual_mask_drafts FOR EACH ROW "
            "EXECUTE FUNCTION reject_manual_mask_draft_mutation()"
        )


class PendingFileDeletionModel(Base):
    """Durable retry record for uploaded files whose case was deleted."""

    __tablename__ = "pending_file_deletions"

    id = Column(String(36), primary_key=True)
    relative_path = Column(String(500), nullable=False, index=True)
    created_at = Column(DateTime, default=lambda: datetime.now(UTC), nullable=False)


class PredictionModel(Base):
    __tablename__ = "predictions"
    __table_args__ = (
        UniqueConstraint("id", "image_id", name="uq_prediction_id_image"),
        Index("uq_predictions_idempotency_key_digest", "idempotency_key_digest", unique=True),
        Index("ix_predictions_image_created", "image_id", "created_at"),
    )

    id = Column(String(36), primary_key=True)
    image_id = Column(String(36), ForeignKey("images.id"), nullable=False)
    model_version = Column(String(100), nullable=True)
    inference_time_ms = Column(Integer, nullable=True)
    confidence_score = Column(Float, nullable=True)
    iqa_score = Column(Float, nullable=True)
    raw_mask_rle = Column(JSON, nullable=False)
    measurements = Column(JSON, nullable=False)
    provenance_json = Column(JSON, nullable=True)
    uncertainty_map_png = Column(LargeBinary, nullable=True)
    idempotency_key_digest = Column(String(64), nullable=True)
    idempotency_request_digest = Column(String(64), nullable=True)
    response_extras_json = Column(JSON, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(UTC))

    image = relationship("ImageModel", back_populates="predictions")


class ReviewModel(Base):
    __tablename__ = "reviews"
    __table_args__ = (
        CheckConstraint(
            "doctor_action IS NOT NULL AND doctor_action IN ('ACCEPTED_RAW', 'MODIFIED', 'REJECTED_ALL')",
            name="ck_reviews_doctor_action",
        ),
        ForeignKeyConstraint(
            ["prediction_id", "image_id"],
            ["predictions.id", "predictions.image_id"],
            name="fk_reviews_prediction_image",
        ),
        Index("ix_reviews_image_created", "image_id", "created_at"),
    )

    id = Column(String(36), primary_key=True)
    image_id = Column(String(36), ForeignKey("images.id"), nullable=False)
    prediction_id = Column(String(36), nullable=True)
    doctor_id = Column(String(64), default="UNVERIFIED_REVIEWER")
    doctor_action = Column(String(30), default="ACCEPTED_RAW", nullable=True)
    verified_mask_rle = Column(JSON, nullable=False)
    max_diameter_mm = Column(Float().evaluates_none(), default=0.0)
    ortho_diameter_mm = Column(Float().evaluates_none(), default=0.0)
    total_area_cm2 = Column(Float().evaluates_none(), default=0.0)
    lesion_type = Column(String(100), default="UNSPECIFIED")
    clinical_notes = Column(Text, default="")
    time_spent_seconds = Column(Integer, nullable=True, default=None)
    hitl_feedback = Column(JSON, nullable=True)
    # True only after the assigned doctor explicitly confirms this exact (latest, finalized) mask
    # version; who/when/which-mask are recorded. A new review row (edited mask) starts False again.
    is_official_ground_truth = Column(Boolean, default=False)
    ground_truth_confirmed_by = Column(String(36), ForeignKey("users.id"), nullable=True)
    ground_truth_confirmed_at = Column(DateTime, nullable=True)
    ground_truth_mask_sha256 = Column(String(64), nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(UTC))

    image = relationship("ImageModel", back_populates="reviews")

    # Vietnamese synonyms for querying
    ma_dinh_danh = synonym("id")
    ma_hinh_anh = synonym("image_id")
    hanh_dong_bac_si = synonym("doctor_action")
    duong_kinh_lon_nhat_mm = synonym("max_diameter_mm")
    dien_tich_cm2 = synonym("total_area_cm2")
    thoi_diem_tao = synonym("created_at")


class ActiveLearningQueueModel(Base):
    """Transactional queue entries derived from clinician-confirmed reviews."""

    __tablename__ = "active_learning_queue"
    review_id = Column(String(36), ForeignKey("reviews.id", ondelete="CASCADE"), primary_key=True)
    sample = Column(JSON, nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(UTC), nullable=False)

    study_id = column_property(
        select(ImageModel.study_id)
        .join(ReviewModel, ReviewModel.image_id == ImageModel.id)
        .where(ReviewModel.id == review_id)
        .correlate_except(ImageModel, ReviewModel)
        .scalar_subquery()
    )
    image_id = column_property(
        select(ReviewModel.image_id).where(ReviewModel.id == review_id).correlate_except(ReviewModel).scalar_subquery()
    )
    prediction_id = column_property(
        select(ReviewModel.prediction_id)
        .where(ReviewModel.id == review_id)
        .correlate_except(ReviewModel)
        .scalar_subquery()
    )


class AuditLogModel(Base):
    __tablename__ = "audit_logs"
    __table_args__ = (Index("ix_audit_logs_entity_history", "entity_name", "entity_id", "timestamp", "id"),)

    id = Column(Integer, primary_key=True, autoincrement=True)
    entity_name = Column(String(50), nullable=False)
    entity_id = Column(String(36), nullable=False)
    action_type = Column(String(50), nullable=False)
    actor_id = Column(String(64), nullable=False)
    details = Column(JSON, nullable=True)
    timestamp = Column(DateTime, default=lambda: datetime.now(UTC))


class UserModel(Base):
    __tablename__ = "users"
    __table_args__ = (
        Index(
            "uq_users_email_lower",
            func.lower(text("email")),
            unique=True,
            sqlite_where=text("email IS NOT NULL"),
        ),
        Index(
            "uq_users_google_subject",
            "google_subject",
            unique=True,
            sqlite_where=text("google_subject IS NOT NULL"),
            postgresql_where=text("google_subject IS NOT NULL"),
        ),
        Index("ix_users_facility_id", "facility_id"),
        Index("ix_users_department", "department"),
        Index("ix_users_role", "role"),
        Index("ix_users_is_active", "is_active"),
        Index("ix_users_created_at", "created_at"),
        Index("ix_users_full_name", "full_name"),
    )

    id = Column(String(36), primary_key=True)
    username = Column(String(50), unique=True, nullable=False)
    email = Column(String(254), nullable=True)
    email_verified = Column(Boolean, default=False, server_default="0", nullable=False)
    google_subject = Column(String(255), nullable=True)
    password_hash = Column(String(255), nullable=True)
    full_name = Column(String(100), nullable=False)
    role = Column(String(20), default="DOCTOR")  # DOCTOR, ADMIN
    department = Column(String(100), default="Khoa Chẩn đoán Hình ảnh & Sản Phụ khoa")
    title = Column(String(50), default="")
    hospital = Column(String(100), default="Chưa cấu hình")
    facility_id = Column(String(36), ForeignKey("facilities.id"), nullable=True)
    is_global_admin = Column(Boolean, default=False, server_default="0", nullable=False)
    avatar = Column(String(255), default="doctor_avatar.png")
    is_active = Column(Boolean, default=True)
    must_change_password = Column(Boolean, default=False, nullable=False)
    token_version = Column(Integer, default=1)
    tokens_revoked_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(UTC))

    facility = relationship("FacilityModel", back_populates="users")
    role_grants = relationship("UserRoleGrantModel", back_populates="user", cascade="all, delete-orphan")

    @property
    def roles(self) -> list[str]:
        return sorted({grant.role for grant in self.role_grants})

    @property
    def google_linked(self) -> bool:
        return bool(self.google_subject)

    # Vietnamese synonyms for querying
    ma_dinh_danh = synonym("id")
    ten_dang_nhap = synonym("username")
    ho_va_ten = synonym("full_name")
    vai_tro = synonym("role")
    khoa_phong = synonym("department")
    kich_hoat = synonym("is_active")
    thoi_diem_tao = synonym("created_at")


class UserRoleGrantModel(Base):
    __tablename__ = "user_role_grants"
    __table_args__ = (
        UniqueConstraint("user_id", "role", name="uq_user_role_grants_user_role"),
        CheckConstraint("role IN ('ADMIN', 'DOCTOR')", name="ck_user_role_grants_canonical_role"),
        Index(
            "uq_user_role_grants_admin",
            "role",
            unique=True,
            sqlite_where=text("role = 'ADMIN'"),
            postgresql_where=text("role = 'ADMIN'"),
        ),
    )

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    role = Column(String(20), nullable=False)
    created_at = Column(DateTime, nullable=False, default=lambda: datetime.now(UTC))

    user = relationship("UserModel", back_populates="role_grants")


class PendingGoogleIdentityLinkModel(Base):
    __tablename__ = "pending_google_identity_links"
    __table_args__ = (UniqueConstraint("google_subject", name="uq_pending_google_identity_subject"),)

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    google_subject = Column(String(255), nullable=False)
    email = Column(String(254), nullable=False)
    status = Column(String(16), nullable=False, default="PENDING", server_default="PENDING")
    created_at = Column(DateTime, nullable=False, default=lambda: datetime.now(UTC))
    reviewed_at = Column(DateTime, nullable=True)
    reviewed_by_user_id = Column(String(36), ForeignKey("users.id"), nullable=True)

    user = relationship("UserModel", foreign_keys=[user_id])
    reviewed_by = relationship("UserModel", foreign_keys=[reviewed_by_user_id])


@event.listens_for(Session, "before_flush")
def _enrich_audit_actor_context(session, flush_context, instances) -> None:
    """Write trusted role and facility context into every new audit event."""
    for audit in (item for item in session.new if isinstance(item, AuditLogModel)):
        actor = session.get(UserModel, audit.actor_id)
        if actor is None:
            actor = session.query(UserModel).filter(UserModel.username == audit.actor_id).first()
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
        is_global = "ADMIN" in actor_roles and actor.is_global_admin is True
        details = dict(audit.details or {})
        details.update(
            {
                "actor_role_grants": actor_roles,
                "actor_is_global_admin": is_global,
                "actor_facility_context": "ALL" if is_global else actor.facility_id,
            }
        )
        audit.details = details


class AuthRateLimitModel(Base):
    __tablename__ = "auth_rate_limits"
    __table_args__ = (Index("ix_auth_rate_limits_window", "window_started_at"),)

    subject_key = Column(String(64), primary_key=True)
    window_started_at = Column(DateTime, nullable=False)
    attempt_count = Column(Integer, nullable=False)


class RegionAssignmentBatchModel(Base):
    """Immutable clinician-confirmed geometric identities for one review."""

    __tablename__ = "region_assignment_batches"

    request_id = Column(String(36), primary_key=True)
    study_id = Column(String(36), ForeignKey("studies.id", ondelete="CASCADE"), nullable=False, index=True)
    image_id = Column(String(36), ForeignKey("images.id", ondelete="CASCADE"), nullable=False, index=True)
    review_id = Column(String(36), ForeignKey("reviews.id", ondelete="CASCADE"), nullable=False)
    actor_id = Column(String(64), nullable=False)
    request_hash = Column(String(64), nullable=False)
    review_revision = Column(Integer, nullable=False)
    response_json = Column(JSON, nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(UTC), nullable=False)


class RegionCaliperEventModel(Base):
    """Immutable, image-source-coordinate caliper measurements for one confirmed region snapshot."""

    __tablename__ = "region_caliper_events"
    __table_args__ = (
        CheckConstraint("label IN ('D1', 'D2')", name="ck_region_caliper_label"),
        CheckConstraint("measurement_revision >= 1", name="ck_region_caliper_revision"),
        CheckConstraint(
            "calibration_source IN ('NONE', 'UNKNOWN', 'MANUAL', 'DICOM')",
            name="ck_region_caliper_calibration_source",
        ),
        UniqueConstraint(
            "assignment_request_id",
            "region_id",
            "label",
            "measurement_revision",
            name="uq_region_caliper_snapshot_revision",
        ),
        Index(
            "ix_region_caliper_latest",
            "study_id",
            "image_id",
            "assignment_request_id",
            "region_id",
            "label",
            "measurement_revision",
        ),
    )

    request_id = Column(String(36), primary_key=True)
    assignment_request_id = Column(
        String(36),
        ForeignKey("region_assignment_batches.request_id", ondelete="CASCADE"),
        nullable=False,
    )
    study_id = Column(String(36), ForeignKey("studies.id", ondelete="CASCADE"), nullable=False)
    image_id = Column(String(36), ForeignKey("images.id", ondelete="CASCADE"), nullable=False)
    review_id = Column(String(36), ForeignKey("reviews.id", ondelete="CASCADE"), nullable=False)
    region_id = Column(String(36), nullable=False)
    review_revision = Column(Integer, nullable=False)
    mask_sha256 = Column(String(64), nullable=False)
    label = Column(String(2), nullable=False)
    measurement_revision = Column(Integer, nullable=False)
    coordinate_space = Column(String(40), nullable=False)
    points_json = Column(JSON, nullable=False)
    source_width = Column(Integer, nullable=False)
    source_height = Column(Integer, nullable=False)
    diameter_px = Column(Float, nullable=False)
    diameter_mm = Column(Float, nullable=True)
    pixel_spacing_mm = Column(Float, nullable=True)
    calibration_source = Column(String(16), nullable=False)
    calibration_hash = Column(String(64), nullable=False)
    actor_id = Column(String(64), nullable=False)
    request_hash = Column(String(64), nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(UTC), nullable=False)


class RegionCDSSAssessmentModel(Base):
    """Immutable RUO rule assessment tied to one region, mask review and optional caliper event."""

    __tablename__ = "region_cdss_assessments"
    __table_args__ = (
        CheckConstraint("assessment_revision >= 1", name="ck_region_cdss_revision"),
        UniqueConstraint(
            "assignment_request_id",
            "region_id",
            "assessment_revision",
            name="uq_region_cdss_snapshot_revision",
        ),
        Index(
            "ix_region_cdss_history",
            "study_id",
            "image_id",
            "region_id",
            "assessment_revision",
        ),
    )

    request_id = Column(String(36), primary_key=True)
    assignment_request_id = Column(
        String(36),
        ForeignKey("region_assignment_batches.request_id", ondelete="CASCADE"),
        nullable=False,
    )
    study_id = Column(String(36), ForeignKey("studies.id", ondelete="CASCADE"), nullable=False)
    image_id = Column(String(36), ForeignKey("images.id", ondelete="CASCADE"), nullable=False)
    review_id = Column(String(36), ForeignKey("reviews.id", ondelete="CASCADE"), nullable=False)
    region_id = Column(String(36), nullable=False)
    review_revision = Column(Integer, nullable=False)
    mask_sha256 = Column(String(64), nullable=False)
    assessment_revision = Column(Integer, nullable=False)
    vision_findings_json = Column(JSON, nullable=False)
    patient_context_json = Column(JSON, nullable=False)
    source_caliper_event_id = Column(
        String(36),
        ForeignKey("region_caliper_events.request_id", ondelete="SET NULL"),
        nullable=True,
    )
    source_caliper_revision = Column(Integer, nullable=True)
    result_json = Column(JSON, nullable=False)
    actor_id = Column(String(64), nullable=False)
    request_hash = Column(String(64), nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(UTC), nullable=False)


class ReviewBatchModel(Base):
    __tablename__ = "review_batches"

    id = Column(String(36), primary_key=True)
    request_id = Column(String(36), unique=True, nullable=False, index=True)
    actor_id = Column(String(64), nullable=False)
    study_id = Column(String(36), ForeignKey("studies.id"), nullable=False)
    request_hash = Column(String(64), nullable=False)
    response_json = Column(JSON, nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(UTC))


class HITLSessionModel(Base):
    __tablename__ = "hitl_sessions"
    __table_args__ = (
        CheckConstraint(
            f"participant_role IN ({_HITL_SESSION_ROLE_SQL})",
            name="ck_hitl_sessions_participant_role",
        ),
        CheckConstraint(
            f"data_origin IN ({_HITL_SESSION_DATA_ORIGIN_SQL})",
            name="ck_hitl_sessions_data_origin",
        ),
        CheckConstraint(
            f"status IS NOT NULL AND status IN ({_HITL_SESSION_STATUS_SQL})",
            name="ck_hitl_sessions_status",
        ),
    )

    id = Column(String(36), primary_key=True)
    study_id = Column(String(36), ForeignKey("studies.id"), nullable=False, index=True)
    actor_id = Column(String(64), nullable=False)
    participant_code = Column(String(64), nullable=False)
    participant_role = Column(String(30), nullable=False)  # clinician, technical_tester
    data_origin = Column(String(30), nullable=False)  # live, technical_fixture, demo
    status = Column(String(30), default="IN_PROGRESS", nullable=False)
    review_batch_id = Column(String(36), ForeignKey("review_batches.id"), nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(UTC))
    completed_at = Column(DateTime, nullable=True)

    study = relationship("StudyModel")
    review_batch = relationship("ReviewBatchModel")
    events = relationship("HITLEventModel", back_populates="session", cascade="all, delete-orphan")


class HITLEventModel(Base):
    __tablename__ = "hitl_events"

    id = Column(String(36), primary_key=True)
    event_id = Column(String(36), unique=True, nullable=False, index=True)
    session_id = Column(String(36), ForeignKey("hitl_sessions.id"), nullable=False, index=True)
    task_id = Column(String(36), nullable=False, index=True)
    image_id = Column(String(36), nullable=False)
    prediction_id = Column(String(36), nullable=True)
    seq = Column(Integer, nullable=False)
    event_type = Column(String(50), nullable=False)
    client_utc = Column(String(50), nullable=False)
    elapsed_ms = Column(Float, nullable=False)
    session_elapsed_ms = Column(Float, nullable=False)
    payload_hash = Column(String(64), nullable=False)
    payload = Column(JSON, nullable=True)
    actor_id = Column(String(64), nullable=False)
    received_at = Column(DateTime, default=lambda: datetime.now(UTC))

    session = relationship("HITLSessionModel", back_populates="events")

    __table_args__ = (
        UniqueConstraint("session_id", "task_id", "seq", name="uq_session_task_seq"),
        CheckConstraint(
            f"event_type IN ({_SQL_LOAI_SU_KIEN_HITL})",
            name="ck_hitl_events_event_type",
        ),
        ForeignKeyConstraint(["image_id"], ["images.id"], name="fk_hitl_events_image"),
        ForeignKeyConstraint(
            ["prediction_id", "image_id"],
            ["predictions.id", "predictions.image_id"],
            name="fk_hitl_events_prediction_image",
        ),
    )


class UIEventModel(Base):
    __tablename__ = "ui_events"

    id = Column(String(36), primary_key=True)
    case_id = Column(String(36), ForeignKey("studies.id"), nullable=True, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    event_type = Column(String(50), nullable=False, index=True)
    payload_json = Column(JSON, nullable=True)
    t_ms = Column(Float, nullable=False, index=True)
    created_at = Column(DateTime, default=lambda: datetime.now(UTC), index=True)

    study = relationship("StudyModel")


class NotificationModel(Base):
    __tablename__ = "notifications"

    id = Column(String(36), primary_key=True)
    recipient_id = Column(String(36), ForeignKey("users.id"), nullable=False, index=True)
    facility_id = Column(String(36), ForeignKey("facilities.id"), nullable=True)
    study_id = Column(String(36), ForeignKey("studies.id"), nullable=True)
    event_type = Column(String(64), nullable=False)
    title = Column(String(255), nullable=False)
    message = Column(Text, nullable=False)
    is_read = Column(Boolean, default=False, nullable=False)
    read_at = Column(DateTime, nullable=True)
    dedup_key = Column(String(128), unique=True, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(UTC), index=True)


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
    "correction_requests",
    "email_verification_challenges",
    "consumed_password_reset_tokens",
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


def _ensure_audit_immutability(connection: sqlite3.Connection) -> None:
    """Enforce append-only immutability for audit_logs (F06: FDA 21 CFR Part 11 / ISO 27799)."""
    triggers = (
        "CREATE TRIGGER IF NOT EXISTS trg_audit_logs_no_update "
        "BEFORE UPDATE ON audit_logs "
        "BEGIN SELECT RAISE(ABORT, 'Audit log is append-only and immutable; UPDATE is forbidden.'); END",
        "CREATE TRIGGER IF NOT EXISTS trg_audit_logs_no_delete "
        "BEFORE DELETE ON audit_logs "
        "BEGIN SELECT RAISE(ABORT, 'Audit log is append-only and immutable; DELETE is forbidden.'); END",
    )
    for statement in triggers:
        connection.execute(statement)


def _run_sqlite_schema_migrations(conn) -> None:
    try:
        raw_conn = conn.connection.driver_connection
        _repair_legacy_image_view(conn)
        _migrate_auth_email_schema_on_connection(raw_conn)
        cursor = raw_conn.cursor()
        _migrate_dinh_danh_benh_nhan_tren_ket_noi(cursor)
        cursor.execute("PRAGMA table_info(studies);")
        columns = [col[1] for col in cursor.fetchall()]
        if "status" not in columns:
            cursor.execute("ALTER TABLE studies ADD COLUMN status VARCHAR(30);")
        if "ovary_side" not in columns:
            cursor.execute("ALTER TABLE studies ADD COLUMN ovary_side VARCHAR(10);")
        if "contralateral_status" not in columns:
            cursor.execute("ALTER TABLE studies ADD COLUMN contralateral_status VARCHAR(30);")
        if "review_revision" not in columns:
            cursor.execute("ALTER TABLE studies ADD COLUMN review_revision INTEGER DEFAULT 0;")
        if "assignee_id" not in columns:
            cursor.execute("ALTER TABLE studies ADD COLUMN assignee_id VARCHAR(36) REFERENCES users(id);")
        if "patient_directory_id" not in columns:
            cursor.execute(
                "ALTER TABLE studies ADD COLUMN patient_directory_id VARCHAR(36) REFERENCES patient_directory(id);"
            )
        if "patient_age" not in columns:
            cursor.execute("ALTER TABLE studies ADD COLUMN patient_age VARCHAR(20);")
        if "menopausal_status" not in columns:
            cursor.execute("ALTER TABLE studies ADD COLUMN menopausal_status VARCHAR(10);")
        if "facility_id" not in columns:
            cursor.execute("ALTER TABLE studies ADD COLUMN facility_id VARCHAR(36) REFERENCES facilities(id);")
        cursor.execute("PRAGMA table_info(patient_directory);")
        pd_cols = [col[1] for col in cursor.fetchall()]
        if "patient_code" not in pd_cols:
            cursor.execute("ALTER TABLE patient_directory ADD COLUMN patient_code VARCHAR(32);")
        for column, definition in {
            "birth_date": "VARCHAR(10)",
            "nationality": "VARCHAR(60)",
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
        _ensure_image_laterality_domain(raw_conn)
        # create_all already supplies this UNIQUE constraint on current schemas.
        # Legacy schemas still need an index; never add a second identical one.
        for index in cursor.execute("PRAGMA index_list(images)").fetchall():
            if index[2] and not index[4]:
                columns = raw_conn.execute(
                    "SELECT name, coll FROM pragma_index_xinfo(?) WHERE key = 1 ORDER BY seqno",
                    (index[1],),
                ).fetchall()
                if columns == [("study_id", "BINARY"), ("source_content_sha256", "BINARY")]:
                    break
        else:
            cursor.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS uq_study_source_content_sha256 "
                "ON images(study_id, source_content_sha256)"
            )
        _scrub_client_upload_filenames(cursor)
        cursor.execute("DROP INDEX IF EXISTS uq_study_laterality;")
        cursor.execute("PRAGMA table_info(reviews);")
        review_columns = [col[1] for col in cursor.fetchall()]
        if "hitl_feedback" not in review_columns:
            cursor.execute("ALTER TABLE reviews ADD COLUMN hitl_feedback JSON;")
        for column, definition in {
            "ground_truth_confirmed_by": "VARCHAR(36) REFERENCES users(id)",
            "ground_truth_confirmed_at": "DATETIME",
            "ground_truth_mask_sha256": "VARCHAR(64)",
        }.items():
            if column not in review_columns:
                cursor.execute(f"ALTER TABLE reviews ADD COLUMN {column} {definition};")
        cursor.execute("PRAGMA table_info(predictions);")
        pred_columns = [col[1] for col in cursor.fetchall()]
        if "provenance_json" not in pred_columns:
            cursor.execute("ALTER TABLE predictions ADD COLUMN provenance_json JSON;")
        if "uncertainty_map_png" not in pred_columns:
            cursor.execute("ALTER TABLE predictions ADD COLUMN uncertainty_map_png BLOB;")
        _migrate_idempotency_du_doan_tren_ket_noi(cursor)
        cursor.execute("PRAGMA table_info(users);")
        user_columns = [col[1] for col in cursor.fetchall()]
        if user_columns and "password_hash" not in user_columns:
            cursor.execute("ALTER TABLE users ADD COLUMN password_hash VARCHAR(255);")
        if user_columns and "token_version" not in user_columns:
            cursor.execute("ALTER TABLE users ADD COLUMN token_version INTEGER DEFAULT 1;")
        if user_columns and "must_change_password" not in user_columns:
            cursor.execute("ALTER TABLE users ADD COLUMN must_change_password BOOLEAN DEFAULT 0;")
        if user_columns and "tokens_revoked_at" not in user_columns:
            cursor.execute("ALTER TABLE users ADD COLUMN tokens_revoked_at DATETIME;")
        if user_columns and "facility_id" not in user_columns:
            cursor.execute("ALTER TABLE users ADD COLUMN facility_id VARCHAR(36);")
        if user_columns and "is_global_admin" not in user_columns:
            cursor.execute("ALTER TABLE users ADD COLUMN is_global_admin BOOLEAN DEFAULT 0;")
        _migrate_toan_ven_tham_chieu_tren_ket_noi(conn)
        _ensure_review_action_domain(raw_conn)
        _ensure_hitl_event_type_domain(raw_conn)
        _ensure_hitl_session_domains(raw_conn)
        _drop_retired_schema(conn)
        _ensure_audit_immutability(raw_conn)
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS ix_studies_facility_status_created ON studies(facility_id, status, created_at);"
        )
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS ix_studies_facility_assignee_status "
            "ON studies(facility_id, assignee_id, status);"
        )
        cursor.execute("CREATE INDEX IF NOT EXISTS ix_predictions_image_created ON predictions(image_id, created_at);")
        cursor.execute("CREATE INDEX IF NOT EXISTS ix_reviews_image_created ON reviews(image_id, created_at);")
        cursor.execute("CREATE INDEX IF NOT EXISTS ix_users_facility_id ON users(facility_id);")
        cursor.execute("CREATE INDEX IF NOT EXISTS ix_users_department ON users(department);")
        cursor.execute("CREATE INDEX IF NOT EXISTS ix_users_role ON users(role);")
        cursor.execute("CREATE INDEX IF NOT EXISTS ix_users_is_active ON users(is_active);")
        cursor.execute("CREATE INDEX IF NOT EXISTS ix_users_created_at ON users(created_at);")
        cursor.execute("CREATE INDEX IF NOT EXISTS ix_users_full_name ON users(full_name);")
        _normalize_active_learning_queue(conn)
        _ensure_operational_indexes(conn)
        if sa_inspect(conn).has_table("visits"):
            _ensure_study_domains(raw_conn)
            conn.commit()
            _merge_sqlite_visits(raw_conn)
            conn.exec_driver_sql("BEGIN IMMEDIATE")
        _migrate_exam_status(conn)
        _ensure_study_domains(raw_conn)
        conn.commit()
        _migrate_study_contralateral_constraint(raw_conn)
        _migrate_fold_image_file_hash(raw_conn)
    except Exception as exc:
        if conn is not None:
            conn.rollback()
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
            conn.exec_driver_sql("BEGIN IMMEDIATE")
            Base.metadata.create_all(bind=conn, checkfirst=True)
            _run_sqlite_schema_migrations(conn)
            conn.commit()
            conn.close()
            conn = None
        else:
            Base.metadata.create_all(bind=engine, checkfirst=True)
            with engine.begin() as connection:
                _retire_study_code(connection)
                _merge_postgres_visits(connection)
                _migrate_auth_email_schema_postgres(connection)
                _migrate_google_auth_schema_postgres(connection)
                connection.execute(
                    text(
                        "ALTER TABLE studies ADD COLUMN IF NOT EXISTS "
                        "patient_directory_id VARCHAR(36) REFERENCES patient_directory(id)"
                    )
                )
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
                connection.execute(
                    text("ALTER TABLE patient_directory ADD COLUMN IF NOT EXISTS patient_code VARCHAR(32)")
                )
                for column, definition in {
                    "birth_date": "VARCHAR(10)",
                    "nationality": "VARCHAR(60)",
                    "phone": "VARCHAR(13)",
                    "gender": "VARCHAR(10) NOT NULL DEFAULT 'female'",
                    "national_id_hmac": "VARCHAR(64)",
                    "received_by_id": "VARCHAR(36) REFERENCES users(id)",
                }.items():
                    connection.execute(
                        text(f"ALTER TABLE patient_directory ADD COLUMN IF NOT EXISTS {column} {definition}")
                    )
            _ensure_postgres_patient_identity_columns(engine)
            _ensure_audit_immutability_postgres(engine)
            with engine.begin() as connection:
                _drop_retired_schema(connection)
                _normalize_active_learning_queue(connection)
                _ensure_operational_indexes(connection)
            _fold_image_file_hash_postgres(engine)
    except Exception as exc:
        if conn is not None:
            try:
                conn.rollback()
            except Exception:
                pass
            conn.close()
        if "SQLite schema migration failed" in str(exc) or "PostgreSQL auth email migration failed" in str(exc):
            raise
        raise RuntimeError("Database schema creation failed") from exc

    _migrate_pham_vi_co_so_benh_nhan(engine)

    admin_email = os.environ.get("APP_ADMIN_EMAIL", "").strip().lower()
    if not admin_email:
        raise RuntimeError("APP_ADMIN_EMAIL is required; configure the one authorized administrator before startup.")

    with SessionLocal() as db:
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
                }
            )
            config["directory"] = directory
            if config != co_so.config:
                co_so.config = config
        db.commit()

    from backend.services.user_roles import bootstrap_configured_admin, migrate_auth_roles

    with SessionLocal() as db:
        bootstrap_configured_admin(
            db,
            admin_email,
            full_name=os.environ.get("APP_ADMIN_FULL_NAME", "Quản trị viên"),
        )
        db.commit()
    migrate_auth_roles(engine)

    try:
        dialect_name = "PostgreSQL" if engine.dialect.name == "postgresql" else "SQLite"
        print(f"[Database] {dialect_name} DB initialized and verified.")
    except Exception:
        pass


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
    if "source_pid_hmac" not in columns:
        cursor.execute("ALTER TABLE patients ADD COLUMN source_pid_hmac VARCHAR(64);")
    if "pid_hmac_key_id" not in columns:
        cursor.execute("ALTER TABLE patients ADD COLUMN pid_hmac_key_id VARCHAR(64);")
    if "legacy_source_pid_hmac" not in columns:
        cursor.execute("ALTER TABLE patients ADD COLUMN legacy_source_pid_hmac VARCHAR(64);")
    if "pid_hmac_scope_version" not in columns:
        cursor.execute("ALTER TABLE patients ADD COLUMN pid_hmac_scope_version INTEGER NOT NULL DEFAULT 0;")
    if "facility_id" not in columns:
        cursor.execute("ALTER TABLE patients ADD COLUMN facility_id VARCHAR(36) REFERENCES facilities(id);")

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
    cursor.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_patient_facility_source_pid_hmac "
        "ON patients(facility_id, source_pid_hmac)"
    )
    cursor.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_patient_facility_legacy_source_pid_hmac "
        "ON patients(facility_id, legacy_source_pid_hmac)"
    )

    secret = bi_mat_pid_benh_nhan()
    key_id = ma_khoa_pid_benh_nhan(secret)
    rows = cursor.execute(
        "SELECT id, anonymized_pid, source_pid_hmac, pid_hmac_key_id, legacy_source_pid_hmac FROM patients ORDER BY id"
    ).fetchall()
    for ma_benh_nhan, stored_pid, stored_digest, stored_key_id, legacy_digest in rows:
        if stored_digest is not None:
            if stored_key_id != key_id or not (la_ma_benh_nhan_tong_hop(stored_pid) or stored_pid == stored_digest):
                raise RuntimeError("Stored patient pseudonyms do not match the configured HMAC key.")
            continue
        if legacy_digest is not None:
            if stored_key_id != key_id or not (la_ma_benh_nhan_tong_hop(stored_pid) or stored_pid == legacy_digest):
                raise RuntimeError("Stored legacy patient mappings do not match the configured HMAC key.")
            continue
        if stored_key_id is not None:
            raise RuntimeError("Patient identity mapping is incomplete; refusing to continue.")
        # Existing identifiers are deliberately left untouched. A future
        # legacy-data migration needs separate approval and a recovery plan.


def _ensure_postgres_patient_identity_columns(engine) -> None:
    with engine.begin() as connection:
        connection.execute(text("ALTER TABLE patients ADD COLUMN IF NOT EXISTS facility_id VARCHAR(36)"))
        connection.execute(text("CREATE INDEX IF NOT EXISTS ix_patients_facility_id ON patients(facility_id)"))
        connection.execute(text("ALTER TABLE patients ADD COLUMN IF NOT EXISTS legacy_source_pid_hmac VARCHAR(64)"))
        connection.execute(
            text("ALTER TABLE patients ADD COLUMN IF NOT EXISTS pid_hmac_scope_version INTEGER NOT NULL DEFAULT 0")
        )
        connection.execute(
            text(
                "CREATE UNIQUE INDEX IF NOT EXISTS uq_patient_facility_source_pid_hmac ON patients(facility_id, source_pid_hmac)"
            )
        )
        connection.execute(
            text(
                "CREATE UNIQUE INDEX IF NOT EXISTS uq_patient_facility_legacy_source_pid_hmac ON patients(facility_id, legacy_source_pid_hmac)"
            )
        )
        connection.execute(
            text(
                "DO $$ BEGIN "
                "IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'fk_patients_facility_id_facilities') THEN "
                "ALTER TABLE patients ADD CONSTRAINT fk_patients_facility_id_facilities "
                "FOREIGN KEY (facility_id) REFERENCES facilities(id); "
                "END IF; END $$;"
            )
        )


def _migrate_pham_vi_co_so_benh_nhan(engine) -> None:
    """Validate patient HMAC/facility metadata without rewriting legacy identities."""
    from backend.core.patient_identity import (
        bi_mat_pid_benh_nhan,
        la_ma_benh_nhan_tong_hop,
        ma_khoa_pid_benh_nhan,
    )

    secret = bi_mat_pid_benh_nhan()
    key_id = ma_khoa_pid_benh_nhan(secret)
    session_factory = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    with session_factory() as db:
        try:
            danh_sach_benh_nhan = db.query(PatientModel).order_by(PatientModel.id).all()
            for benh_nhan in danh_sach_benh_nhan:
                linked_facilities = {
                    value
                    for (value,) in db.query(StudyModel.facility_id)
                    .filter(StudyModel.patient_id == benh_nhan.id)
                    .distinct()
                    .all()
                    if value
                }
                if benh_nhan.facility_id:
                    linked_facilities.add(benh_nhan.facility_id)
                if len(linked_facilities) > 1:
                    raise RuntimeError(
                        "A legacy patient identity is linked to multiple facilities; reviewed reconciliation is required."
                    )

                if benh_nhan.pid_hmac_scope_version == 0:
                    if benh_nhan.source_pid_hmac:
                        if benh_nhan.pid_hmac_key_id != key_id or not (
                            la_ma_benh_nhan_tong_hop(benh_nhan.anonymized_pid)
                            or benh_nhan.anonymized_pid == benh_nhan.source_pid_hmac
                        ):
                            raise RuntimeError("Stored legacy patient pseudonyms do not match the configured HMAC key.")
                    if benh_nhan.legacy_source_pid_hmac and (
                        benh_nhan.pid_hmac_key_id != key_id
                        or not (
                            la_ma_benh_nhan_tong_hop(benh_nhan.anonymized_pid)
                            or benh_nhan.anonymized_pid == benh_nhan.legacy_source_pid_hmac
                        )
                    ):
                        raise RuntimeError("Stored legacy patient mappings do not match the configured HMAC key.")
                    if (
                        benh_nhan.pid_hmac_key_id is not None
                        and benh_nhan.source_pid_hmac is None
                        and benh_nhan.legacy_source_pid_hmac is None
                    ):
                        raise RuntimeError("Patient identity mapping is incomplete; refusing to continue.")
                elif benh_nhan.pid_hmac_scope_version == 1:
                    if benh_nhan.source_pid_hmac and (
                        benh_nhan.pid_hmac_key_id != key_id
                        or not (
                            la_ma_benh_nhan_tong_hop(benh_nhan.anonymized_pid)
                            or benh_nhan.anonymized_pid == benh_nhan.source_pid_hmac
                        )
                        or not benh_nhan.facility_id
                    ):
                        raise RuntimeError(
                            "Stored facility-scoped patient pseudonyms are incomplete or use a different key."
                        )
                    if benh_nhan.legacy_source_pid_hmac and benh_nhan.pid_hmac_key_id != key_id:
                        raise RuntimeError("Stored legacy patient mappings do not match the configured HMAC key.")
                else:
                    raise RuntimeError("Unknown patient identity scope version; refusing to continue.")
            db.commit()
        except Exception as exc:
            db.rollback()
            if isinstance(exc, RuntimeError):
                raise
            raise RuntimeError("Patient facility identity migration failed") from exc


def _retire_study_code(connection) -> None:
    """Preserve legacy demo flags before removing the public study code."""
    is_sqlite = connection.dialect.name == "sqlite"
    if not is_sqlite:
        connection.exec_driver_sql("LOCK TABLE studies IN ACCESS EXCLUSIVE MODE")
    columns = {column["name"] for column in sa_inspect(connection).get_columns("studies")}
    if "is_demo" not in columns:
        connection.exec_driver_sql("ALTER TABLE studies ADD COLUMN is_demo BOOLEAN NOT NULL DEFAULT false")
    if "study_code" in columns:
        connection.exec_driver_sql(
            "UPDATE studies SET is_demo = true WHERE UPPER(study_code) LIKE '%DEMO%' OR id LIKE 'demo-study-%'"
        )
        if is_sqlite:
            objects = connection.exec_driver_sql(
                "SELECT name, sql FROM sqlite_schema WHERE sql IS NOT NULL "
                "AND NOT (type = 'table' AND name = 'studies')"
            )
            for name, sql in objects:
                if re.search(r"\bstudy_code\b", sql, re.IGNORECASE):
                    raise RuntimeError(f"Schema object {name} still references studies.study_code")
            # SQLite otherwise refuses ALTER TABLE when it encounters an unrelated stale view.
            writable_schema = connection.exec_driver_sql("PRAGMA writable_schema").scalar_one()
            connection.exec_driver_sql("PRAGMA writable_schema = ON")
            try:
                connection.exec_driver_sql("ALTER TABLE studies DROP COLUMN study_code")
            finally:
                connection.exec_driver_sql(f"PRAGMA writable_schema = {writable_schema}")
        else:
            connection.exec_driver_sql("ALTER TABLE studies DROP COLUMN study_code")
    elif "is_demo" not in columns:
        connection.exec_driver_sql("UPDATE studies SET is_demo = true WHERE id LIKE 'demo-study-%'")


def _migrate_visit_numbers_on_connection(cursor: sqlite3.Cursor) -> None:
    """Backfill persistent six-digit encounter numbers and install uniqueness."""
    cursor.execute(
        "CREATE TABLE IF NOT EXISTS visit_number_sequences ("
        "id INTEGER PRIMARY KEY CHECK (id = 1), "
        "next_value INTEGER NOT NULL CHECK (next_value BETWEEN 1 AND 1000000)"
        ")"
    )
    columns = {row[1] for row in cursor.execute("PRAGMA table_info(studies)").fetchall()}
    if "visit_no" not in columns:
        cursor.execute("ALTER TABLE studies ADD COLUMN visit_no VARCHAR(6);")

    rows = cursor.execute("SELECT id, visit_no FROM studies ORDER BY id").fetchall()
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

    counter = cursor.execute("SELECT next_value FROM visit_number_sequences WHERE id = 1").fetchone()
    largest_used = max((int(value) for value in used), default=0)
    next_value = max(int(counter[0]) if counter else 1, largest_used + 1)
    for study_id in missing:
        if next_value > 999999:
            raise RuntimeError("The six-digit Visit No range cannot cover existing studies.")
        visit_no = f"{next_value:06d}"
        cursor.execute("UPDATE studies SET visit_no = ? WHERE id = ?", (visit_no, study_id))
        used.add(visit_no)
        next_value += 1

    if next_value > 1000000:
        raise RuntimeError("Visit No sequence state is outside the supported six-digit range.")
    if counter:
        cursor.execute(
            "UPDATE visit_number_sequences SET next_value = ? WHERE id = 1",
            (next_value,),
        )
    else:
        cursor.execute(
            "INSERT INTO visit_number_sequences (id, next_value) VALUES (1, ?)",
            (next_value,),
        )
    cursor.execute("CREATE UNIQUE INDEX IF NOT EXISTS uq_studies_visit_no ON studies(visit_no)")


_VISIT_COMPAT_COLUMNS = {
    "legacy_visit_id": "VARCHAR(36)",
    "legacy_visit_code": "VARCHAR(32)",
    "legacy_visit_created_at": "TIMESTAMP",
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
        legacy_visit_id = v.id,
        legacy_visit_code = v.visit_code,
        legacy_visit_created_at = v.created_at,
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
    connection.exec_driver_sql("CREATE UNIQUE INDEX uq_studies_legacy_visit_code ON studies(legacy_visit_code)")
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
        connection.execute("CREATE UNIQUE INDEX uq_studies_legacy_visit_code ON studies(legacy_visit_code)")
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
    columns = {row[1] for row in cursor.execute("PRAGMA table_info(studies)").fetchall()}
    if "idempotency_key_digest" not in columns:
        cursor.execute("ALTER TABLE studies ADD COLUMN idempotency_key_digest VARCHAR(64);")
    if "idempotency_request_digest" not in columns:
        cursor.execute("ALTER TABLE studies ADD COLUMN idempotency_request_digest VARCHAR(64);")
    cursor.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_studies_idempotency_key_digest ON studies(idempotency_key_digest)"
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
    if "quality_status" not in columns:
        cursor.execute("ALTER TABLE images ADD COLUMN quality_status VARCHAR(24) NOT NULL DEFAULT 'PENDING_REVIEW'")
    if "quality_reason" not in columns:
        cursor.execute("ALTER TABLE images ADD COLUMN quality_reason VARCHAR(240)")
    if "replaces_image_id" not in columns:
        cursor.execute("ALTER TABLE images ADD COLUMN replaces_image_id VARCHAR(36) REFERENCES images(id)")
    cursor.execute("CREATE INDEX IF NOT EXISTS ix_images_replaces_image_id ON images(replaces_image_id)")


def _migrate_idempotency_du_doan_tren_ket_noi(cursor: sqlite3.Cursor) -> None:
    """Add durable, unique prediction retry identifiers to existing SQLite databases."""
    columns = {row[1] for row in cursor.execute("PRAGMA table_info(predictions)").fetchall()}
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
    image_columns = {row[1] for row in cursor.execute("PRAGMA table_info(images)")}
    if {"id", "filename"} <= image_columns:
        rows = cursor.execute("SELECT id, filename FROM images").fetchall()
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
                    "UPDATE images SET filename = ? WHERE id = ?",
                    (sanitized_filename, ma_anh),
                )

    audit_columns = {row[1] for row in cursor.execute("PRAGMA table_info(audit_logs)")}
    if not {"id", "action_type", "details"} <= audit_columns:
        return
    audit_rows = cursor.execute(
        "SELECT id, details FROM audit_logs WHERE action_type = 'UPLOAD_IMAGE' AND details IS NOT NULL"
    ).fetchall()
    for audit_id, raw_details in audit_rows:
        try:
            details = json.loads(raw_details)
        except (TypeError, UnicodeDecodeError, json.JSONDecodeError):
            # Keep the audit event envelope, but clear an opaque payload that cannot
            # be inspected for a legacy client-supplied filename.
            cursor.execute("UPDATE audit_logs SET details = NULL WHERE id = ?", (audit_id,))
            continue
        if isinstance(details, dict) and "filename" in details:
            details.pop("filename")
            cursor.execute(
                "UPDATE audit_logs SET details = ? WHERE id = ?",
                (json.dumps(details, ensure_ascii=False), audit_id),
            )


def _ensure_image_laterality_domain(connection: sqlite3.Connection) -> None:
    """Guard legacy SQLite tables where a CHECK constraint cannot be added in place."""
    invalid_row = connection.execute(
        "SELECT id FROM images WHERE laterality IS NOT NULL AND laterality NOT IN ('R', 'L') ORDER BY id LIMIT 1"
    ).fetchone()
    if invalid_row:
        raise RuntimeError("Image rows contain a laterality other than R, L, or NULL; refusing to migrate.")

    triggers = (
        "CREATE TRIGGER IF NOT EXISTS trg_images_laterality_insert "
        "BEFORE INSERT ON images "
        "WHEN NEW.laterality IS NOT NULL AND NEW.laterality NOT IN ('R', 'L') "
        "BEGIN SELECT RAISE(ABORT, 'image laterality must be R or L'); END",
        "CREATE TRIGGER IF NOT EXISTS trg_images_laterality_update "
        "BEFORE UPDATE OF laterality ON images "
        "WHEN NEW.laterality IS NOT NULL AND NEW.laterality NOT IN ('R', 'L') "
        "BEGIN SELECT RAISE(ABORT, 'image laterality must be R or L'); END",
    )
    for statement in triggers:
        connection.execute(statement)


def _migrate_exam_status(connection) -> None:
    """Reuse studies.status for the exam and keep the existing report workflow evidence."""
    if connection.dialect.name == "postgresql":
        connection.exec_driver_sql("LOCK TABLE studies IN ACCESS EXCLUSIVE MODE")
    columns = {column["name"] for column in sa_inspect(connection).get_columns("studies")}
    if "report_status" in columns:
        return

    unexpected = connection.exec_driver_sql(
        f"SELECT 1 FROM studies WHERE status IS NULL OR status NOT IN ({_SQL_TRANG_THAI_BAO_CAO}) LIMIT 1"
    ).first()
    if unexpected:
        raise RuntimeError("Cannot migrate exam status: an unknown legacy study status requires review.")

    connection.exec_driver_sql("ALTER TABLE studies RENAME COLUMN status TO report_status")
    if "exam_status" in columns:
        connection.exec_driver_sql("ALTER TABLE studies RENAME COLUMN exam_status TO status")
        connection.exec_driver_sql("DROP INDEX IF EXISTS ix_studies_facility_assignee_exam_status")
    else:
        connection.exec_driver_sql(
            "ALTER TABLE studies ADD COLUMN status VARCHAR(30) NOT NULL DEFAULT 'WAITING' "
            f"CONSTRAINT ck_studies_exam_status CHECK (status IN ({_SQL_TRANG_THAI_CA_CHUP}))"
        )
    if connection.dialect.name == "postgresql":
        connection.exec_driver_sql("ALTER TABLE studies ALTER COLUMN report_status SET DEFAULT 'PENDING'")
    for name, fields in {
        "ix_studies_facility_status_created": "facility_id, status, created_at",
        "ix_studies_facility_assignee_status": "facility_id, assignee_id, status",
    }.items():
        connection.exec_driver_sql(f"DROP INDEX IF EXISTS {name}")
        connection.exec_driver_sql(f"CREATE INDEX {name} ON studies ({fields})")
    if "exam_status" in columns:
        return

    rows = connection.execute(
        select(
            StudyModel.id,
            StudyModel.status.label("report_status"),
            StudyModel.ovary_side,
            ImageModel.id.label("image_id"),
            ImageModel.laterality,
            ReviewModel.doctor_id,
            ReviewModel.hitl_feedback,
        )
        .outerjoin(ImageModel, ImageModel.study_id == StudyModel.id)
        .outerjoin(ReviewModel, ReviewModel.image_id == ImageModel.id)
        .order_by(StudyModel.id, ImageModel.id, ReviewModel.created_at.desc().nulls_last(), ReviewModel.id.desc())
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
    if updates:
        connection.execute(text("UPDATE studies SET status = :exam_status WHERE id = :study_id"), updates)
    if unresolved:
        logging.getLogger(__name__).warning("Legacy exam progress needs reconciliation for %s studies", unresolved)


def _ensure_study_domains(connection: sqlite3.Connection) -> None:
    """Guard case workflow and ovary assessment values on legacy SQLite tables."""
    columns = {row[1] for row in connection.execute("PRAGMA table_info(studies)")}
    domains = {"ovary_side": _SQL_BEN_BUONG_TRUNG_CA_CHUP, "contralateral_status": _SQL_TRANG_THAI_DOI_BEN}
    if "report_status" in columns:
        domains.update(status=_SQL_TRANG_THAI_CA_CHUP, report_status=_SQL_TRANG_THAI_BAO_CAO)
    else:
        domains["status"] = _SQL_TRANG_THAI_BAO_CAO

    def invalid_values(prefix=""):
        return " OR ".join(
            f"{prefix}{column} IS NULL OR {prefix}{column} NOT IN ({values})" for column, values in domains.items()
        )

    invalid_row = connection.execute(f"SELECT id FROM studies WHERE {invalid_values()} ORDER BY id LIMIT 1").fetchone()
    if invalid_row:
        raise RuntimeError(
            "Study rows contain unsupported study status, side, or contralateral status; refusing to migrate."
        )

    connection.execute("DROP TRIGGER IF EXISTS trg_studies_domain_insert")
    connection.execute("DROP TRIGGER IF EXISTS trg_studies_domain_update")
    triggers = (
        "CREATE TRIGGER trg_studies_domain_insert BEFORE INSERT ON studies "
        f"WHEN {invalid_values('NEW.')} "
        "BEGIN SELECT RAISE(ABORT, 'study domain value is not supported'); END",
        "CREATE TRIGGER trg_studies_domain_update "
        f"BEFORE UPDATE OF {', '.join(domains)} ON studies "
        f"WHEN {invalid_values('NEW.')} "
        "BEGIN SELECT RAISE(ABORT, 'study domain value is not supported'); END",
    )
    for statement in triggers:
        connection.execute(statement)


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
        _ensure_study_domains(connection)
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
    """Fold legacy images.file_hash into source_content_sha256, then drop it via a table rebuild.

    The column is kept untouched (and logged) unless every row is verifiable.
    """
    columns = [row[1] for row in connection.execute("PRAGMA table_info(images)")]
    if "file_hash" not in columns:
        return False
    log = logging.getLogger(__name__)
    model_table = ImageModel.__table__
    model_columns = list(model_table.columns.keys())
    if set(columns) - {"file_hash"} != set(model_columns):
        log.warning("images has columns outside the model; keeping legacy file_hash untouched.")
        return False
    rows = connection.execute(
        "SELECT id, study_id, filename, raw_path, file_hash, source_content_sha256 FROM images"
    ).fetchall()
    backfill, problems = _phan_loai_file_hash_anh(rows)
    if problems:
        log.warning(
            "Keeping images.file_hash: %d image rows need manual hash review: %s",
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
    temporary_name = "images__file_hash_migration"
    create_sql = str(CreateTable(model_table.to_metadata(metadata, name=temporary_name)).compile(dialect=dialect))
    # to_metadata retargets the self-FK (replaces_image_id) at the temporary name; point it back.
    create_sql = create_sql.replace(f"REFERENCES {temporary_name} (", "REFERENCES images (")
    if temporary_name in create_sql.split("(", 1)[1]:
        raise RuntimeError("Image hash migration could not build the replacement images table.")
    saved_objects = connection.execute(
        "SELECT type, name, sql FROM sqlite_master WHERE tbl_name = 'images' "
        "AND type IN ('index', 'trigger') AND sql IS NOT NULL ORDER BY type, name"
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
            "UPDATE images SET source_content_sha256 = ? WHERE id = ? AND source_content_sha256 IS NULL",
            backfill,
        )
        connection.execute(create_sql)
        connection.execute(f'INSERT INTO "{temporary_name}" ({column_list}) SELECT {column_list} FROM images')
        connection.execute("DROP TABLE images")
        connection.execute(f'ALTER TABLE "{temporary_name}" RENAME TO images')
        for index in model_table.indexes:
            connection.execute(str(CreateIndex(index).compile(dialect=dialect)))
        for object_type, object_name, object_sql in saved_objects:
            if (object_type == "index" and object_name in model_index_names) or "file_hash" in object_sql:
                continue
            connection.execute(object_sql)
        if connection.execute("SELECT COUNT(*) FROM images").fetchone()[0] != len(rows):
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
    log.info("Folded images.file_hash into source_content_sha256 (%d rows backfilled).", len(backfill))
    return True


def _fold_image_file_hash_postgres(engine) -> None:
    with engine.begin() as connection:
        if not any(column["name"] == "file_hash" for column in sa_inspect(connection).get_columns("images")):
            return
        rows = connection.execute(
            text("SELECT id, study_id, filename, raw_path, file_hash, source_content_sha256 FROM images")
        ).all()
        backfill, problems = _phan_loai_file_hash_anh(rows)
        if problems:
            logging.getLogger(__name__).warning(
                "Keeping images.file_hash: %d image rows need manual hash review: %s",
                len(problems),
                ", ".join(problems[:20]),
            )
            return
        for sha, ma_anh in backfill:
            connection.execute(
                text("UPDATE images SET source_content_sha256 = :sha WHERE id = :id AND source_content_sha256 IS NULL"),
                {"sha": sha, "id": ma_anh},
            )
        connection.execute(text("ALTER TABLE images DROP CONSTRAINT IF EXISTS uq_study_file_hash"))
        connection.execute(text("DROP INDEX IF EXISTS uq_study_file_hash"))
        connection.execute(text("ALTER TABLE images DROP COLUMN file_hash"))


def _ensure_review_action_domain(connection: sqlite3.Connection) -> None:
    """Guard legacy review tables whose action column predates the API vocabulary."""
    invalid_row = connection.execute(
        "SELECT id FROM reviews "
        "WHERE doctor_action IS NULL "
        "OR doctor_action NOT IN ('ACCEPTED_RAW', 'MODIFIED', 'REJECTED_ALL') "
        "ORDER BY id LIMIT 1"
    ).fetchone()
    if invalid_row:
        raise RuntimeError("Review rows contain a missing or unsupported doctor action; refusing to migrate.")

    triggers = (
        "CREATE TRIGGER IF NOT EXISTS trg_reviews_doctor_action_insert "
        "BEFORE INSERT ON reviews "
        "WHEN NEW.doctor_action IS NULL "
        "OR NEW.doctor_action NOT IN ('ACCEPTED_RAW', 'MODIFIED', 'REJECTED_ALL') "
        "BEGIN SELECT RAISE(ABORT, 'review doctor_action is not supported'); END",
        "CREATE TRIGGER IF NOT EXISTS trg_reviews_doctor_action_update "
        "BEFORE UPDATE OF doctor_action ON reviews "
        "WHEN NEW.doctor_action IS NULL "
        "OR NEW.doctor_action NOT IN ('ACCEPTED_RAW', 'MODIFIED', 'REJECTED_ALL') "
        "BEGIN SELECT RAISE(ABORT, 'review doctor_action is not supported'); END",
    )
    for statement in triggers:
        connection.execute(statement)


def _ensure_hitl_event_type_domain(connection: sqlite3.Connection) -> None:
    """Guard legacy HITL telemetry tables against event names rejected by the API."""
    invalid_row = connection.execute(
        "SELECT id FROM hitl_events "
        f"WHERE event_type IS NULL OR event_type NOT IN ({_SQL_LOAI_SU_KIEN_HITL}) "
        "ORDER BY id LIMIT 1"
    ).fetchone()
    if invalid_row:
        raise RuntimeError("HITL event rows contain a missing or unsupported event type; refusing to migrate.")

    triggers = (
        "CREATE TRIGGER IF NOT EXISTS trg_hitl_events_event_type_insert "
        "BEFORE INSERT ON hitl_events "
        f"WHEN NEW.event_type IS NULL OR NEW.event_type NOT IN ({_SQL_LOAI_SU_KIEN_HITL}) "
        "BEGIN SELECT RAISE(ABORT, 'HITL event type is not supported'); END",
        "CREATE TRIGGER IF NOT EXISTS trg_hitl_events_event_type_update "
        "BEFORE UPDATE OF event_type ON hitl_events "
        f"WHEN NEW.event_type IS NULL OR NEW.event_type NOT IN ({_SQL_LOAI_SU_KIEN_HITL}) "
        "BEGIN SELECT RAISE(ABORT, 'HITL event type is not supported'); END",
    )
    for statement in triggers:
        connection.execute(statement)


def _ensure_hitl_session_domains(connection: sqlite3.Connection) -> None:
    """Guard legacy HITL sessions against unsupported roles, origins, and states."""
    invalid_row = connection.execute(
        "SELECT id FROM hitl_sessions "
        f"WHERE participant_role IS NULL OR participant_role NOT IN ({_HITL_SESSION_ROLE_SQL}) "
        f"OR data_origin IS NULL OR data_origin NOT IN ({_HITL_SESSION_DATA_ORIGIN_SQL}) "
        f"OR status IS NULL OR status NOT IN ({_HITL_SESSION_STATUS_SQL}) "
        "ORDER BY id LIMIT 1"
    ).fetchone()
    if invalid_row:
        raise RuntimeError(
            "HITL session rows contain an unsupported role, data origin, or status; refusing to migrate."
        )

    triggers = (
        "CREATE TRIGGER IF NOT EXISTS trg_hitl_sessions_domain_insert "
        "BEFORE INSERT ON hitl_sessions "
        f"WHEN NEW.participant_role IS NULL OR NEW.participant_role NOT IN ({_HITL_SESSION_ROLE_SQL}) "
        f"OR NEW.data_origin IS NULL OR NEW.data_origin NOT IN ({_HITL_SESSION_DATA_ORIGIN_SQL}) "
        f"OR NEW.status IS NULL OR NEW.status NOT IN ({_HITL_SESSION_STATUS_SQL}) "
        "BEGIN SELECT RAISE(ABORT, 'HITL session domain value is not supported'); END",
        "CREATE TRIGGER IF NOT EXISTS trg_hitl_sessions_domain_update "
        "BEFORE UPDATE OF participant_role, data_origin, status ON hitl_sessions "
        f"WHEN NEW.participant_role IS NULL OR NEW.participant_role NOT IN ({_HITL_SESSION_ROLE_SQL}) "
        f"OR NEW.data_origin IS NULL OR NEW.data_origin NOT IN ({_HITL_SESSION_DATA_ORIGIN_SQL}) "
        f"OR NEW.status IS NULL OR NEW.status NOT IN ({_HITL_SESSION_STATUS_SQL}) "
        "BEGIN SELECT RAISE(ABORT, 'HITL session domain value is not supported'); END",
    )
    for statement in triggers:
        connection.execute(statement)


def _migrate_toan_ven_tham_chieu_tren_ket_noi(connection) -> None:
    """Add review/HITL reference constraints without silently discarding legacy rows."""
    if connection.exec_driver_sql("PRAGMA foreign_keys").scalar_one() != 1:
        raise RuntimeError("SQLite foreign key enforcement is disabled")

    prediction_table = PredictionModel.__table__
    _add_missing_nullable_columns(connection, prediction_table)
    if not _has_foreign_key(connection, "predictions", ("image_id",), "images", ("id",)):
        _rebuild_sqlite_table(connection, "predictions", prediction_table)
    if not _has_foreign_key(connection, "predictions", ("image_id",), "images", ("id",)):
        raise RuntimeError("Could not add the prediction-to-image foreign key")

    _dam_bao_khoa_tham_chieu_du_doan(connection)
    prediction_violations = connection.exec_driver_sql("PRAGMA foreign_key_check(predictions)").all()
    if prediction_violations:
        raise RuntimeError("Prediction rows contain invalid image references")

    child_tables = (
        (
            ReviewModel.__table__,
            (
                (("image_id",), "images", ("id",)),
                (("prediction_id", "image_id"), "predictions", ("id", "image_id")),
            ),
        ),
        (
            HITLEventModel.__table__,
            (
                (("image_id",), "images", ("id",)),
                (("prediction_id", "image_id"), "predictions", ("id", "image_id")),
            ),
        ),
    )

    for table, expected_foreign_keys in child_tables:
        _add_missing_nullable_columns(connection, table)
        missing = [
            foreign_key
            for foreign_key in expected_foreign_keys
            if not _has_foreign_key(connection, table.name, *foreign_key)
        ]
        if missing:
            _rebuild_sqlite_table(connection, table.name, table)
        if any(not _has_foreign_key(connection, table.name, *foreign_key) for foreign_key in expected_foreign_keys):
            raise RuntimeError(f"Could not add required foreign keys to {table.name}")
        violations = connection.exec_driver_sql(
            f"PRAGMA foreign_key_check({_quote_sqlite_identifier(table.name)})"
        ).all()
        if violations:
            raise RuntimeError(f"{table.name} contains invalid references")

    _ensure_hitl_event_study_guards(connection)


def _ensure_hitl_event_study_guards(connection) -> None:
    mismatch = connection.exec_driver_sql(
        "SELECT event.id FROM hitl_events AS event "
        "JOIN hitl_sessions AS session ON session.id = event.session_id "
        "JOIN images AS image ON image.id = event.image_id "
        "WHERE session.study_id <> image.study_id LIMIT 1"
    ).first()
    if mismatch:
        raise RuntimeError("HITL events contain an image from a different study than their session")

    trigger_statements = (
        "CREATE TRIGGER IF NOT EXISTS trg_hitl_event_study_match_insert "
        "BEFORE INSERT ON hitl_events WHEN NOT EXISTS ("
        "SELECT 1 FROM hitl_sessions AS session "
        "JOIN images AS image ON image.study_id = session.study_id "
        "WHERE session.id = NEW.session_id AND image.id = NEW.image_id) "
        "BEGIN SELECT RAISE(ABORT, 'HITL image must belong to the session study'); END",
        "CREATE TRIGGER IF NOT EXISTS trg_hitl_event_study_match_update "
        "BEFORE UPDATE OF session_id, image_id ON hitl_events WHEN NOT EXISTS ("
        "SELECT 1 FROM hitl_sessions AS session "
        "JOIN images AS image ON image.study_id = session.study_id "
        "WHERE session.id = NEW.session_id AND image.id = NEW.image_id) "
        "BEGIN SELECT RAISE(ABORT, 'HITL image must belong to the session study'); END",
        "CREATE TRIGGER IF NOT EXISTS trg_hitl_session_study_guard "
        "BEFORE UPDATE OF study_id ON hitl_sessions WHEN EXISTS ("
        "SELECT 1 FROM hitl_events AS event "
        "JOIN images AS image ON image.id = event.image_id "
        "WHERE event.session_id = OLD.id AND image.study_id <> NEW.study_id) "
        "BEGIN SELECT RAISE(ABORT, 'HITL session study is referenced by events'); END",
        "CREATE TRIGGER IF NOT EXISTS trg_hitl_image_study_guard "
        "BEFORE UPDATE OF study_id ON images WHEN EXISTS ("
        "SELECT 1 FROM hitl_events AS event "
        "JOIN hitl_sessions AS session ON session.id = event.session_id "
        "WHERE event.image_id = OLD.id AND session.study_id <> NEW.study_id) "
        "BEGIN SELECT RAISE(ABORT, 'HITL image study is referenced by events'); END",
    )
    for statement in trigger_statements:
        connection.exec_driver_sql(statement)


def _add_missing_nullable_columns(connection, bang_mo_hinh) -> None:
    table_name = bang_mo_hinh.name
    quoted_table = _quote_sqlite_identifier(table_name)
    existing_columns = {row[1] for row in connection.exec_driver_sql(f"PRAGMA table_info({quoted_table})")}
    expected_columns = set(bang_mo_hinh.columns.keys())
    unexpected_columns = existing_columns - expected_columns
    if unexpected_columns:
        names = ", ".join(sorted(unexpected_columns))
        raise RuntimeError(f"Cannot safely migrate {table_name}: unknown columns ({names})")

    for column in bang_mo_hinh.columns:
        if column.name in existing_columns:
            continue
        if column.primary_key or not column.nullable:
            raise RuntimeError(f"Cannot safely migrate {table_name}: required column {column.name} is missing")
        quoted_column = _quote_sqlite_identifier(column.name)
        type_name = column.type.compile(dialect=connection.dialect)
        connection.exec_driver_sql(f"ALTER TABLE {quoted_table} ADD COLUMN {quoted_column} {type_name}")


def _dam_bao_khoa_tham_chieu_du_doan(connection) -> None:
    index_name = "uq_prediction_id_image"
    index_rows = connection.exec_driver_sql("PRAGMA index_list(predictions)").all()
    for row in index_rows:
        indexed_columns = [
            column[2] for column in connection.exec_driver_sql(f"PRAGMA index_info({_quote_sqlite_identifier(row[1])})")
        ]
        if row[2] and not row[4] and indexed_columns == ["id", "image_id"]:
            return
        if row[1] == index_name:
            raise RuntimeError(f"Index {index_name} conflicts with the required prediction key")

    connection.exec_driver_sql("CREATE UNIQUE INDEX uq_prediction_id_image ON predictions(id, image_id)")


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
    view = connection.exec_driver_sql(
        "SELECT sql FROM sqlite_schema WHERE type = 'view' AND name = 'hinh_anh'"
    ).scalar_one_or_none()
    if not view:
        return
    columns = {column["name"] for column in sa_inspect(connection).get_columns("images")}
    if "file_path" in columns or "raw_path" not in columns or not re.search(r"\bFROM\s+images\b", view, re.I):
        return
    repaired, substitutions = re.subn(r"(?im)^([ \t]*)file_path([ \t]+AS[ \t]+duong_dan_tep\b)", r"\1raw_path\2", view)
    if substitutions != 1:
        return
    triggers = (
        connection.exec_driver_sql(
            "SELECT sql FROM sqlite_schema WHERE type = 'trigger' AND tbl_name = 'hinh_anh' ORDER BY name"
        )
        .scalars()
        .all()
    )
    connection.exec_driver_sql("DROP VIEW hinh_anh")
    connection.exec_driver_sql(repaired)
    for trigger_sql in triggers:
        connection.exec_driver_sql(trigger_sql)
    connection.exec_driver_sql("SELECT duong_dan_tep FROM hinh_anh LIMIT 0")


def _ensure_operational_indexes(connection) -> None:
    """Bring deployed indexes in line with the ORM without rewriting rows."""
    for table, index_name in (
        (PatientDirectoryModel.__table__, "ix_patient_directory_patient_code"),
        (AuditLogModel.__table__, "ix_audit_logs_entity_history"),
    ):
        index = next(index for index in table.indexes if index.name == index_name)
        connection.execute(CreateIndex(index, if_not_exists=True))


def _normalize_active_learning_queue(connection) -> None:
    """Drop derived queue columns after validating them in the migration transaction."""
    table = ActiveLearningQueueModel.__table__
    is_postgres = connection.dialect.name == "postgresql"
    if is_postgres:
        connection.exec_driver_sql("LOCK TABLE active_learning_queue IN ACCESS EXCLUSIVE MODE")
    columns = {column["name"] for column in sa_inspect(connection).get_columns(table.name)}
    current_columns = set(table.columns.keys())
    if columns == current_columns:
        return

    retired_columns = {"study_id", "image_id", "prediction_id"}
    if columns != current_columns | retired_columns:
        raise RuntimeError("Cannot safely normalize active_learning_queue: unexpected legacy columns")

    if is_postgres:
        connection.exec_driver_sql("LOCK TABLE reviews, images IN SHARE MODE")
    mismatch = connection.exec_driver_sql("""
        SELECT 1
        FROM active_learning_queue AS q
        LEFT JOIN reviews AS r ON r.id = q.review_id
        LEFT JOIN images AS i ON i.id = r.image_id
        WHERE r.id IS NULL OR i.id IS NULL OR q.image_id IS NULL OR q.study_id IS NULL
           OR q.image_id <> r.image_id OR q.study_id <> i.study_id
           OR q.prediction_id <> r.prediction_id
           OR (q.prediction_id IS NULL) <> (r.prediction_id IS NULL)
        LIMIT 1
    """).first()
    if mismatch:
        raise RuntimeError("Cannot normalize active_learning_queue: legacy references disagree with reviews or images")

    if is_postgres:
        connection.exec_driver_sql(
            "ALTER TABLE active_learning_queue DROP COLUMN study_id, DROP COLUMN image_id, DROP COLUMN prediction_id"
        )
    else:
        _rebuild_sqlite_table(
            connection,
            table.name,
            table,
            retired_columns=retired_columns,
            retired_indexes={"ix_active_learning_queue_study_id", "ix_active_learning_queue_image_id"},
        )


def _rebuild_sqlite_table(
    connection, ten_bang, bang_mo_hinh, *, retired_columns=frozenset(), retired_indexes=frozenset()
) -> None:
    quoted_table = _quote_sqlite_identifier(ten_bang)
    existing_columns = {row[1] for row in connection.exec_driver_sql(f"PRAGMA table_info({quoted_table})")}
    expected_columns = set(bang_mo_hinh.columns.keys())
    if existing_columns != expected_columns | retired_columns:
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
    for source_table in Base.metadata.sorted_tables:
        if source_table is not bang_mo_hinh:
            source_table.to_metadata(migration_metadata)
    migration_table = bang_mo_hinh.to_metadata(migration_metadata, name=temporary_name)
    create_table_sql = str(CreateTable(migration_table).compile(dialect=connection.dialect))
    connection.exec_driver_sql(create_table_sql)

    column_list = ", ".join(_quote_sqlite_identifier(column) for column in bang_mo_hinh.columns.keys())
    connection.exec_driver_sql(
        f"INSERT INTO {quoted_temporary} ({column_list}) SELECT {column_list} FROM {quoted_table}"
    )
    connection.exec_driver_sql(f"DROP TABLE {quoted_table}")
    connection.exec_driver_sql(f"ALTER TABLE {quoted_temporary} RENAME TO {_quote_sqlite_identifier(ten_bang)}")

    migration_table.name = ten_bang
    expected_indexes = {index.name for index in migration_table.indexes}
    for index in migration_table.indexes:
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
MoHinhDanhSachBenhNhan = PatientDirectoryModel
MoHinhDanhBaBenhNhan = MoHinhDanhSachBenhNhan  # Alias duy trì tương thích
MoHinhNguoiDung = UserModel
MoHinhCoSo = FacilityModel
MoHinhDuDoan = PredictionModel
MoHinhDanhGia = ReviewModel
MoHinhNhatKyKiemToan = AuditLogModel
