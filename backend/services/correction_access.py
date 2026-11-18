"""Narrow access rules for clinical case corrections."""

from fastapi import HTTPException
from sqlalchemy.orm import Session

from backend.db.database import StudyModel, UserModel
from backend.services.audit_service import record_clinical_access
from backend.services.facility_service import kiem_tra_truy_cap_co_so
from backend.services.user_roles import co_vai_tro

FINAL_CASE_STATUSES = frozenset({"SIGNED_PRELIM", "APPROVED", "LOCKED"})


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


def yeu_cau_truy_cap_doc_ca_benh(db: Session, user: UserModel, study: StudyModel) -> None:
    if not study:
        raise HTTPException(status_code=404, detail="Không tìm thấy ca khám.")
    try:
        if getattr(user, "is_active", True) is False or not (co_vai_tro(user, "DOCTOR") or co_vai_tro(user, "ADMIN")):
            raise HTTPException(status_code=403, detail="Không có quyền xem ca này.")
        kiem_tra_truy_cap_co_so(user, study.facility_id)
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


def yeu_cau_quyen_sua_ca_benh(
    db: Session, user: UserModel, study: StudyModel, *, allow_finalized: bool = False
) -> None:
    yeu_cau_truy_cap_doc_ca_benh(db, user, study)
    # Administrative visibility never grants clinical writes. Dual-role clinicians
    # retain their existing within-facility supervisory workflow.
    if study.facility_id:
        yeu_cau_truy_cap_co_so_lam_sang(user, study.facility_id)
    if study.assignee_id and study.assignee_id != user.id and not co_vai_tro(user, "ADMIN"):
        raise HTTPException(
            status_code=403,
            detail="Phân công hồ sơ đã thay đổi. Hồ sơ chỉ được xem; vui lòng cập nhật bác sĩ phụ trách để tiếp tục khám.",
        )
    if not allow_finalized and study.status in FINAL_CASE_STATUSES:
        raise HTTPException(status_code=409, detail="Ca khám đã hoàn tất; chỉ được xem kết quả.")


# Backward compatibility alias
require_case_edit_access = yeu_cau_quyen_sua_ca_benh
