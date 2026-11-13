"""Narrow access rules for clinical case corrections."""

from fastapi import HTTPException
from sqlalchemy.orm import Session

from backend.db.database import StudyModel, UserModel
from backend.services.audit_service import record_clinical_access
from backend.services.user_roles import has_role


def require_clinical_facility_scope(user: UserModel) -> str:
    """Return the facility scope for clinical work, without ADMIN-wide inheritance."""
    if not has_role(user, "DOCTOR"):
        raise HTTPException(status_code=403, detail="Không có quyền truy cập dữ liệu lâm sàng.")
    ma_co_so = getattr(user, "facility_id", None)
    if not ma_co_so:
        raise HTTPException(status_code=403, detail="Tài khoản chưa được gán cơ sở y tế.")
    return ma_co_so


def require_clinical_facility_access(user: UserModel, facility_id: str | None) -> None:
    """Enforce facility access for clinical resources; global ADMIN scope does not apply."""
    ma_co_so_nguoi_dung = require_clinical_facility_scope(user)
    if not facility_id or ma_co_so_nguoi_dung != facility_id:
        raise HTTPException(status_code=403, detail="Không có quyền truy cập dữ liệu của cơ sở khác.")


def require_case_read_access(db: Session, user: UserModel, study: StudyModel) -> None:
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
                action_type="CLINICAL_CASE_ACCESS_DENIED",
                entity_name="study",
                entity_id=study.id,
                outcome="DENIED",
            )
            raise HTTPException(status_code=404, detail="Không tìm thấy ca khám.") from error
        raise


def require_case_edit_access(db: Session, user: UserModel, study: StudyModel) -> None:
    require_case_read_access(db, user, study)
