"""Resolve incoming source IDs to stable server-generated patient pseudonyms."""

import hmac
import uuid

from sqlalchemy import or_
from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from backend.core.patient_identity import (
    bi_mat_pid_benh_nhan,
    chuan_hoa_ma_benh_nhan_nguon,
    la_ma_benh_nhan_tong_hop,
    ma_bam_ma_benh_nhan,
    ma_khoa_pid_benh_nhan,
)
from backend.db.database import PatientModel


def lay_hoac_tao_benh_nhan(
    db: Session,
    ma_benh_nhan_nguon: str | None,
    age_bucket: str | None = None,
    *,
    ma_co_so: str,
) -> PatientModel | None:
    """Resolve a permitted source ID to its HMAC pseudonym, or preserve no identity."""
    ma_co_so = str(ma_co_so or "").strip()
    if not ma_co_so:
        raise ValueError("A facility is required to resolve a patient identity.")
    if ma_benh_nhan_nguon is None:
        return None

    ma_nguon = chuan_hoa_ma_benh_nhan_nguon(ma_benh_nhan_nguon)
    if la_ma_benh_nhan_tong_hop(ma_nguon):
        existing_synthetic = db.query(PatientModel).filter_by(anonymized_pid=ma_nguon, facility_id=ma_co_so).first()
        if existing_synthetic is not None:
            return existing_synthetic
        raise ValueError("A synthetic patient ID cannot be used as a source ID.")

    secret = bi_mat_pid_benh_nhan()
    digest = ma_bam_ma_benh_nhan(ma_nguon, secret, ma_co_so=ma_co_so)
    key_id = ma_khoa_pid_benh_nhan(secret)
    benh_nhan = db.query(PatientModel).filter_by(facility_id=ma_co_so, source_pid_hmac=digest).first()
    if benh_nhan is not None:
        if benh_nhan.pid_hmac_key_id != key_id:
            raise RuntimeError("Could not resolve the patient identity mapping.")
        return benh_nhan

    legacy_digest = ma_bam_ma_benh_nhan(ma_nguon, secret)
    benh_nhan = (
        db.query(PatientModel)
        .filter_by(
            facility_id=ma_co_so,
            legacy_source_pid_hmac=legacy_digest,
        )
        .first()
    )
    if benh_nhan is not None:
        if benh_nhan.pid_hmac_key_id != key_id:
            raise RuntimeError("Could not resolve the legacy patient identity mapping.")
        return benh_nhan

    stale_mapping = (
        db.query(PatientModel.id)
        .filter(
            PatientModel.facility_id == ma_co_so,
            or_(PatientModel.pid_hmac_key_id.is_(None), PatientModel.pid_hmac_key_id != key_id),
            or_(
                PatientModel.source_pid_hmac.is_not(None),
                PatientModel.legacy_source_pid_hmac.is_not(None),
            ),
        )
        .first()
    )
    if stale_mapping is not None:
        raise RuntimeError("Could not resolve existing patient identity mappings with the configured HMAC key.")

    insert = postgresql_insert if db.get_bind().dialect.name == "postgresql" else sqlite_insert
    db.execute(
        insert(PatientModel)
        .values(
            id=str(uuid.uuid4()),
            anonymized_pid=digest,
            source_pid_hmac=digest,
            legacy_source_pid_hmac=None,
            pid_hmac_key_id=key_id,
            pid_hmac_scope_version=1,
            facility_id=ma_co_so,
            age_bucket=age_bucket or None,
        )
        .on_conflict_do_nothing(index_elements=[PatientModel.source_pid_hmac])
    )
    benh_nhan = db.query(PatientModel).filter_by(facility_id=ma_co_so, source_pid_hmac=digest).first()
    if benh_nhan is None or benh_nhan.pid_hmac_key_id != key_id:
        raise RuntimeError("Could not resolve the patient identity mapping.")
    return benh_nhan


# Backward compatibility alias
get_or_create_patient = lay_hoac_tao_benh_nhan


def ma_hien_thi_benh_nhan(patient: PatientModel | None, *, ma_co_so: str | None) -> str | None:
    """Expose only a current, facility-scoped HMAC pseudonym to API clients."""
    expected_facility = str(ma_co_so or "").strip()
    if patient is None or not expected_facility or patient.facility_id != expected_facility:
        return None

    display_id = patient.anonymized_pid
    source_hmac = patient.source_pid_hmac
    key_id = patient.pid_hmac_key_id
    if (
        patient.pid_hmac_scope_version != 1
        or not isinstance(display_id, str)
        or not isinstance(source_hmac, str)
        or not isinstance(key_id, str)
        or len(source_hmac) != 64
        or any(char not in "0123456789abcdef" for char in source_hmac)
        or display_id != source_hmac
    ):
        return None

    try:
        active_key_id = ma_khoa_pid_benh_nhan(create_if_missing=False)
    except RuntimeError:
        return None
    if not hmac.compare_digest(key_id, active_key_id):
        return None
    return display_id


def lay_goc_nhin_benh_nhan_thong_nhat(
    db: Session,
    study: PatientModel | None = None,
    *,
    patient: PatientModel | None = None,
    directory: PatientModel | None = None,
) -> dict[str, str | int | None]:
    """
    Unified read helper (Step 5) combining de-identified research profile (PatientModel)
    and facility clinical intake demographics (PatientDirectoryModel).
    BENH_NHAN (ERD logic) = patients ẩn danh + patient_directory định danh.
    """
    return {
        "display_name": getattr(directory, "display_name", None),
        "birth_year": getattr(directory, "birth_year", None),
        "patient_code": getattr(directory, "patient_code", None),
        "anonymized_pid": getattr(patient, "anonymized_pid", None),
        "age_bucket": getattr(patient, "age_bucket", None),
        "menopausal_status": getattr(patient, "menopausal_status", None),
    }


# Backward compatibility alias
get_unified_patient_view = lay_goc_nhin_benh_nhan_thong_nhat
