"""Narrow access rules for clinical case corrections."""

from fastapi import HTTPException
from sqlalchemy.orm import Session

from backend.db.database import StudyModel, UserModel
from backend.services.audit_service import record_clinical_access
from backend.services.user_roles import co_vai_tro


def require_clinical_facility_scope(user: UserModel) -> str:
    """Return the facility scope for clinical work, without ADMIN-wide inheritance."""
    if not co_vai_tro(user, "DOCTOR"):
        raise HTTPException(status_code=403, detail="Không có quyền truy cập dữ liệu lâm sàng.")
    ma_co_so = getattr(user, "facility_id", None)
    if not ma_co_so:
        raise HTTPException(status_code=403, detail="Tài khoản chưa được gán cơ sở y tế.")
    return ma_co_so


def require_clinical_facility_access(user: UserModel, ma_co_so: str | None) -> None:
    """Enforce facility access for clinical resources; global ADMIN scope does not apply."""
    ma_co_so_nguoi_dung = require_clinical_facility_scope(user)
    if not ma_co_so or ma_co_so_nguoi_dung != ma_co_so:
        raise HTTPException(status_code=403, detail="Không có quyền truy cập dữ liệu của cơ sở khác.")


def yeu_cau_truy_cap_doc_ca_benh(db: Session, user: UserModel, study: StudyModel) -> None:
    if not study:
        raise HTTPException(status_code=404, detail="Không tìm thấy ca khám.")
    try:
        require_clinical_facility_access(user, study.facility_id)
        assignee_id = getattr(study, "assignee_id", None)
        if assignee_id and assignee_id != user.id:
            raise HTTPException(status_code=403, detail="Không có quyền xem ca này.")
    except HTTPException as error:
        if error.status_code == 403:
            db.rollback()
            record_clinical_access(
                db,
                user,
                loai_hanh_dong="CLINICAL_CASE_ACCESS_DENIED",
                ten_thuc_the="study",
                ma_thuc_the=study.id,
                outcome="DENIED",
            )
            raise HTTPException(status_code=404, detail="Không tìm thấy ca khám.") from error
        raise


def require_case_edit_access(db: Session, user: UserModel, study: StudyModel) -> None:
    yeu_cau_truy_cap_doc_ca_benh(db, user, study)
