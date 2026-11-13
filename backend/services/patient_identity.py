"""Resolve incoming source IDs to stable server-generated patient pseudonyms."""

import hmac
import uuid

from sqlalchemy import or_
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from backend.core.patient_identity import (
    is_synthetic_patient_id,
    normalize_source_patient_id,
    patient_id_digest,
    patient_pid_key_id,
    patient_pid_secret,
)
from backend.db.database import PatientModel


def get_or_create_patient(
    db: Session,
    source_patient_id: str | None,
    age_bucket: str | None = None,
    *,
    facility_id: str,
) -> PatientModel | None:
    """Resolve a permitted source ID to its HMAC pseudonym, or preserve no identity."""
    facility_id = str(facility_id or "").strip()
    if not facility_id:
        raise ValueError("A facility is required to resolve a patient identity.")
    if source_patient_id is None:
        return None

    ma_nguon = normalize_source_patient_id(source_patient_id)
    if is_synthetic_patient_id(ma_nguon):
        existing_synthetic = db.query(PatientModel).filter_by(anonymized_pid=ma_nguon, facility_id=facility_id).first()
        if existing_synthetic is not None:
            return existing_synthetic
        raise ValueError("A synthetic patient ID cannot be used as a source ID.")

    secret = patient_pid_secret()
    digest = patient_id_digest(ma_nguon, secret, facility_id=facility_id)
    key_id = patient_pid_key_id(secret)
    benh_nhan = db.query(PatientModel).filter_by(facility_id=facility_id, source_pid_hmac=digest).first()
    if benh_nhan is not None:
        if benh_nhan.pid_hmac_key_id != key_id:
            raise RuntimeError("Could not resolve the patient identity mapping.")
        return benh_nhan

    legacy_digest = patient_id_digest(ma_nguon, secret)
    benh_nhan = db.query(PatientModel).filter_by(
        facility_id=facility_id,
        legacy_source_pid_hmac=legacy_digest,
    ).first()
    if benh_nhan is not None:
        if benh_nhan.pid_hmac_key_id != key_id:
            raise RuntimeError("Could not resolve the legacy patient identity mapping.")
        return benh_nhan

    stale_mapping = (
        db.query(PatientModel.id)
        .filter(
            PatientModel.facility_id == facility_id,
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

    db.execute(
        sqlite_insert(PatientModel)
        .values(
            id=str(uuid.uuid4()),
            anonymized_pid=digest,
            source_pid_hmac=digest,
            legacy_source_pid_hmac=None,
            pid_hmac_key_id=key_id,
            pid_hmac_scope_version=1,
            facility_id=facility_id,
            age_bucket=age_bucket or None,
        )
        .on_conflict_do_nothing(index_elements=[PatientModel.source_pid_hmac])
    )
    benh_nhan = db.query(PatientModel).filter_by(facility_id=facility_id, source_pid_hmac=digest).first()
    if benh_nhan is None or benh_nhan.pid_hmac_key_id != key_id:
        raise RuntimeError("Could not resolve the patient identity mapping.")
    return benh_nhan


def patient_display_id(patient: PatientModel | None, *, facility_id: str | None) -> str | None:
    """Expose only a current, facility-scoped HMAC pseudonym to API clients."""
    expected_facility = str(facility_id or "").strip()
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
        active_key_id = patient_pid_key_id(create_if_missing=False)
    except RuntimeError:
        return None
    if not hmac.compare_digest(key_id, active_key_id):
        return None
    return display_id


def get_unified_patient_view(db: Session, study: PatientModel | None = None, *, patient: PatientModel | None = None, directory: PatientModel | None = None) -> dict[str, str | int | None]:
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
