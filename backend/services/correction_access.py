"""Narrow access rules for clinical case corrections."""

from hashlib import sha256

from fastapi import HTTPException
from sqlalchemy import and_, func, select, update
from sqlalchemy.orm import Session

from backend.core.study_domains import REPORT_FINAL_STATUSES, ExamStatus
from backend.db.database import FacilityModel, PatientModel, StudyModel, UserModel
from backend.services.audit_service import record_clinical_access
from backend.services.user_roles import co_vai_tro

FINAL_CASE_STATUSES = REPORT_FINAL_STATUSES


def lock_patient_directory(db: Session, facility_id: str) -> None:
    """Serialize intake checks and writes at the facility on SQLite and PostgreSQL."""
    db.execute(update(FacilityModel).where(FacilityModel.id == facility_id).values(name=FacilityModel.name))


def unfinished_exam_filter():
    return and_(
        StudyModel.exam_status.in_((ExamStatus.WAITING, ExamStatus.IN_PROGRESS)),
        StudyModel.report_status.not_in(REPORT_FINAL_STATUSES),
    )


def unfinished_directory_case_confirmation(db: Session, patient: PatientModel) -> str | None:
    """Bind confirmation to the current open cases without exposing other assignments."""
    rows = db.query(StudyModel.id).filter(
        StudyModel.patient_id == patient.id,
        StudyModel.facility_id == patient.facility_id,
        unfinished_exam_filter(),
    ).order_by(StudyModel.id).all()
    return sha256("\n".join(study_id for (study_id,) in rows).encode()).hexdigest() if rows else None


def directory_exam_doctor():
    """Prefer the directory assignment; older profiles may only have it on a study."""
    latest_doctor = (
        select(StudyModel.assignee_id)
        .where(
            StudyModel.patient_id == PatientModel.id,
            StudyModel.facility_id == PatientModel.facility_id,
        )
        .order_by(StudyModel.created_at.desc().nulls_last(), StudyModel.id.desc())
        .limit(1)
        .correlate(PatientModel)
        .scalar_subquery()
    )
    return func.coalesce(PatientModel.received_by_id, latest_doctor)


def yeu_cau_pham_vi_co_so_lam_sang(user: UserModel) -> str:
    """Return the facility scope for clinical work, without ADMIN-wide inheritance."""
    if not co_vai_tro(user, "DOCTOR"):
        raise HTTPException(status_code=403, detail="Không có quyền truy cập dữ liệu lâm sàng.")
    ma_co_so = getattr(user, "facility_id", None)
    if not ma_co_so:
        raise HTTPException(status_code=403, detail="Tài khoản chưa được gán cơ sở y tế.")
    return ma_co_so


# Backward compatibility alias
require_clinical_facility_scope = yeu_cau_pham_vi_co_so_lam_sang


def yeu_cau_truy_cap_co_so_lam_sang(user: UserModel, ma_co_so: str | None) -> None:
    """Enforce facility access for clinical resources; global ADMIN scope does not apply."""
    ma_co_so_nguoi_dung = yeu_cau_pham_vi_co_so_lam_sang(user)
    if not ma_co_so or ma_co_so_nguoi_dung != ma_co_so:
        raise HTTPException(status_code=403, detail="Không có quyền truy cập dữ liệu của cơ sở khác.")


# Backward compatibility alias
require_clinical_facility_access = yeu_cau_truy_cap_co_so_lam_sang


def scope_clinical_cases(query, user: UserModel):
    facility_id = require_clinical_facility_scope(user)
    query = query.filter(StudyModel.facility_id == facility_id)
    if not co_vai_tro(user, "ADMIN"):
        query = query.filter(StudyModel.assignee_id == user.id)
    return query


def yeu_cau_truy_cap_doc_ca_benh(db: Session, user: UserModel, study: StudyModel) -> None:
    if not study:
        raise HTTPException(status_code=404, detail="Không tìm thấy ca khám.")
    if getattr(user, "is_active", True) is False or not co_vai_tro(user, "DOCTOR"):
        raise HTTPException(status_code=403, detail="Không có quyền xem ca này.")
    if (
        study.facility_id
        and study.facility_id == getattr(user, "facility_id", None)
        and (study.assignee_id == user.id or co_vai_tro(user, "ADMIN"))
    ):
        return
    study_id = study.id
    db.rollback()
    record_clinical_access(
        db,
        user,
        loai_hanh_dong="CLINICAL_CASE_ACCESS_DENIED",
        ten_thuc_the="study",
        ma_thuc_the=study_id,
        outcome="DENIED",
    )
    raise HTTPException(status_code=404, detail="Không tìm thấy ca khám.")


def yeu_cau_quyen_sua_ca_benh(
    db: Session, user: UserModel, study: StudyModel, *, allow_finalized: bool = False, allow_completed: bool = False
) -> None:
    yeu_cau_truy_cap_doc_ca_benh(db, user, study)
    if (not (allow_finalized or allow_completed) and study.exam_status == ExamStatus.COMPLETED) or (
        not allow_finalized and study.report_status in FINAL_CASE_STATUSES
    ):
        raise HTTPException(status_code=409, detail="Ca khám đã hoàn tất; chỉ được xem kết quả.")


# Backward compatibility alias
require_case_edit_access = yeu_cau_quyen_sua_ca_benh
