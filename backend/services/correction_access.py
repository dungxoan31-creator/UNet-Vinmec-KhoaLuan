"""Narrow access rules for clinical case corrections."""

from fastapi import HTTPException
from sqlalchemy.orm import Session

from backend.db.database import StudyModel, UserModel
from backend.services.facility_service import check_facility_access


def require_case_read_access(db: Session, user: UserModel, study: StudyModel) -> None:
    check_facility_access(user, study.facility_id)
    if user.role == "DOCTOR":
        return
    if user.role in {"SENIOR", "TK"} and study.status == "SIGNED_PRELIM":
        return
    raise HTTPException(status_code=403, detail="Không có quyền xem ca này.")


def require_case_edit_access(db: Session, user: UserModel, study: StudyModel) -> None:
    require_case_read_access(db, user, study)
