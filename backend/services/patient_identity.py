"""Resolve a source patient ID to the facility's patient record.

The clinical identifier is a patient code or a facility-scoped citizen-ID HMAC.
The API resolves existing patients without returning the digest or research pseudonym.
"""

import re

from sqlalchemy import func
from sqlalchemy.orm import Session

from backend.core.patient_identity import bi_mat_pid_benh_nhan, ma_bam_ma_benh_nhan
from backend.db.database import PatientModel

_CCCD = re.compile(r"^[0-9]{12}$")


class BenhNhanChuaDangKy(LookupError):
    """The source ID does not belong to an active directory record of the facility."""


def ma_bam_cccd(national_id: str, ma_co_so: str) -> str:
    """The digest stored in patients.national_id_hmac for one citizen ID."""
    secret = bi_mat_pid_benh_nhan(create_if_missing=False)
    return ma_bam_ma_benh_nhan("CCCD:" + national_id, secret, ma_co_so=ma_co_so)


def dieu_kien_ma_nguon(ma_benh_nhan_nguon: str, ma_co_so: str):
    """SQL condition matching a directory record of the facility by patient code or citizen-ID digest."""
    ma = ma_benh_nhan_nguon.strip()
    dieu_kien = func.upper(PatientModel.patient_code) == ma.upper()
    if _CCCD.match(ma):
        dieu_kien = dieu_kien | (PatientModel.national_id_hmac == ma_bam_cccd(ma, ma_co_so))
    return (PatientModel.facility_id == ma_co_so) & dieu_kien


def tim_benh_nhan_theo_ma_nguon(db: Session, ma_benh_nhan_nguon: str | None, *, ma_co_so: str):
    """Return the active directory record for a source ID, None for no ID, or raise if unregistered."""
    ma_co_so = str(ma_co_so or "").strip()
    if not ma_co_so:
        raise ValueError("A facility is required to resolve a patient identity.")
    if ma_benh_nhan_nguon is None:
        return None
    ma = ma_benh_nhan_nguon.strip()
    if not ma or len(ma) > 64:
        raise ValueError("Invalid source patient ID.")
    ket_qua = (
        db.query(PatientModel)
        .filter(dieu_kien_ma_nguon(ma, ma_co_so), PatientModel.is_active.is_(True))
        .limit(2)
        .all()
    )
    if len(ket_qua) != 1:
        raise BenhNhanChuaDangKy("Patient is not registered at this facility.")
    return ket_qua[0]


def ma_hien_thi_benh_nhan(patient, *, ma_co_so: str | None) -> str | None:
    """The patient code shown to clients, only inside the record's own facility."""
    if patient is None or not ma_co_so or patient.facility_id != ma_co_so:
        return None
    return patient.patient_code
