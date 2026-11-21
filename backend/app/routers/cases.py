"""
Clinical Cases CRUD and Sample Cases endpoints.
"""

import base64
import hashlib
import hmac
import json
import logging
import os
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any, Literal
from uuid import UUID
from zoneinfo import ZoneInfo

import cv2
from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from fastapi.responses import FileResponse
from sqlalchemy import and_, asc, case, desc, func, or_
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session, joinedload, selectinload

from backend.app.config import SYNTHETIC_DEMO_MODE, UPLOAD_DIR
from backend.app.security import get_current_user, require_admin, require_case_reader, require_clinical
from backend.core.case_idempotency import (
    case_create_idempotency_digest,
    case_create_payload_digest,
)
from backend.core.patient_identity import ma_bam_ma_benh_nhan
from backend.core.study_domains import (
    REPORT_FINAL_STATUSES,
    REPORT_REVIEWED_STATUSES,
    ExamStatus,
    LegacyCaseStatus,
    has_completed_review,
)
from backend.db.database import (
    THU_MUC_CO_SO_VINMEC,
    AuditLogModel,
    CaseLeaseModel,
    FacilityModel,
    HITLEventModel,
    HITLSessionModel,
    ImageModel,
    ManualMaskDraftModel,
    NotificationModel,
    PatientDirectoryModel,
    PatientModel,
    PendingFileDeletionModel,
    PredictionModel,
    ReviewBatchModel,
    ReviewModel,
    StudyModel,
    UIEventModel,
    UserModel,
    VisitNumberCapacityExceeded,
    lay_db,
)
from backend.schemas.schemas import (
    AssessmentSuggestionRequest,
    CaseAssignRequest,
    CaseClaimResponse,
    CaseCreateResponse,
    CaseDetailResponse,
    CaseIntakeSidesRequest,
    CaseItem,
    CaseLeaseReleaseRequest,
    CaseLeaseRequest,
    CaseLockResponse,
    CaseReviewVersion,
    CaseSearchRequest,
    CaseTimelineEntry,
    ClinicalSignOffRequest,
    ClinicalSignOffResponse,
    CreateCaseRequest,
    ExamTransitionRequest,
    ExamTransitionResponse,
    ManualCalibrationRequest,
    ManualMaskDraftCreateRequest,
    OvarianVolumeRequest,
    WorkspaceCaseSearchResponse,
)
from backend.services.audit_service import record_clinical_access
from backend.services.auto_assessment_service import generate_auto_assessment
from backend.services.calibration_service import calibrate_by_two_point_caliper
from backend.services.case_lease_service import (
    chiem_giu_quyen_giu_ca_benh,
    co_quyen_giu_ca_benh_dang_hoat_dong,
    giai_phong_quyen_giu_ca_benh,
    khoa_ca_benh_de_ghi,
    thu_hoi_moi_quyen_giu_ca_benh,
    yeu_cau_quyen_giu_ca_benh_dang_hoat_dong,
)
from backend.services.correction_access import (
    directory_exam_doctor,
    require_case_edit_access,
    require_clinical_facility_access,
    require_clinical_facility_scope,
    scope_clinical_cases,
    yeu_cau_truy_cap_doc_ca_benh,
)
from backend.services.facility_service import kiem_tra_truy_cap_co_so
from backend.services.file_deletion_service import (
    enqueue_upload_deletions,
    retry_pending_file_deletions,
)
from backend.services.image_classifier import withhold_normal_ovary_suggestion
from backend.services.image_service import (
    decode_ultrasound_image,
    lay_hieu_chuan_anh,
)
from backend.services.measurement_safety import (
    TRUSTED_CALIBRATION_SOURCES,
    prediction_measurements_match_calibration,
)
from backend.services.measurement_safety import (
    is_finite_physical_value as _finite_physical_value,
)
from backend.services.measurement_safety import (
    strip_unverified_physical_measurements as _strip_unverified_physical_measurements,
)
from backend.services.ovarian_volume_service import danh_gia_hinh_thai_buong_trung
from backend.services.patient_identity import get_or_create_patient, ma_hien_thi_benh_nhan
from backend.services.report_generator import MedicalReportGenerator, VerifiedSignoffContext
from backend.services.review_service import (
    prepare_legacy_active_learning_cleanup,
    remove_legacy_active_learning_samples,
)
from backend.services.user_roles import co_vai_tro

router = APIRouter(tags=["Clinical Cases"])
logger = logging.getLogger(__name__)


class _CaseDetailWithImageLifecycle(CaseDetailResponse):
    """Expose image lifecycle fields without changing the shared response contract."""

    images: list[dict[str, Any]]


def _nguon_hieu_chuan_ban_xem_xet_da_xac_minh(review):
    feedback = review.hitl_feedback if isinstance(review.hitl_feedback, dict) else {}
    context = feedback.get("measurement_context")
    if (
        isinstance(context, dict)
        and context.get("version") == 1
        and context.get("status") == "AVAILABLE"
        and context.get("calibration_source") in TRUSTED_CALIBRATION_SOURCES
    ):
        return context["calibration_source"]
    return None


def _phan_hoi_nguoi_dung_ban_xem_xet_an_toan(review, nguon_da_xac_minh):
    feedback = review.hitl_feedback if isinstance(review.hitl_feedback, dict) else {}
    safe_feedback = dict(feedback)
    manual = feedback.get("manual_measurements")
    if not isinstance(manual, dict):
        return safe_feedback
    safe_manual = {}
    for nhan, phep_do in manual.items():
        if not isinstance(phep_do, dict):
            safe_manual[nhan] = phep_do
            continue
        source_matches = (
            nguon_da_xac_minh is not None
            and phep_do.get("calibrated") is True
            and phep_do.get("calibration_source") == nguon_da_xac_minh
            and _finite_physical_value(phep_do.get("diameter_mm"))
        )
        safe_manual[nhan] = dict(phep_do) if source_matches else _strip_unverified_physical_measurements(phep_do)
    safe_feedback["manual_measurements"] = safe_manual
    return safe_feedback


def _xac_minh_commit_xoa_ca_benh(bind, ma_ca_chup: str, ma_tac_nhan: str, deletion_ids: list[str]) -> bool | None:
    """Return True/False for a confirmed delete outcome, or None when uncertain."""
    if bind is None:
        return None
    try:
        with Session(bind=bind) as verify_db:
            if verify_db.get(StudyModel, ma_ca_chup) is not None:
                return False
            audit_exists = (
                verify_db.query(AuditLogModel.id)
                .filter_by(
                    entity_name="study",
                    entity_id=ma_ca_chup,
                    action_type="CLINICAL_CASE_DELETE",
                    actor_id=ma_tac_nhan,
                )
                .first()
                is not None
            )
            if not audit_exists:
                return None
            if deletion_ids:
                persisted_deletions = (
                    verify_db.query(PendingFileDeletionModel.id)
                    .filter(PendingFileDeletionModel.id.in_(deletion_ids))
                    .count()
                )
                if persisted_deletions != len(deletion_ids):
                    return None
            return True
    except Exception:
        return None


def _retry_case_file_deletions(bind, goc_tai_len: Path, deletion_ids: list[str]) -> bool:
    """Retry committed file deletions independently of the case transaction session."""
    if not deletion_ids:
        return False
    if bind is None:
        logger.error(
            "Case was deleted but its file cleanup could not obtain a database bind.",
            extra={"case_delete_cleanup_pending": True},
        )
        return True
    try:
        with Session(bind=bind) as cleanup_db:
            return retry_pending_file_deletions(cleanup_db, goc_tai_len, deletion_ids)
    except Exception as exc:
        logger.error(
            "Case was deleted but outbox retry did not complete; startup will retry.",
            extra={
                "case_delete_cleanup_pending": True,
                "cleanup_error_type": type(exc).__name__,
            },
        )
        return True


def _phan_hoi_ban_nhap_mat_na_thu_cong(draft: ManualMaskDraftModel) -> dict[str, object]:
    return {
        "request_id": draft.request_id,
        "revision": draft.revision,
        "provenance": draft.provenance,
        "mask_rle": draft.mask_rle,
        "draft_only": True,
    }


def _bat_dau_ghi_ban_nhap_mat_na_thu_cong(db: Session) -> None:
    """Serialize SQLite compare-and-swap writes before reading the current revision."""
    if db.get_bind().dialect.name == "sqlite":
        db.connection().exec_driver_sql("BEGIN IMMEDIATE")


def _same_manual_mask_draft_request(
    draft: ManualMaskDraftModel,
    ma_ca_chup: str,
    ma_anh: str,
    ma_nguoi_dung: str,
    request: ManualMaskDraftCreateRequest,
) -> bool:
    return (
        draft.study_id == ma_ca_chup
        and draft.image_id == ma_anh
        and draft.actor_user_id == ma_nguoi_dung
        and draft.expected_revision == request.expected_revision
        and draft.provenance == request.provenance
        and draft.mask_rle == request.mask_rle.model_dump()
    )


@router.get("/api/cases/{study_id}/images/{image_id}/manual-mask-drafts")
def get_manual_mask_draft(
    study_id: str,
    image_id: str,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(lay_db),
):
    study = (
        db.query(StudyModel)
        .filter(
            or_(
                StudyModel.id == study_id,
                StudyModel.visit_no == study_id,
            )
        )
        .first()
    )
    if not study:
        raise HTTPException(status_code=404, detail="Case not found.")
    yeu_cau_truy_cap_doc_ca_benh(db, current_user, study)
    anh = db.query(ImageModel.id).filter(ImageModel.id == image_id, ImageModel.study_id == study_id).first()
    if not anh:
        raise HTTPException(status_code=404, detail="Image not found for this case.")

    latest = (
        db.query(ManualMaskDraftModel)
        .filter(ManualMaskDraftModel.study_id == study_id, ManualMaskDraftModel.image_id == image_id)
        .order_by(ManualMaskDraftModel.revision.desc())
        .first()
    )
    return {
        "latest": _phan_hoi_ban_nhap_mat_na_thu_cong(latest) if latest else None,
        "revision": latest.revision if latest else 0,
    }


@router.post("/api/cases/{study_id}/images/{image_id}/manual-mask-drafts")
def save_manual_mask_draft(
    study_id: str,
    image_id: str,
    request: ManualMaskDraftCreateRequest,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(lay_db),
):
    _bat_dau_ghi_ban_nhap_mat_na_thu_cong(db)
    study = (
        db.query(StudyModel)
        .filter(
            or_(
                StudyModel.id == study_id,
                StudyModel.visit_no == study_id,
            )
        )
        .first()
    )
    if not study:
        db.rollback()
        raise HTTPException(status_code=404, detail="Case not found.")
    require_case_edit_access(db, current_user, study)
    if study.report_status in {"SIGNED_PRELIM", "APPROVED", "LOCKED"}:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Ca khám đã được khóa hồ sơ lâm sàng, không thể thay đổi dữ liệu.",
        )
    anh = db.query(ImageModel.id).filter(ImageModel.id == image_id, ImageModel.study_id == study_id).first()
    if not anh:
        db.rollback()
        raise HTTPException(status_code=404, detail="Image not found for this case.")

    yeu_cau_quyen_giu_ca_benh_dang_hoat_dong(
        db,
        study_id,
        current_user,
        request.lease_token,
        request.page_instance_id,
    )
    existing = db.query(ManualMaskDraftModel).filter_by(request_id=request.request_id).first()
    if existing:
        if _same_manual_mask_draft_request(existing, study_id, image_id, str(current_user.id), request):
            db.commit()
            return _phan_hoi_ban_nhap_mat_na_thu_cong(existing)
        db.rollback()
        raise HTTPException(status_code=409, detail="The draft request ID was already used with different content.")

    latest_revision = (
        db.query(func.max(ManualMaskDraftModel.revision))
        .filter(ManualMaskDraftModel.study_id == study_id, ManualMaskDraftModel.image_id == image_id)
        .scalar()
    ) or 0
    if request.expected_revision != latest_revision:
        db.rollback()
        raise HTTPException(status_code=409, detail="The mask draft changed; refresh it before applying this update.")

    draft = ManualMaskDraftModel(
        id=str(uuid.uuid4()),
        request_id=request.request_id,
        study_id=study_id,
        image_id=image_id,
        revision=latest_revision + 1,
        expected_revision=request.expected_revision,
        actor_user_id=str(current_user.id),
        provenance=request.provenance,
        mask_rle=request.mask_rle.model_dump(),
    )
    db.add(draft)
    study.visit_updated_at = datetime.now(UTC)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        existing = db.query(ManualMaskDraftModel).filter_by(request_id=request.request_id).first()
        if existing and _same_manual_mask_draft_request(existing, study_id, image_id, str(current_user.id), request):
            return _phan_hoi_ban_nhap_mat_na_thu_cong(existing)
        raise HTTPException(
            status_code=409, detail="The mask draft changed; refresh it before applying this update."
        ) from exc
    return _phan_hoi_ban_nhap_mat_na_thu_cong(draft)


@router.post("/api/workspace/cases/{study_id}/lease")
def post_case_lease(
    study_id: str,
    request: CaseLeaseRequest,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(lay_db),
):
    if not co_vai_tro(current_user, "DOCTOR"):
        raise HTTPException(status_code=403, detail="Không có quyền thao tác phiên chỉnh sửa ca.")
    study = (
        db.query(StudyModel)
        .filter(
            or_(
                StudyModel.id == study_id,
                StudyModel.visit_no == study_id,
            )
        )
        .first()
    )
    if not study:
        raise HTTPException(status_code=404, detail="Case not found.")
    require_case_edit_access(db, current_user, study)
    return chiem_giu_quyen_giu_ca_benh(
        db,
        study_id,
        current_user,
        request.tab_id,
        request.page_instance_id,
        request.lease_token,
    )


@router.delete("/api/workspace/cases/{study_id}/lease")
def delete_case_lease(
    study_id: str,
    request: CaseLeaseReleaseRequest,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(lay_db),
):
    if not co_vai_tro(current_user, "DOCTOR"):
        raise HTTPException(status_code=403, detail="Không có quyền đóng phiên chỉnh sửa ca.")
    return giai_phong_quyen_giu_ca_benh(
        db,
        study_id,
        current_user,
        request.lease_token,
        request.page_instance_id,
    )


@router.post("/api/cases/{study_id}/lock", response_model=CaseLockResponse)
def lock_case(
    study_id: str,
    current_user: UserModel = Depends(require_clinical),
    db: Session = Depends(lay_db),
):
    if not co_vai_tro(current_user, "DOCTOR"):
        raise HTTPException(status_code=403, detail="Chỉ bác sĩ (DOCTOR) mới có quyền khóa ca khám.")
    study = (
        db.query(StudyModel)
        .filter(
            or_(
                StudyModel.id == study_id,
                StudyModel.visit_no == study_id,
            )
        )
        .first()
    )
    if not study:
        raise HTTPException(status_code=404, detail="Case not found.")
    require_case_edit_access(db, current_user, study, allow_finalized=True)
    khoa_ca_benh_de_ghi(db, study.id)
    db.refresh(study)
    require_case_edit_access(db, current_user, study, allow_finalized=True)

    if study.report_status == "LOCKED":
        return CaseLockResponse(
            study_id=study.id,
            status="LOCKED",
            locked_at=datetime.now(UTC),
            locked_by=current_user.username,
            message="Ca khám đã ở trạng thái khóa hồ sơ lâm sàng.",
        )

    if not study.images:
        raise HTTPException(status_code=422, detail="Ca chụp chưa có hình ảnh, không thể khóa hồ sơ.")

    if study.report_status not in {"REVIEWED", "SIGNED_PRELIM", "APPROVED"}:
        raise HTTPException(status_code=422, detail="Ca chụp chưa hoàn tất rà soát đầy đủ, không thể khóa hồ sơ.")

    now = datetime.now(UTC)
    study.report_status = "LOCKED"
    study.visit_updated_at = now

    thu_hoi_moi_quyen_giu_ca_benh(db, study.id)

    audit = AuditLogModel(
        entity_name="study",
        entity_id=study.id,
        action_type="CASE_LOCKED",
        actor_id=str(current_user.id),
        details={
            "study_id": study.id,
            "locked_by": current_user.username,
            "facility_id": study.facility_id,
        },
        timestamp=now,
    )
    db.add(audit)
    db.commit()
    db.refresh(study)

    return CaseLockResponse(
        study_id=study.id,
        status="LOCKED",
        locked_at=now,
        locked_by=current_user.username,
        message="Ca khám đã được khóa hồ sơ lâm sàng thành công.",
    )


_EXAM_TRANSITIONS = {
    "start": (ExamStatus.WAITING, ExamStatus.IN_PROGRESS, "EXAM_STARTED", "Ca khám phải đang chờ khám."),
    "complete": (ExamStatus.IN_PROGRESS, ExamStatus.COMPLETED, "EXAM_COMPLETED", "Ca khám phải đang khám."),
    "reopen": (ExamStatus.COMPLETED, ExamStatus.IN_PROGRESS, "EXAM_REOPENED", "Ca khám phải đã khám."),
}


def _validate_exam_completion(study: StudyModel) -> None:
    superseded = {image.replaces_image_id for image in study.images if image.replaces_image_id}
    images = [image for image in study.images if image.id not in superseded]
    missing = []
    if not images:
        missing.append("tải ít nhất một ảnh siêu âm")
    elif len(images) > 2:
        missing.append("giữ tối đa hai ảnh siêu âm trong ca")
    if study.ovary_side == "BOTH" and not {"L", "R"}.issubset(image.laterality for image in images):
        missing.append("bổ sung ảnh cho đủ hai bên trái và phải")
    for index, image in enumerate(images, 1):
        side = {"L": "bên trái", "R": "bên phải"}.get(image.laterality, f"số {index}")
        if image.quality_status in {"NEEDS_REUPLOAD", "REJECTED"}:
            missing.append(f"tải lại ảnh {side}")
        review = max(image.reviews, key=lambda row: (row.created_at is not None, row.created_at, row.id), default=None)
        if review is None or not has_completed_review(review.doctor_id, review.hitl_feedback):
            missing.append(f"lưu rà soát hoàn chỉnh cho ảnh {side}")
    if images and not missing and study.report_status not in REPORT_REVIEWED_STATUSES:
        missing.append("lưu xác nhận rà soát toàn bộ ca khám")
    if missing:
        raise HTTPException(status_code=422, detail="Cần " + " · ".join(missing) + ".")


@router.post("/api/cases/{study_id}/exam-status", response_model=ExamTransitionResponse)
def transition_exam_status(
    study_id: str,
    payload: ExamTransitionRequest,
    db: Session = Depends(lay_db),
    current_user: UserModel = Depends(require_clinical),
    lease_token: Annotated[str | None, Header(alias="X-Case-Lease-Token")] = None,
    page_instance_id: Annotated[str | None, Header(alias="X-Case-Page-Instance-Id")] = None,
):
    study = db.get(StudyModel, study_id)
    yeu_cau_truy_cap_doc_ca_benh(db, current_user, study)
    if payload.action == "reopen":
        if not co_vai_tro(current_user, "ADMIN"):
            raise HTTPException(status_code=403, detail="Chỉ quản trị viên có quyền lâm sàng mới được mở lại ca khám.")
        if not payload.reason:
            raise HTTPException(status_code=422, detail="Cần nhập lý do mở lại ca khám.")

    try:
        khoa_ca_benh_de_ghi(db, study_id)
        db.refresh(study)
        yeu_cau_truy_cap_doc_ca_benh(db, current_user, study)
        if payload.action == "start" and study.assignee_id != current_user.id:
            raise HTTPException(status_code=403, detail="Chỉ bác sĩ được phân công ca mới có thể bắt đầu khám.")
        source, target, audit_action, error = _EXAM_TRANSITIONS[payload.action]
        if study.exam_status != source:
            raise HTTPException(status_code=409, detail=error)
        if study.review_revision != payload.expected_revision:
            raise HTTPException(status_code=409, detail="Phiên bản ca khám đã thay đổi. Vui lòng tải lại.")
        if study.report_status == "LOCKED" or (
            payload.action != "complete" and study.report_status in REPORT_FINAL_STATUSES
        ):
            raise HTTPException(
                status_code=409,
                detail="Ca đã ký hoặc khóa. Cần quy trình mở khóa và tạo phiên bản mới trước khi chỉnh sửa.",
            )
        if co_quyen_giu_ca_benh_dang_hoat_dong(db, study_id):
            yeu_cau_quyen_giu_ca_benh_dang_hoat_dong(
                db,
                study_id,
                current_user,
                lease_token,
                page_instance_id,
                allow_reviewed=True,
                expected_revision=payload.expected_revision,
            )
        if payload.action == "complete":
            _validate_exam_completion(study)
        elif payload.action == "reopen":
            study.report_status = "PARTIALLY_REVIEWED"

        now = datetime.now(UTC)
        study.exam_status = target
        study.review_revision += 1
        study.visit_updated_at = now
        if payload.action == "complete":
            thu_hoi_moi_quyen_giu_ca_benh(db, study_id)
        details = {
            "from_status": source,
            "to_status": target,
            "facility_id": study.facility_id,
            "review_revision": study.review_revision,
        }
        if payload.action == "reopen":
            details["reason"] = payload.reason
        db.add(
            AuditLogModel(
                entity_name="study",
                entity_id=study_id,
                action_type=audit_action,
                actor_id=current_user.id,
                details=details,
                timestamp=now,
            )
        )
        result = ExamTransitionResponse(
            study_id=study_id,
            exam_status=target,
            report_status=study.report_status,
            review_revision=study.review_revision,
        )
        db.commit()
    except HTTPException:
        db.rollback()
        raise
    except OperationalError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Ca khám đang được cập nhật. Vui lòng tải lại.") from exc
    return result


@router.get("/api/cases/{study_id}/assignment-options")
def get_case_assignment_options(
    study_id: str,
    db: Session = Depends(lay_db),
    current_user: UserModel = Depends(get_current_user),
):
    study = db.get(StudyModel, study_id)
    if not study:
        raise HTTPException(status_code=404, detail="Không tìm thấy ca khám.")
    if co_vai_tro(current_user, "ADMIN"):
        kiem_tra_truy_cap_co_so(current_user, study.facility_id)
    else:
        yeu_cau_truy_cap_doc_ca_benh(db, current_user, study)
    query = db.query(UserModel).filter(UserModel.facility_id == study.facility_id, UserModel.is_active.is_(True))
    if not co_vai_tro(current_user, "ADMIN"):
        query = query.filter(UserModel.id == current_user.id)
    doctors = [
        {"id": doctor.id, "full_name": doctor.full_name or doctor.username}
        for doctor in query.order_by(UserModel.full_name, UserModel.id).all()
        if co_vai_tro(doctor, "DOCTOR")
    ]
    assigned = db.get(UserModel, study.assignee_id) if study.assignee_id else None
    return {
        "study_id": study.id,
        "assignee_id": study.assignee_id,
        "assigned_physician_name": (assigned.full_name or assigned.username) if assigned else None,
        "review_revision": study.review_revision or 0,
        "doctors": doctors,
    }


@router.post("/api/workspace/cases/{study_id}/assign")
@router.post("/api/cases/{study_id}/assign")
def assign_case(
    study_id: str,
    payload: CaseAssignRequest,
    db: Session = Depends(lay_db),
    current_user: UserModel = Depends(get_current_user),
):
    study = (
        db.query(StudyModel)
        .filter(
            or_(
                StudyModel.id == study_id,
                StudyModel.visit_no == study_id,
            )
        )
        .first()
    )
    if not study:
        raise HTTPException(status_code=404, detail="Không tìm thấy ca khám.")
    is_admin = co_vai_tro(current_user, "ADMIN")
    if is_admin:
        kiem_tra_truy_cap_co_so(current_user, study.facility_id)
    else:
        require_clinical_facility_access(current_user, study.facility_id)
    if payload.expected_revision is None:
        raise HTTPException(status_code=422, detail="Cần phiên bản hồ sơ hiện tại để cập nhật phân công.")
    if not is_admin:
        if payload.assignee_id != current_user.id:
            raise HTTPException(status_code=403, detail="Bác sĩ chỉ được nhận phân công cho chính mình.")
    # Shared with lease acquisition and initial uploads: assignment cannot race
    # either operation between the lock check and commit.
    try:
        khoa_ca_benh_de_ghi(db, study.id)
        db.refresh(study)
    except OperationalError as exc:
        db.rollback()
        raise HTTPException(
            status_code=409, detail="Ca khám đang được cập nhật. Vui lòng tải lại trước khi đổi phân công."
        ) from exc
    if is_admin:
        kiem_tra_truy_cap_co_so(current_user, study.facility_id)
    else:
        require_clinical_facility_access(current_user, study.facility_id)
        if study.assignee_id not in (None, current_user.id):
            raise HTTPException(status_code=409, detail="Ca khám đã có bác sĩ phụ trách.")
    expected = payload.expected_revision
    if study.review_revision != expected:
        raise HTTPException(status_code=409, detail="Phân công hoặc dữ liệu ca đã thay đổi; vui lòng tải lại.")
    if not is_admin and (study.exam_status == ExamStatus.COMPLETED or study.report_status in REPORT_REVIEWED_STATUSES):
        raise HTTPException(status_code=409, detail="Ca khám đã hoàn tất; không thể tự nhận phân công.")

    target_user = db.query(UserModel).filter(UserModel.id == payload.assignee_id).first()
    if not target_user:
        raise HTTPException(status_code=404, detail="Không tìm thấy người dùng được phân công.")
    if not target_user.is_active or not co_vai_tro(target_user, "DOCTOR"):
        raise HTTPException(status_code=422, detail="Chỉ có thể phân công cho bác sĩ đang hoạt động.")
    if not study.facility_id or target_user.facility_id != study.facility_id:
        raise HTTPException(status_code=403, detail="Bác sĩ được phân công phải thuộc cùng cơ sở y tế với ca khám.")

    if study.assignee_id == target_user.id:
        return {
            "status": "SUCCESS",
            "study_id": study.id,
            "assignee_id": target_user.id,
            "review_revision": study.review_revision,
        }
    now_utc = datetime.now(UTC)
    active_lease = (
        db.query(CaseLeaseModel)
        .filter(CaseLeaseModel.study_id == study.id, CaseLeaseModel.expires_at > now_utc)
        .first()
    )
    if active_lease:
        holder = db.query(UserModel).filter(UserModel.id == active_lease.owner_user_id).first()
        holder_name = (holder.full_name or holder.username) if holder else "khác"
        exp_dt = active_lease.expires_at
        if exp_dt.tzinfo is None:
            exp_dt = exp_dt.replace(tzinfo=UTC)
        expiry_str = exp_dt.astimezone(ZoneInfo("Asia/Ho_Chi_Minh")).strftime("%H:%M")
        raise HTTPException(
            status_code=409,
            detail=f"Ca khám đang được BS {holder_name} chỉnh sửa (hết hạn lúc {expiry_str}). Vui lòng đợi hoặc liên hệ bác sĩ.",
        )
    previous_id = study.assignee_id
    changed = (
        db.query(StudyModel)
        .filter(
            StudyModel.id == study.id,
            StudyModel.review_revision == expected,
            StudyModel.assignee_id == previous_id,
        )
        .update(
            {
                StudyModel.assignee_id: target_user.id,
                StudyModel.review_revision: expected + 1,
                StudyModel.visit_updated_at: datetime.now(UTC),
            },
            synchronize_session=False,
        )
    )
    if changed != 1:
        db.rollback()
        raise HTTPException(status_code=409, detail="Phân công ca đã thay đổi; vui lòng tải lại.")
    db.add(
        AuditLogModel(
            entity_name="study",
            entity_id=study.id,
            action_type="CASE_REASSIGNED",
            actor_id=current_user.id,
            details={
                "previous_assignee_id": previous_id,
                "assignee_id": target_user.id,
                "facility_id": study.facility_id,
                "review_revision": expected + 1,
            },
            timestamp=now_utc,
        )
    )
    if target_user.id != current_user.id:
        study_display_code = f"Visit {study.visit_no}" if study.visit_no else "Chưa cấp mã Visit"
        db.add(
            NotificationModel(
                id=str(uuid.uuid4()),
                recipient_id=target_user.id,
                facility_id=study.facility_id,
                study_id=study.id,
                event_type="CASE_ASSIGNED",
                title=f"Phân công ca siêu âm: {study_display_code}",
                message=f"Bác sĩ được giao ca {study_display_code}.",
                is_read=False,
                created_at=now_utc,
                dedup_key=f"CASE_ASSIGNED:{study.id}:{uuid.uuid4()}",
            )
        )
    db.commit()
    return {"status": "SUCCESS", "study_id": study.id, "assignee_id": target_user.id, "review_revision": expected + 1}


@router.post("/api/workspace/cases/{study_id}/claim", response_model=CaseClaimResponse)
@router.post("/api/cases/{study_id}/claim", response_model=CaseClaimResponse)
def claim_case(
    study_id: str,
    db: Session = Depends(lay_db),
    current_user: UserModel = Depends(require_clinical),
):
    # Compatibility for an explicit claim action; opening/reading never calls it.
    study = db.get(StudyModel, study_id)
    if study is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy ca khám.")
    require_clinical_facility_access(current_user, study.facility_id)
    if study.assignee_id not in (None, current_user.id):
        raise HTTPException(
            status_code=409, detail="Ca khám đã có bác sĩ phụ trách. Liên hệ quản trị viên để chuyển giao."
        )
    result = assign_case(
        study_id,
        CaseAssignRequest(assignee_id=current_user.id, expected_revision=study.review_revision or 0),
        db,
        current_user,
    )
    return CaseClaimResponse(status="CLAIMED", study_id=study_id, assignee_id=result["assignee_id"])


def _case_create_matches_request(study: StudyModel, ma_bam_payload: str) -> bool:
    return study.idempotency_request_digest == ma_bam_payload


def _phan_hoi_tao_ca_benh(study: StudyModel, *, replayed: bool = False) -> dict:
    return {
        "study_id": study.id,
        "visit_no": study.visit_no,
        "patient_id": ma_hien_thi_benh_nhan(study.patient, ma_co_so=study.facility_id),
        "patient_linked": bool(study.patient_id or study.patient_directory_id),
        "patient_directory_id": study.patient_directory_id,
        "patient_name": study.directory_patient.display_name if study.directory_patient else None,
        "patient_age": study.patient_age or (study.patient.age_bucket if study.patient else None),
        "menopausal_status": study.menopausal_status,
        "study_date": study.study_date,
        "status": study.status,
        "exam_status": study.exam_status,
        "assignee_id": study.assignee_id,
        "review_revision": study.review_revision or 0,
        "ovary_side": study.ovary_side,
        "contralateral_status": study.contralateral_status,
        "message": (
            "Ca đã được khởi tạo trước đó; tiếp tục dùng ca này." if replayed else "Khởi tạo ca khám mới thành công."
        ),
    }


def _ca_chup_idempotent(db: Session, digest: str) -> StudyModel | None:
    return (
        db.query(StudyModel)
        .options(joinedload(StudyModel.patient))
        .filter(StudyModel.idempotency_key_digest == digest)
        .first()
    )


@router.put("/api/cases/{study_id}/intake-sides", response_model=CaseCreateResponse)
def complete_intake_sides(
    study_id: str,
    req: CaseIntakeSidesRequest,
    lease_token: Annotated[str | None, Header(alias="X-Case-Lease-Token")] = None,
    page_instance_id: Annotated[str | None, Header(alias="X-Case-Page-Instance-Id")] = None,
    current_user: UserModel = Depends(require_clinical),
    db: Session = Depends(lay_db),
):
    study = (
        db.query(StudyModel)
        .filter(
            or_(
                StudyModel.id == study_id,
                StudyModel.visit_no == study_id,
            )
        )
        .first()
    )
    require_case_edit_access(db, current_user, study)
    if study.report_status != "PENDING" or db.query(ImageModel.id).filter(ImageModel.study_id == study_id).first():
        raise HTTPException(status_code=409, detail="Laterality can only be completed before uploading images.")
    if req.active_ovary_side != "BOTH" and req.contralateral_status not in {"NOT_VISUALIZED", "SURGICALLY_ABSENT"}:
        raise HTTPException(status_code=422, detail="Specify the status of the side without images.")
    changed = (study.ovary_side, study.contralateral_status, study.menopausal_status) != (
        req.active_ovary_side,
        req.contralateral_status,
        req.menopausal_status,
    )
    yeu_cau_quyen_giu_ca_benh_dang_hoat_dong(
        db,
        study_id,
        current_user,
        lease_token,
        page_instance_id,
        expected_revision=req.expected_revision,
        advance_revision=changed,
    )
    db.refresh(study)
    if changed:
        study.ovary_side = req.active_ovary_side
        study.contralateral_status = req.contralateral_status
        study.menopausal_status = req.menopausal_status
        db.add(
            AuditLogModel(
                entity_name="study",
                entity_id=study.id,
                action_type="INTAKE_SIDES_UPDATED",
                actor_id=current_user.username,
                details={
                    "laterality": study.ovary_side,
                    "contralateral_status": study.contralateral_status,
                    "menopausal_status": study.menopausal_status,
                },
                timestamp=datetime.now(UTC),
            )
        )
    db.commit()
    return _phan_hoi_tao_ca_benh(study)


@router.post("/api/cases", response_model=CaseCreateResponse)
def create_new_case(
    req: CreateCaseRequest,
    idempotency_key: Annotated[UUID, Header(alias="Idempotency-Key")],
    current_user: UserModel = Depends(require_clinical),
    db: Session = Depends(lay_db),
):
    return create_study(req, idempotency_key, current_user, db)


def create_study(
    req: CreateCaseRequest,
    idempotency_key: UUID,
    current_user: UserModel,
    db: Session,
    *,
    visit_api: bool = False,
    visit_source_pid: str | None = None,
    initial_intake: tuple[str, list[tuple[str, str, str]]] | None = None,
    registration_payload: dict | None = None,
):
    """Create the single study record for a new encounter."""
    source_pid = visit_source_pid if visit_api else req.patient_id
    clean_pid = source_pid.strip() if source_pid is not None else None
    if source_pid is not None and not clean_pid:
        raise HTTPException(status_code=422, detail="Mã bệnh nhân không được để trống.")
    if clean_pid and SYNTHETIC_DEMO_MODE:
        is_synthetic_prefix = clean_pid.upper().startswith("DEMO-SYNTHETIC-")
        is_synthetic_range = clean_pid.isdigit() and 900000001 <= int(clean_pid) <= 900000300
        if not (is_synthetic_prefix or is_synthetic_range):
            raise HTTPException(
                status_code=422,
                detail="Chế độ demo chỉ cho phép PID mẫu từ 900000001 đến 900000300 hoặc mã DEMO-SYNTHETIC-*; không nhập thông tin bệnh nhân thật.",
            )
    if SYNTHETIC_DEMO_MODE and (req.patient_age or req.clinical_notes):
        raise HTTPException(
            status_code=422,
            detail="Sandbox demo không nhận tuổi hoặc ghi chú lâm sàng có thể chứa thông tin bệnh nhân.",
        )
    if SYNTHETIC_DEMO_MODE and req.patient_directory_id:
        raise HTTPException(status_code=422, detail="Sandbox tổng hợp không lưu danh sách bệnh nhân cơ sở.")
    if clean_pid and req.patient_directory_id:
        raise HTTPException(status_code=422, detail="Chọn hồ sơ danh sách hoặc mã nguồn, không gửi đồng thời cả hai.")

    clinical_facility_id = require_clinical_facility_scope(current_user)
    if req.facility_id and req.facility_id != clinical_facility_id:
        raise HTTPException(
            status_code=403,
            detail="Không có quyền tạo ca khám cho cơ sở khác.",
        )
    assigned_facility_id = clinical_facility_id

    idempotency_digest = case_create_idempotency_digest(idempotency_key, current_user.id)
    request_payload = req.model_dump(mode="json")
    if registration_payload is not None:
        request_payload = {"registration": registration_payload}
    if visit_api:
        request_payload.update(patient_id=clean_pid, study_date=None, visit_api=True)
    if initial_intake is not None:
        request_payload["initial_images"] = initial_intake[1]
    request_digest = case_create_payload_digest(request_payload, current_user.id)
    existing = _ca_chup_idempotent(db, idempotency_digest)
    if existing:
        yeu_cau_truy_cap_doc_ca_benh(db, current_user, existing)
        if not _case_create_matches_request(existing, request_digest):
            raise HTTPException(
                status_code=409,
                detail="Khóa thử lại đã được dùng cho dữ liệu intake khác. Mở intake mới trước khi tạo ca khác.",
            )
        return _phan_hoi_tao_ca_benh(existing, replayed=True)

    try:
        directory_patient = None
        if req.patient_directory_id:
            directory_record = (
                db.query(PatientDirectoryModel, directory_exam_doctor())
                .filter(
                    PatientDirectoryModel.id == req.patient_directory_id,
                    PatientDirectoryModel.facility_id == assigned_facility_id,
                    PatientDirectoryModel.is_active.is_(True),
                )
                .first()
            )
            if directory_record is None:
                raise HTTPException(status_code=404, detail="Không tìm thấy hồ sơ trong cơ sở hiện tại.")
            directory_patient, doctor_id = directory_record
            if doctor_id != current_user.id and not co_vai_tro(current_user, "ADMIN"):
                raise HTTPException(status_code=403, detail="Bạn cần được phân công hồ sơ để tạo ca khám mới.")
        benh_nhan = get_or_create_patient(
            db,
            clean_pid,
            req.patient_age,
            ma_co_so=assigned_facility_id,
        )

        study_id = initial_intake[0] if initial_intake is not None else str(uuid.uuid4())
        study = StudyModel(
            id=study_id,
            patient=benh_nhan,
            patient_id=benh_nhan.id if benh_nhan else None,
            directory_patient=directory_patient,
            patient_directory_id=directory_patient.id if directory_patient else None,
            patient_age=req.patient_age,
            menopausal_status=req.menopausal_status,
            study_date=req.study_date,
            idempotency_key_digest=idempotency_digest,
            idempotency_request_digest=request_digest,
            exam_status=ExamStatus.WAITING,
            probe_type=req.probe_type or None,
            ovary_side=req.active_ovary_side,
            contralateral_status=req.contralateral_status,
            clinical_indication=req.clinical_notes or None,
            facility_id=assigned_facility_id,
            assignee_id=directory_patient.received_by_id if registration_payload is not None else current_user.id,
        )
        db.add(study)
        if visit_api or initial_intake is not None or registration_payload is not None or directory_patient is not None:
            db.flush()
            db.add(
                AuditLogModel(
                    entity_name="study",
                    entity_id=study.id,
                    action_type="VISIT_CREATED",
                    actor_id=current_user.id,
                    details={"visit_code": study.visit_no, "facility_id": study.facility_id},
                )
            )
        if initial_intake is None:
            db.commit()
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=422, detail="Mã bệnh nhân nguồn không hợp lệ.") from exc
    except VisitNumberCapacityExceeded as exc:
        db.rollback()
        raise HTTPException(
            status_code=503,
            detail="Đã hết dải Visit No 6 chữ số. Cần quản trị viên xử lý trước khi tạo lượt mới.",
        ) from exc
    except IntegrityError:
        db.rollback()
        existing = _ca_chup_idempotent(db, idempotency_digest)
        if existing:
            yeu_cau_truy_cap_doc_ca_benh(db, current_user, existing)
            if not _case_create_matches_request(existing, request_digest):
                raise HTTPException(
                    status_code=409,
                    detail="Khóa thử lại đã được dùng cho dữ liệu intake khác. Mở intake mới trước khi tạo ca khác.",
                )
            return _phan_hoi_tao_ca_benh(existing, replayed=True)
        raise
    except Exception:
        db.rollback()
        raise

    return _phan_hoi_tao_ca_benh(study)


@router.get("/api/cases", response_model=list[CaseItem])
def list_cases(
    search: str | None = None,
    status: ExamStatus | LegacyCaseStatus | None = None,
    exam_status: ExamStatus | Literal["ALL"] | None = None,
    date: str | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
    current_user: UserModel = Depends(require_clinical),
    db: Session = Depends(lay_db),
):
    return _truy_van_danh_sach_ca_benh(
        search,
        status,
        date,
        limit,
        offset,
        db,
        cho_phep_pid_nguon=False,
        exam_status=exam_status,
        nguoi_dung_hien_tai=current_user,
    )


@router.post("/api/cases/search", response_model=list[CaseItem])
def search_cases(
    request: CaseSearchRequest,
    current_user: UserModel = Depends(require_clinical),
    db: Session = Depends(lay_db),
):
    """Search cases without placing a potentially identifying PID in the URL."""
    return _truy_van_danh_sach_ca_benh(
        request.search,
        request.status,
        request.date,
        request.limit,
        request.offset,
        db,
        cho_phep_pid_nguon=True,
        ma_benh_nhan=request.patient_id,
        statuses=request.statuses,
        exam_status=request.exam_status,
        exam_statuses=request.exam_statuses,
        report_status=request.report_status,
        sort=request.sort,
        direction=request.direction,
        nguoi_dung_hien_tai=current_user,
    )


def _filtered_cases_query(
    search,
    status,
    date,
    db,
    cho_phep_pid_nguon,
    *,
    ma_benh_nhan=None,
    patient_directory_id=None,
    statuses=None,
    exam_status=None,
    exam_statuses=None,
    report_status=None,
    nguoi_dung_hien_tai=None,
):
    query = (
        db.query(StudyModel)
        .outerjoin(PatientModel)
        .outerjoin(
            PatientDirectoryModel,
            StudyModel.patient_directory_id == PatientDirectoryModel.id,
        )
    )
    query = _apply_clinical_case_scope(query, nguoi_dung_hien_tai)
    if status and status.upper() != "ALL":
        column = StudyModel.exam_status if status in tuple(ExamStatus) else StudyModel.report_status
        query = query.filter(column == status)
    if statuses:
        query = query.filter(StudyModel.status.in_([value.upper() for value in statuses]))
    if exam_status and exam_status != "ALL":
        query = query.filter(StudyModel.exam_status == exam_status)
    if exam_statuses:
        query = query.filter(StudyModel.exam_status.in_(exam_statuses))
    if report_status:
        query = query.filter(StudyModel.report_status == report_status)
    if ma_benh_nhan is not None:
        query = query.filter(PatientModel.anonymized_pid == ma_benh_nhan)
    if patient_directory_id is not None:
        query = query.filter(
            StudyModel.patient_directory_id == patient_directory_id,
            PatientDirectoryModel.facility_id == StudyModel.facility_id,
        )
    if date:
        query = query.filter(StudyModel.study_date.startswith(date))
    if search:
        search_value = search.strip()
        if search_value:
            search_fmt = f"%{search_value}%"
            search_conditions = [
                PatientDirectoryModel.display_name.ilike(search_fmt),
                StudyModel.visit_no.ilike(search_fmt),
                StudyModel.clinical_indication.ilike(search_fmt),
            ]
            if cho_phep_pid_nguon:
                search_conditions.append(PatientModel.anonymized_pid.ilike(search_fmt))
            if cho_phep_pid_nguon and len(search_value) <= 64 and nguoi_dung_hien_tai is not None:
                danh_sach_ma_co_so = [require_clinical_facility_scope(nguoi_dung_hien_tai)]
                legacy_digest = ma_bam_ma_benh_nhan(search_value)
                search_conditions.extend(
                    and_(
                        PatientModel.facility_id == facility_id,
                        or_(
                            PatientModel.source_pid_hmac == ma_bam_ma_benh_nhan(search_value, ma_co_so=facility_id),
                            PatientModel.legacy_source_pid_hmac == legacy_digest,
                        ),
                    )
                    for facility_id in danh_sach_ma_co_so
                )
            query = query.filter(or_(*search_conditions))
    return query


def _apply_clinical_case_scope(query, nguoi_dung_hien_tai):
    from fastapi.params import Depends

    if nguoi_dung_hien_tai is None or isinstance(nguoi_dung_hien_tai, Depends):
        return query.filter(StudyModel.id.is_(None))

    return scope_clinical_cases(query, nguoi_dung_hien_tai)


def _truy_van_danh_sach_ca_benh(
    search,
    status,
    date,
    limit,
    offset,
    db,
    cho_phep_pid_nguon,
    *,
    sort="priority",
    direction="desc",
    include_total=False,
    ma_benh_nhan=None,
    patient_directory_id=None,
    statuses=None,
    exam_status=None,
    exam_statuses=None,
    report_status=None,
    nguoi_dung_hien_tai=None,
):
    """
    List all cases with search and filtering for Dashboard & History.
    """
    filtered_query = _filtered_cases_query(
        search,
        status,
        date,
        db,
        cho_phep_pid_nguon,
        ma_benh_nhan=ma_benh_nhan,
        patient_directory_id=patient_directory_id,
        statuses=statuses,
        exam_status=exam_status,
        exam_statuses=exam_statuses,
        report_status=report_status,
        nguoi_dung_hien_tai=nguoi_dung_hien_tai,
    )
    total = filtered_query.order_by(None).count() if include_total else None
    # Match intake: the patient directory's selected doctor takes precedence.
    responsible_doctor_id = StudyModel.assignee_id
    query = (
        filtered_query.outerjoin(
            UserModel,
            and_(UserModel.id == responsible_doctor_id, UserModel.facility_id == StudyModel.facility_id),
        )
        .add_columns(UserModel.full_name)
        .options(
            joinedload(StudyModel.patient),
            joinedload(StudyModel.directory_patient),
            selectinload(StudyModel.images).selectinload(ImageModel.predictions),
            selectinload(StudyModel.images).selectinload(ImageModel.reviews),
        )
    )
    status_order = case(
        (StudyModel.exam_status == ExamStatus.IN_PROGRESS, 0),
        (StudyModel.exam_status == ExamStatus.WAITING, 1),
        else_=2,
    )
    sort_columns = {
        "visit_no": StudyModel.visit_no,
        "status": status_order,
        "study_date": StudyModel.study_date,
        "created_at": StudyModel.created_at,
    }
    order = asc if direction == "asc" else desc
    updated = func.coalesce(StudyModel.visit_updated_at, StudyModel.created_at)
    if sort == "priority":
        assigned = case((StudyModel.assignee_id == getattr(nguoi_dung_hien_tai, "id", None), 0), else_=1)
        query = query.order_by(assigned, status_order, updated.desc(), StudyModel.id.desc())
    else:
        query = query.order_by(order(sort_columns[sort]), updated.desc(), order(StudyModel.id))
    if offset:
        query = query.offset(offset)
    query = query.limit(limit)

    studies = query.all()

    cases_list = []
    for s, assigned_physician_name in studies:
        first_img = s.images[0] if s.images else None
        last_review = first_img.reviews[-1] if (first_img and first_img.reviews) else None
        pred = first_img.predictions[-1] if (first_img and first_img.predictions) else None
        verified_review_source = _nguon_hieu_chuan_ban_xem_xet_da_xac_minh(last_review) if last_review else None
        danh_sach_phep_do_du_doan = pred.measurements if pred and isinstance(pred.measurements, dict) else {}
        hieu_chuan_anh = lay_hieu_chuan_anh(first_img) if first_img and pred and not last_review else None
        verified_prediction = prediction_measurements_match_calibration(
            danh_sach_phep_do_du_doan,
            hieu_chuan_anh,
            pred.provenance_json if pred else None,
        )
        worklist_diameter_mm = None
        if last_review and verified_review_source and _finite_physical_value(last_review.max_diameter_mm):
            worklist_diameter_mm = last_review.max_diameter_mm
        elif (
            not last_review
            and verified_prediction
            and _finite_physical_value(danh_sach_phep_do_du_doan.get("max_diameter_mm"))
        ):
            worklist_diameter_mm = danh_sach_phep_do_du_doan["max_diameter_mm"]

        cases_list.append(
            {
                "id": s.id,
                "study_id": s.id,
                "visit_no": s.visit_no,
                "patient_id": ma_hien_thi_benh_nhan(s.patient, ma_co_so=s.facility_id),
                "patient_linked": bool(s.patient_id or s.patient_directory_id),
                "patient_directory_id": s.patient_directory_id,
                "patient_name": s.directory_patient.display_name if s.directory_patient else None,
                "assigned_physician_name": assigned_physician_name,
                "patient_age": s.patient_age or (s.patient.age_bucket if s.patient else None),
                "study_date": s.study_date,
                "status": s.status,
                "exam_status": s.exam_status,
                "report_status": s.report_status,
                "assignee_id": s.assignee_id,
                "review_revision": s.review_revision,
                "ovary_side": s.ovary_side,
                "contralateral_status": s.contralateral_status,
                "images": [
                    {
                        "id": img.id,
                        "filename": img.filename,
                        "laterality": getattr(img, "laterality", None),
                    }
                    for img in s.images
                ],
                "image_id": first_img.id if first_img else None,
                "image_filename": first_img.filename if first_img else None,
                "lesion_type": last_review.lesion_type
                if last_review
                else (
                    (
                        pred.measurements.get("lesions", [{}])[0].get("lesion_type", "Chưa phân tích")
                        if (
                            pred.measurements.get("lesions")
                            and len(pred.measurements.get("lesions")) > 0
                            and isinstance(pred.measurements.get("lesions")[0], dict)
                        )
                        else "Chưa phân tích"
                    )
                    if (pred and isinstance(pred.measurements, dict))
                    else "Chưa phân tích"
                ),
                "max_diameter_mm": worklist_diameter_mm,
                "doctor_action": last_review.doctor_action if last_review else None,
                "created_at": s.created_at.strftime("%d/%m/%Y %H:%M"),
            }
        )

    return {"items": cases_list, "total": total} if include_total else cases_list


@router.post("/api/workspace/cases/search", response_model=WorkspaceCaseSearchResponse)
def search_workspace_cases(
    request: CaseSearchRequest,
    current_user: UserModel = Depends(require_case_reader),
    db: Session = Depends(lay_db),
):
    """Return a bounded, sortable clinical worklist page and its filtered total."""
    return _truy_van_danh_sach_ca_benh(
        request.search,
        request.status,
        request.date,
        request.limit,
        request.offset,
        db,
        cho_phep_pid_nguon=True,
        ma_benh_nhan=request.patient_id,
        patient_directory_id=request.patient_directory_id,
        statuses=request.statuses,
        exam_status=request.exam_status,
        exam_statuses=request.exam_statuses,
        report_status=request.report_status,
        sort=request.sort,
        direction=request.direction,
        include_total=True,
        nguoi_dung_hien_tai=current_user,
    )


@router.get("/api/workspace/dashboard/summary")
def get_workspace_dashboard_summary(
    date: Annotated[str, Query(max_length=10, pattern=r"^\d{4}-\d{2}-\d{2}$")],
    queue: Literal["doctor"] = "doctor",
    current_user: UserModel = Depends(require_case_reader),
    db: Session = Depends(lay_db),
):
    """Return the doctor dashboard counters and five queue rows."""
    doctor_queue_statuses = (ExamStatus.WAITING, ExamStatus.IN_PROGRESS)

    def count_statuses(statuses):
        query = db.query(StudyModel).filter(StudyModel.exam_status.in_(statuses))
        return _apply_clinical_case_scope(query, current_user).count()

    # Study timestamps are stored as either YYYY-MM-DD or YYYY-MM-DD HH:MM.
    today_q = _apply_clinical_case_scope(
        db.query(StudyModel).filter(StudyModel.study_date.startswith(date)),
        current_user,
    )

    rows = _truy_van_danh_sach_ca_benh(
        None,
        None,
        None,
        5,
        0,
        db,
        cho_phep_pid_nguon=False,
        exam_statuses=doctor_queue_statuses,
        nguoi_dung_hien_tai=current_user,
    )
    return {
        "counts": {
            "today": today_q.count(),
            "pending": count_statuses(doctor_queue_statuses),
            "waiting": count_statuses((ExamStatus.WAITING,)),
            "in_progress": count_statuses((ExamStatus.IN_PROGRESS,)),
            "completed": count_statuses((ExamStatus.COMPLETED,)),
        },
        "items": rows,
    }


@router.get("/api/workspace/cases", response_model=list[CaseItem])
def get_workspace_cases(
    search: str | None = None,
    status: ExamStatus | LegacyCaseStatus | None = None,
    exam_status: ExamStatus | Literal["ALL"] | None = None,
    date: str | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
    current_user: UserModel = Depends(require_clinical),
    db: Session = Depends(lay_db),
):
    """Alias for /api/cases used by workstation case manager."""
    return list_cases(
        search=search,
        status=status,
        exam_status=exam_status,
        date=date,
        limit=limit,
        offset=offset,
        current_user=current_user,
        db=db,
    )


def _format_doctor_title_and_name(doctor: UserModel | None) -> tuple[str | None, str | None]:
    if not doctor:
        return None, None
    full_name = (doctor.full_name or doctor.username or "").strip()
    if not full_name:
        return None, None
    raw_title = (doctor.title or "").strip()

    academic_prefixes = (
        "bs",
        "bs.",
        "bscki",
        "bscki.",
        "bsckii",
        "bsckii.",
        "ths",
        "ths.",
        "ths.bs",
        "ths.bs.",
        "ts",
        "ts.",
        "ts.bs",
        "ts.bs.",
        "pgs",
        "pgs.",
        "pgs.ts",
        "pgs.ts.",
        "pgs.ts.bs",
        "pgs.ts.bs.",
        "gs",
        "gs.",
        "gs.ts",
        "gs.ts.",
        "gs.ts.bs",
        "gs.ts.bs.",
    )
    name_lower = full_name.lower()
    has_title_prefix = any(name_lower.startswith(p + " ") or name_lower.startswith(p + ".") for p in academic_prefixes)
    if not has_title_prefix and (name_lower.startswith("bác sĩ ") or name_lower.startswith("bác sĩ.")):
        has_title_prefix = True

    if not has_title_prefix:
        title_clean = raw_title.lower().rstrip(". ")
        if title_clean and title_clean in academic_prefixes:
            display_name = f"{raw_title} {full_name}"
        else:
            display_name = f"BS. {full_name}"
    else:
        display_name = full_name

    title_clean_check = raw_title.lower().rstrip(". ")
    doc_title = (
        raw_title
        if raw_title and title_clean_check not in academic_prefixes
        else "Bác sĩ chuyên khoa Chẩn đoán hình ảnh"
    )
    return display_name, doc_title


_CASE_TIMELINE_ACTIONS = (
    "VISIT_CREATED",
    "VISIT_PATIENT_LINKED",
    "CASE_REASSIGNED",
    "INTAKE_SIDES_UPDATED",
    "CLINICAL_CASE_SIGNOFF",
    "CASE_LOCKED",
    "EXAM_STARTED",
    "EXAM_COMPLETED",
    "EXAM_REOPENED",
)


def _case_history(
    db: Session, study: StudyModel, batches: list[ReviewBatchModel]
) -> tuple[list[CaseTimelineEntry], list[CaseReviewVersion]]:
    def audit_time(timestamp: datetime) -> datetime:
        return timestamp.astimezone(UTC) if timestamp.tzinfo else timestamp.replace(tzinfo=UTC)

    logs = (
        db.query(AuditLogModel)
        .filter(
            AuditLogModel.entity_name == "study",
            AuditLogModel.entity_id == study.id,
            AuditLogModel.action_type.in_(_CASE_TIMELINE_ACTIONS),
            AuditLogModel.timestamp.is_not(None),
        )
        .order_by(AuditLogModel.timestamp, AuditLogModel.id)
        .all()
    )
    timeline = []
    if study.created_at and not any(log.action_type == "VISIT_CREATED" for log in logs):
        # Direct and legacy intake rows may only retain the persisted creation time.
        timeline.append(CaseTimelineEntry(action="CASE_CREATED", at=audit_time(study.created_at)))
    for log in logs:
        action = log.action_type
        if action == "CLINICAL_CASE_SIGNOFF" and isinstance(log.details, dict):
            status = log.details.get("status")
            if status in ("SIGNED_PRELIM", "APPROVED"):
                action = status
        reason = log.details.get("reason") if action == "EXAM_REOPENED" and isinstance(log.details, dict) else None
        timeline.append(
            CaseTimelineEntry(action=action, actor=log.actor_id, at=audit_time(log.timestamp), reason=reason)
        )

    versions = []
    for batch in batches:
        if not batch.created_at:
            continue
        at = audit_time(batch.created_at)
        timeline.append(CaseTimelineEntry(action="REVIEW_SAVED", actor=batch.actor_id, at=at))
        data = batch.response_json if isinstance(batch.response_json, dict) else {}
        revision = data.get("review_revision")
        reviews = data.get("reviews")
        if type(revision) is int and revision >= 0 and isinstance(reviews, list):
            image_ids = {
                item["image_id"] for item in reviews if isinstance(item, dict) and isinstance(item.get("image_id"), str)
            }
            versions.append(CaseReviewVersion(version=revision, at=at, image_count=len(image_ids)))

    timeline.sort(key=lambda item: item.at)
    return timeline, versions


@router.get("/api/cases/{study_id}", response_model=_CaseDetailWithImageLifecycle)
def get_case_detail(
    study_id: str,
    current_user: UserModel = Depends(require_case_reader),
    db: Session = Depends(lay_db),
):
    """
    Retrieve full case details for viewing/reopening.
    """
    study = (
        db.query(StudyModel)
        .filter(
            or_(
                StudyModel.id == study_id,
                StudyModel.visit_no == study_id,
            )
        )
        .first()
    )
    if not study:
        raise HTTPException(status_code=404, detail="Không tìm thấy thông tin ca khám.")

    yeu_cau_truy_cap_doc_ca_benh(db, current_user, study)

    co_so = db.get(FacilityModel, study.facility_id) if study.facility_id else None
    facility_config = co_so.config if co_so and isinstance(co_so.config, dict) else {}
    admin_settings = facility_config.get("admin_settings")
    admin_settings = admin_settings if isinstance(admin_settings, dict) else {}
    configured_report_header = admin_settings.get("report_header")
    report_header = (
        configured_report_header.strip()
        if isinstance(configured_report_header, str) and configured_report_header.strip()
        else co_so.name
        if co_so
        else None
    )

    directory = facility_config.get("directory")
    directory = directory if isinstance(directory, dict) else {}
    facility_address = directory.get("address")
    if not facility_address and co_so:
        for item in THU_MUC_CO_SO_VINMEC:
            if item.get("facility_code") == co_so.facility_code or item.get("id") == co_so.id:
                facility_address = item.get("address")
                break
    if not facility_address:
        facility_address = "Số 458 Minh Khai, Phường Vĩnh Tuy, Quận Hai Bà Trưng, Hà Nội."

    record_clinical_access(
        db,
        current_user,
        loai_hanh_dong="CLINICAL_CASE_READ",
        ten_thuc_the="study",
        ma_thuc_the=study.id,
    )

    batches = (
        db.query(ReviewBatchModel)
        .filter(ReviewBatchModel.study_id == study.id)
        .order_by(ReviewBatchModel.created_at.desc(), ReviewBatchModel.id.desc())
        .all()
    )
    latest_batch = batches[0] if batches else None
    timeline, versions = _case_history(db, study, batches)
    batch_review_ids = set()
    if latest_batch and isinstance(latest_batch.response_json, dict):
        batch_review_ids = {
            item["review_id"]
            for item in latest_batch.response_json.get("reviews", [])
            if isinstance(item, dict) and "review_id" in item
        }

    images_data = []
    for img in study.images:
        hieu_chuan_anh = lay_hieu_chuan_anh(img)
        last_r = None
        if batch_review_ids and img.reviews:
            last_r = next((review for review in img.reviews if review.id in batch_review_ids), None)
        if not last_r and img.reviews:
            last_r = max(img.reviews, key=lambda review: (review.created_at, review.id))
        pred_data = None
        if img.predictions:
            last_p = next(
                (prediction for prediction in img.predictions if last_r and prediction.id == last_r.prediction_id), None
            )
            last_p = last_p or max(img.predictions, key=lambda prediction: (prediction.created_at, prediction.id))
            danh_sach_phep_do_du_doan = last_p.measurements if isinstance(last_p.measurements, dict) else {}
            prov = (
                last_p.provenance_json
                if getattr(last_p, "provenance_json", None) is not None
                else {"model_version": last_p.model_version, "checkpoint_sha256": None, "status": "UNKNOWN"}
            )
            prediction_measurements_trusted = prediction_measurements_match_calibration(
                danh_sach_phep_do_du_doan, hieu_chuan_anh, prov
            )
            safe_prediction_measurements = (
                danh_sach_phep_do_du_doan
                if prediction_measurements_trusted
                else _strip_unverified_physical_measurements(danh_sach_phep_do_du_doan)
            )
            safe_prediction_provenance = (
                prov if prediction_measurements_trusted else _strip_unverified_physical_measurements(prov)
            )
            pred_data = {
                "prediction_id": last_p.id,
                "confidence_score": last_p.confidence_score,
                "inference_time_ms": last_p.inference_time_ms,
                "iqa_score": last_p.iqa_score,
                "measurements": safe_prediction_measurements,
                "rle_mask": last_p.raw_mask_rle,
                "provenance": safe_prediction_provenance,
                "model_version": last_p.model_version,
                "ai_diagnosis": withhold_normal_ovary_suggestion(
                    (last_p.response_extras_json or {}).get("ai_diagnosis")
                ),
                "uncertainty_map_base64": (
                    "data:image/png;base64," + base64.b64encode(last_p.uncertainty_map_png).decode("ascii")
                    if last_p.uncertainty_map_png
                    else None
                ),
            }

        review_data = None
        if last_r:
            verified_source = _nguon_hieu_chuan_ban_xem_xet_da_xac_minh(last_r)
            fb = _phan_hoi_nguoi_dung_ban_xem_xet_an_toan(last_r, verified_source)
            rev_doc = None
            if last_r.doctor_id and last_r.doctor_id != "UNVERIFIED_REVIEWER":
                rev_doc = (
                    db.query(UserModel)
                    .filter(or_(UserModel.id == last_r.doctor_id, UserModel.username == last_r.doctor_id))
                    .first()
                )
            rev_doc_name = (rev_doc.full_name or rev_doc.username) if rev_doc else None
            review_data = {
                "review_id": last_r.id,
                "prediction_id": last_r.prediction_id,
                "result_source": fb.get("result_source", "AI_ASSISTED" if last_r.prediction_id else "MANUAL"),
                "review_status": fb.get("review_status", "COMPLETED"),
                "disposition": fb.get("disposition", "INCLUDED"),
                "exclusion_reason": fb.get("exclusion_reason"),
                "review_revision": fb.get("review_revision"),
                "doctor_id": last_r.doctor_id,
                "doctor_name": rev_doc_name,
                "reviewer_name": rev_doc_name,
                "doctor_action": last_r.doctor_action,
                "time_spent_seconds": last_r.time_spent_seconds,
                "lesion_type": last_r.lesion_type,
                "orads": fb.get("orads"),
                "orads_score": fb.get("orads_score") or fb.get("orads"),
                "morphology_description": fb.get("morphologyDesc") or fb.get("morphology_description"),
                "clinical_notes": last_r.clinical_notes,
                "hitl_feedback": fb,
                "reviewed_at": last_r.created_at.replace(tzinfo=UTC).isoformat(),
                "reviewer_id": last_r.doctor_id,
                "max_diameter_mm": (
                    last_r.max_diameter_mm
                    if verified_source and _finite_physical_value(last_r.max_diameter_mm)
                    else None
                ),
                "ortho_diameter_mm": (
                    last_r.ortho_diameter_mm
                    if verified_source and _finite_physical_value(last_r.ortho_diameter_mm)
                    else None
                ),
                "total_area_cm2": (
                    last_r.total_area_cm2 if verified_source and _finite_physical_value(last_r.total_area_cm2) else None
                ),
                "verified_mask_rle": last_r.verified_mask_rle,
                "created_at": last_r.created_at.strftime("%d/%m/%Y %H:%M"),
                "ground_truth": {
                    # Seeded True flags without a recorded confirmer are not official.
                    "confirmed": bool(last_r.is_official_ground_truth and last_r.ground_truth_confirmed_by),
                    "confirmed_by": last_r.ground_truth_confirmed_by,
                    "confirmed_at": last_r.ground_truth_confirmed_at.replace(tzinfo=UTC).isoformat()
                    if last_r.ground_truth_confirmed_at
                    else None,
                },
            }

        images_data.append(
            {
                "image_id": img.id,
                "laterality": img.laterality,
                "filename": img.filename,
                "width": img.width,
                "height": img.height,
                "quality_status": getattr(img, "quality_status", None) or "PENDING_REVIEW",
                "quality_reason": getattr(img, "quality_reason", None),
                "replaces_image_id": getattr(img, "replaces_image_id", None),
                **hieu_chuan_anh,
                "prediction": pred_data,
                "review": review_data,
            }
        )

    doctor_user: UserModel | None = None
    if latest_batch and getattr(latest_batch, "doctor_id", None):
        doctor_user = db.get(UserModel, latest_batch.doctor_id)
    if not doctor_user:
        for img in study.images:
            if img.reviews:
                for rev in img.reviews:
                    if rev.doctor_id and rev.doctor_id not in ("UNVERIFIED_REVIEWER", ""):
                        doctor_user = db.get(UserModel, rev.doctor_id)
                        if doctor_user:
                            break
            if doctor_user:
                break
    if not doctor_user and study.assignee_id:
        doctor_user = db.get(UserModel, study.assignee_id)
    if not doctor_user and current_user and getattr(current_user, "role", None) == "DOCTOR":
        doctor_user = current_user

    resolved_doc_name, resolved_doc_title = _format_doctor_title_and_name(doctor_user)

    return {
        "study_id": study.id,
        "visit_no": study.visit_no,
        "patient_id": ma_hien_thi_benh_nhan(study.patient, ma_co_so=study.facility_id),
        "patient_linked": bool(study.patient_id or study.patient_directory_id),
        "patient_directory_id": study.patient_directory_id,
        "patient_name": study.directory_patient.display_name if study.directory_patient else None,
        # Report header fields come from the persisted directory record, never the browser form.
        "patient_birth_date": (
            study.directory_patient.birth_date
            or (str(study.directory_patient.birth_year) if study.directory_patient.birth_year else None)
        )
        if study.directory_patient
        else None,
        "patient_gender": study.directory_patient.gender if study.directory_patient else None,
        "report_header": report_header,
        "facility_name": co_so.name if co_so else None,
        "facility_address": facility_address,
        "hospital_address": facility_address,
        "department_name": facility_address,
        "patient_age": study.patient_age or (study.patient.age_bucket if study.patient else None),
        "menopausal_status": study.menopausal_status,
        "study_date": study.study_date,
        "status": study.status,
        "exam_status": study.exam_status,
        "report_status": study.report_status,
        "review_revision": getattr(study, "review_revision", 0),
        "assignee_id": study.assignee_id,
        "assignee_name": resolved_doc_name,
        "doctor_name": resolved_doc_name,
        "doctor_title": resolved_doc_title,
        "reviewer_name": resolved_doc_name,
        "reviewer_title": resolved_doc_title,
        "latest_review_request_id": latest_batch.request_id if latest_batch else None,
        "ovary_side": study.ovary_side,
        "contralateral_status": study.contralateral_status,
        "probe_type": study.probe_type,
        "clinical_indication": study.clinical_indication,
        "images": images_data,
        "timeline": timeline,
        "versions": versions,
        "created_at": study.created_at.strftime("%d/%m/%Y %H:%M"),
    }


@router.get("/api/samples")
def get_sample_cases(db: Session = Depends(lay_db)):
    """Retained compatibility endpoint; clinical images must be uploaded."""
    return []


@router.get("/api/samples/{sample_id}/image")
def get_sample_image(sample_id: str):
    raise HTTPException(status_code=404, detail="Image unavailable.")


@router.delete("/api/cases/{study_id}")
def delete_case(
    study_id: str,
    current_user: UserModel = Depends(require_admin),
    db: Session = Depends(lay_db),
):
    """
    Delete a case record and clean up associated image files.
    """
    study = (
        db.query(StudyModel)
        .filter(
            or_(
                StudyModel.id == study_id,
                StudyModel.visit_no == study_id,
            )
        )
        .first()
    )
    if not study:
        raise HTTPException(status_code=404, detail="Không tìm thấy ca khám để xóa.")

    kiem_tra_truy_cap_co_so(current_user, study.facility_id)

    try:
        khoa_ca_benh_de_ghi(db, study.id)
        db.refresh(study)
        kiem_tra_truy_cap_co_so(current_user, study.facility_id)
        if (
            study.exam_status != ExamStatus.WAITING
            or study.report_status != "PENDING"
            or db.query(ManualMaskDraftModel.id).filter_by(study_id=study.id).first()
            or db.query(ReviewBatchModel.id).filter_by(study_id=study.id).first()
            or db.query(ReviewModel.id).join(ImageModel).filter(ImageModel.study_id == study.id).first()
            or db.query(CaseLeaseModel.study_id)
            .filter(CaseLeaseModel.study_id == study.id, CaseLeaseModel.expires_at > datetime.now(UTC))
            .first()
        ):
            raise HTTPException(status_code=409, detail="Ca khám đang được chỉnh sửa hoặc đã có dữ liệu rà soát.")
    except OperationalError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Ca khám đang được cập nhật. Vui lòng thử lại.") from exc
    except HTTPException:
        db.rollback()
        raise

    study_id = study.id
    upload_root = Path(UPLOAD_DIR).resolve()
    actor_username = current_user.username
    danh_sach_anh_ca_benh = list(study.images)
    danh_sach_ma_anh = [img.id for img in danh_sach_anh_ca_benh]
    uploaded_paths = [img.raw_path for img in danh_sach_anh_ca_benh if img.raw_path]
    pending_deletion_ids = []
    active_learning_transaction = None
    active_learning_cleanup_pending = False
    try:
        pending_deletion_ids = enqueue_upload_deletions(db, uploaded_paths, upload_root)

        # Clean up draft HITL sessions and events before deleting the case.
        session_query = db.query(HITLSessionModel).filter(HITLSessionModel.study_id == study_id)
        for session in session_query.all():
            event_query = db.query(HITLEventModel).filter(HITLEventModel.session_id == session.id)
            event_query.delete(synchronize_session=False)
            db.delete(session)
        db.flush()

        # UI telemetry is retained only while its case exists. Remove it before
        # deleting the study so buffered interaction events cannot block cleanup
        # or leave event payloads linked to a deleted clinical record.
        db.query(UIEventModel).filter(UIEventModel.case_id == study_id).delete(synchronize_session=False)
        db.query(NotificationModel).filter(NotificationModel.study_id == study_id).update(
            {NotificationModel.study_id: None}, synchronize_session=False
        )

        db.delete(study)
        db.add(
            AuditLogModel(
                entity_name="study",
                entity_id=study_id,
                action_type="CLINICAL_CASE_DELETE",
                actor_id=actor_username,
                details={"images_associated": len(uploaded_paths)},
                timestamp=datetime.now(UTC),
            )
        )
        active_learning_transaction = prepare_legacy_active_learning_cleanup(danh_sach_ma_anh)
        if not active_learning_transaction.complete:
            active_learning_transaction.rollback()
            active_learning_transaction = None
            raise HTTPException(
                status_code=503,
                detail=(
                    "Case deletion was not committed because linked review export cleanup "
                    "could not be confirmed. Retry after storage is available."
                ),
            )
        db.commit()
        active_learning_cleanup_pending = not active_learning_transaction.finalize()
        active_learning_transaction = None
    except Exception:
        rollback_error_type = None
        try:
            db.rollback()
        except Exception as rollback_error:
            rollback_error_type = type(rollback_error).__name__
            logger.critical(
                "Case-delete transaction rollback failed; reconciling durable state.",
                extra={
                    "case_delete_rollback_failure": True,
                    "rollback_error_type": rollback_error_type,
                },
            )
        try:
            bind = db.get_bind()
        except Exception:
            bind = None
        try:
            db.close()
        except Exception as close_error:
            logger.critical(
                "Case-delete session close failed during transaction reconciliation.",
                extra={
                    "case_delete_session_close_failure": True,
                    "close_error_type": type(close_error).__name__,
                },
            )

        delete_committed = _xac_minh_commit_xoa_ca_benh(bind, study_id, actor_username, pending_deletion_ids)
        if active_learning_transaction is not None:
            if delete_committed is True:
                active_learning_cleanup_pending = not active_learning_transaction.finalize()
            elif not active_learning_transaction.rollback():
                logger.critical(
                    "Could not restore active-learning exports after an uncommitted case deletion.",
                    extra={"legacy_queue_cleanup_rollback_failure": True},
                )
            active_learning_transaction = None
        if delete_committed is True:
            logger.critical(
                "Case-delete commit raised after deletion and audit were persisted; returning verified result.",
                extra={"case_delete_commit_error_after_persist": True},
            )
            active_learning_cleanup = remove_legacy_active_learning_samples(danh_sach_ma_anh)
            cleanup_pending = _retry_case_file_deletions(bind, upload_root, pending_deletion_ids)
            return {
                "status": "SUCCESS",
                "message": "Đã xóa ca khám thành công.",
                "file_cleanup": "PENDING" if cleanup_pending else "COMPLETE",
                "active_learning_cleanup": (
                    "PENDING" if active_learning_cleanup_pending or not active_learning_cleanup.complete else "COMPLETE"
                ),
            }
        if delete_committed is None:
            logger.critical(
                "Case-delete commit outcome is uncertain; staged export cleanup was rolled back where possible.",
                extra={
                    "case_delete_state_unknown": True,
                    "rollback_error_type": rollback_error_type,
                },
            )
        raise

    try:
        bind = db.get_bind()
    except Exception:
        bind = None
    cleanup_pending = _retry_case_file_deletions(bind, upload_root, pending_deletion_ids)
    return {
        "status": "SUCCESS",
        "message": "Đã xóa ca khám thành công.",
        "file_cleanup": "PENDING" if cleanup_pending else "COMPLETE",
        "active_learning_cleanup": "PENDING" if active_learning_cleanup_pending else "COMPLETE",
    }


@router.get("/api/cases/{study_id}/images/{image_id}")
def get_case_image(
    study_id: str,
    image_id: str,
    current_user: UserModel = Depends(require_case_reader),
    db: Session = Depends(lay_db),
):
    """Retrieve an image file belonging to a specific study case with facility check."""
    study = (
        db.query(StudyModel)
        .filter(
            or_(
                StudyModel.id == study_id,
                StudyModel.visit_no == study_id,
            )
        )
        .first()
    )
    if not study:
        raise HTTPException(status_code=404, detail="Không tìm thấy thông tin ca khám.")
    yeu_cau_truy_cap_doc_ca_benh(db, current_user, study)

    ban_ghi_anh = db.query(ImageModel).filter(ImageModel.id == image_id, ImageModel.study_id == study_id).first()
    if not ban_ghi_anh or not ban_ghi_anh.raw_path or not os.path.isfile(ban_ghi_anh.raw_path):
        raise HTTPException(status_code=404, detail="Không tìm thấy tệp ảnh.")
    record_clinical_access(
        db,
        current_user,
        loai_hanh_dong="CLINICAL_IMAGE_READ",
        ten_thuc_the="image",
        ma_thuc_the=ban_ghi_anh.id,
        ma_ca_chup=study.id,
    )
    return FileResponse(ban_ghi_anh.raw_path, media_type="image/png")


@router.get("/api/images/{image_id}/source.png")
def get_image_source_png(
    image_id: str,
    current_user: UserModel = Depends(require_case_reader),
    db: Session = Depends(lay_db),
):
    """Return decoded raw source image with facility tenant isolation."""
    ban_ghi_anh = db.query(ImageModel).filter(ImageModel.id == image_id).first()
    if not ban_ghi_anh:
        raise HTTPException(status_code=404, detail="Source image unavailable.")
    if ban_ghi_anh.study_id:
        study = db.query(StudyModel).filter(StudyModel.id == ban_ghi_anh.study_id).first()
        if not study:
            raise HTTPException(status_code=404, detail="Source image unavailable.")
        yeu_cau_truy_cap_doc_ca_benh(db, current_user, study)
    else:
        if not co_vai_tro(current_user, "DOCTOR"):
            raise HTTPException(status_code=403, detail="Ảnh chưa liên kết với ca không thể được rà soát.")
        require_clinical_facility_access(current_user, None)

    if not ban_ghi_anh.raw_path or not os.path.isfile(ban_ghi_anh.raw_path):
        raise HTTPException(status_code=404, detail="Source image unavailable.")

    decoded = decode_ultrasound_image(ban_ghi_anh.raw_path)
    if decoded is None:
        raise HTTPException(status_code=422, detail="Source image cannot be decoded.")
    encoded, buffer = cv2.imencode(".png", decoded)
    if not encoded:
        raise HTTPException(status_code=500, detail="Source export failed.")
    record_clinical_access(
        db,
        current_user,
        loai_hanh_dong="CLINICAL_IMAGE_READ",
        ten_thuc_the="image",
        ma_thuc_the=ban_ghi_anh.id,
        ma_ca_chup=ban_ghi_anh.study_id,
    )
    return Response(
        content=buffer.tobytes(),
        media_type="image/png",
        headers={
            "X-Image-Coordinate-Space": "decoded-source-image",
            "X-Source-Width": str(decoded.shape[1]),
            "X-Source-Height": str(decoded.shape[0]),
        },
    )


@router.post("/api/cases/{study_id}/images/{image_id}/calibrate")
def manual_calibrate_image(
    study_id: str,
    image_id: str,
    payload: ManualCalibrationRequest,
    db: Session = Depends(lay_db),
    current_user: UserModel = Depends(require_clinical),
):
    """
    Manually calibrate image pixel spacing (mm/px) using two caliper points and known distance.
    Restricted to DOCTORs with case edit access.
    """
    study = (
        db.query(StudyModel)
        .filter(
            or_(
                StudyModel.id == study_id,
                StudyModel.visit_no == study_id,
            )
        )
        .first()
    )
    if not study:
        raise HTTPException(status_code=404, detail="Case not found.")
    require_case_edit_access(db, current_user, study)
    khoa_ca_benh_de_ghi(db, study.id)
    db.refresh(study)
    require_case_edit_access(db, current_user, study)
    anh = db.query(ImageModel).filter(ImageModel.id == image_id, ImageModel.study_id == study.id).first()
    if not anh:
        raise HTTPException(status_code=404, detail="Image not found for this case.")

    res = calibrate_by_two_point_caliper(payload.point1, payload.point2, payload.known_distance_mm)
    if not res.get("calibrated") or res.get("pixel_spacing_mm") is None:
        raise HTTPException(status_code=422, detail="Tọa độ caliper hoặc khoảng cách không hợp lệ để hiệu chuẩn.")

    anh.pixel_spacing_mm = res["pixel_spacing_mm"]
    anh.calibration_source = "MANUAL_CALIPER"
    study.visit_updated_at = datetime.now(UTC)

    audit_log = AuditLogModel(
        entity_name="image",
        entity_id=image_id,
        action_type="IMAGE_CALIBRATE_MANUAL",
        actor_id=current_user.username,
        details={
            "study_id": study_id,
            "pixel_spacing_mm": res["pixel_spacing_mm"],
            "known_distance_mm": payload.known_distance_mm,
            "point1": payload.point1,
            "point2": payload.point2,
        },
    )
    db.add(audit_log)
    db.commit()

    return {
        "image_id": image_id,
        "study_id": study_id,
        "pixel_spacing_mm": res["pixel_spacing_mm"],
        "calibration_source": "MANUAL_CALIPER",
        "calibrated": True,
        "confidence": 1.0,
    }


@router.post("/api/cases/{study_id}/ovarian-volume")
def evaluate_ovarian_volume(
    study_id: str,
    payload: OvarianVolumeRequest,
    db: Session = Depends(lay_db),
    current_user: UserModel = Depends(require_case_reader),
):
    """
    Evaluates ovarian volume via prolate ellipsoid formula (pi/6 * D1 * D2 * D3)
    and evaluates PCOM criteria according to Rotterdam 2003 / Monash 2018-2023.
    """
    study = (
        db.query(StudyModel)
        .filter(
            or_(
                StudyModel.id == study_id,
                StudyModel.visit_no == study_id,
            )
        )
        .first()
    )
    if not study:
        raise HTTPException(status_code=404, detail="Case not found.")
    yeu_cau_truy_cap_doc_ca_benh(db, current_user, study)

    res = danh_gia_hinh_thai_buong_trung(
        laterality=payload.laterality,
        d1_mm=payload.d1_mm,
        d2_mm=payload.d2_mm,
        d3_mm=payload.d3_mm,
        so_luong_nang_noan_2_9mm=payload.so_luong_nang_noan_2_9mm,
        khoang_cach_diem_anh_mm=1.0 if (payload.d1_mm or payload.d2_mm or payload.d3_mm) else None,
        guideline=payload.guideline,
    )
    return {
        "study_id": study_id,
        **res,
    }


@router.get("/api/cases/{study_id}/assessment-suggestions")
def get_assessment_suggestions(
    study_id: str,
    image_id: str | None = Query(None),
    db: Session = Depends(lay_db),
    current_user: UserModel = Depends(require_case_reader),
):
    """
    Returns research-only IOTA and O-RADS auto-assessment suggestions
    derived from VINMEC image label, lesion measurements, and patient context (menopausal status).
    Requires DOCTOR role with study access.
    """
    study = (
        db.query(StudyModel)
        .filter(
            or_(
                StudyModel.id == study_id,
                StudyModel.visit_no == study_id,
            )
        )
        .first()
    )
    if not study:
        raise HTTPException(status_code=404, detail="Case not found.")
    yeu_cau_truy_cap_doc_ca_benh(db, current_user, study)

    if image_id:
        images = db.query(ImageModel).filter(ImageModel.id == image_id, ImageModel.study_id == study.id).all()
        if not images:
            raise HTTPException(status_code=404, detail="Image not found for this case.")
    else:
        images = db.query(ImageModel).filter(ImageModel.study_id == study.id).all()

    patient_context = {
        "menopausal_status": study.menopausal_status,
        "is_premenopausal": (
            True if study.menopausal_status == "PRE" else False if study.menopausal_status == "POST" else None
        ),
        "patient_age": study.patient_age,
        "study_id": study_id,
    }

    suggestions = []
    for img in images:
        pred = (
            db.query(PredictionModel)
            .filter(PredictionModel.image_id == img.id)
            .order_by(PredictionModel.created_at.desc())
            .first()
        )
        if not pred:
            continue

        ai_diag = (pred.response_extras_json or {}).get("ai_diagnosis")
        meas = pred.measurements if isinstance(pred.measurements, dict) else {}

        latest_review = (
            db.query(ReviewModel).filter(ReviewModel.image_id == img.id).order_by(ReviewModel.id.desc()).first()
        )
        if latest_review and latest_review.max_diameter_mm and latest_review.max_diameter_mm > 0:
            meas = {
                **meas,
                "max_diameter_mm": latest_review.max_diameter_mm,
                "ortho_diameter_mm": latest_review.ortho_diameter_mm,
                "calibrated": img.pixel_spacing_mm is not None and img.pixel_spacing_mm > 0,
            }

        sug = generate_auto_assessment(ai_diag, meas, patient_context)
        if sug:
            suggestions.append(
                {
                    "image_id": img.id,
                    "laterality": img.laterality,
                    **sug,
                }
            )

    return {
        "study_id": study_id,
        "patient_context": patient_context,
        "suggestions": suggestions,
        "count": len(suggestions),
    }


@router.post("/api/cases/{study_id}/assessment-suggestions")
def post_assessment_suggestion(
    study_id: str,
    payload: AssessmentSuggestionRequest,
    db: Session = Depends(lay_db),
    current_user: UserModel = Depends(require_case_reader),
):
    """
    Evaluates real-time IOTA and O-RADS suggestions from provided or stored findings
    combined with study patient context.
    """
    study = (
        db.query(StudyModel)
        .filter(
            or_(
                StudyModel.id == study_id,
                StudyModel.visit_no == study_id,
            )
        )
        .first()
    )
    if not study:
        raise HTTPException(status_code=404, detail="Case not found.")
    yeu_cau_truy_cap_doc_ca_benh(db, current_user, study)
    if payload.image_id and not db.query(ImageModel.id).filter_by(id=payload.image_id, study_id=study.id).first():
        raise HTTPException(status_code=404, detail="Image not found for this case.")

    patient_context = {
        "menopausal_status": study.menopausal_status,
        "is_premenopausal": (
            True if study.menopausal_status == "PRE" else False if study.menopausal_status == "POST" else None
        ),
        "patient_age": study.patient_age,
        "study_id": study_id,
        **(payload.patient_context or {}),
    }

    ai_diag = payload.ai_diagnosis
    meas = payload.measurements

    # Fallback to database prediction if not directly provided in payload
    if payload.image_id and (ai_diag is None or meas is None):
        pred = (
            db.query(PredictionModel)
            .filter(PredictionModel.image_id == payload.image_id)
            .order_by(PredictionModel.created_at.desc())
            .first()
        )
        if pred:
            if ai_diag is None:
                ai_diag = (pred.response_extras_json or {}).get("ai_diagnosis")
            if meas is None:
                meas = pred.measurements if isinstance(pred.measurements, dict) else {}

    sug = generate_auto_assessment(ai_diag, meas, patient_context)
    return {
        "study_id": study_id,
        "patient_context": patient_context,
        "suggestion": sug,
    }


def _extract_report_data_for_study(study: StudyModel, current_user: UserModel, db: Session) -> dict[str, Any]:
    co_so = db.get(FacilityModel, study.facility_id) if study.facility_id else None
    hosp_name = co_so.name if co_so else "Hệ thống Y tế Vinmec"

    facility_config = co_so.config if co_so and isinstance(co_so.config, dict) else {}
    directory = facility_config.get("directory")
    directory = directory if isinstance(directory, dict) else {}
    default_directory = next(
        (item for item in THU_MUC_CO_SO_VINMEC if co_so and item["facility_code"] == co_so.facility_code),
        {},
    )
    facility_address = directory.get("address") or default_directory.get("address")
    signing_location = directory.get("signing_location") or facility_address

    image_measurements = []
    for img in sorted(study.images, key=lambda image: (image.created_at, image.id)):
        meas_data: dict[str, Any] = {}
        last_r = max(img.reviews, key=lambda r: (r.created_at, r.id), default=None)
        if last_r:
            source = _nguon_hieu_chuan_ban_xem_xet_da_xac_minh(last_r)
            feedback = _phan_hoi_nguoi_dung_ban_xem_xet_an_toan(last_r, source)
            if feedback.get("disposition") == "EXCLUDED":
                continue
            meas_data = {
                "max_diameter_mm": last_r.max_diameter_mm,
                "ortho_diameter_mm": last_r.ortho_diameter_mm,
                "total_area_cm2": last_r.total_area_cm2,
                "calibrated": source is not None,
                "calibration_source": source,
                "pixel_spacing_mm": feedback["measurement_context"].get("pixel_spacing_mm") if source else None,
            }
        elif img.predictions:
            last_p = max(img.predictions, key=lambda p: (p.created_at, p.id))
            calibration = lay_hieu_chuan_anh(img)
            if prediction_measurements_match_calibration(last_p.measurements, calibration, last_p.provenance_json):
                meas_data = {
                    "max_diameter_mm": last_p.measurements.get("max_diameter_mm"),
                    "ortho_diameter_mm": last_p.measurements.get("ortho_diameter_mm"),
                    "total_area_cm2": last_p.measurements.get("total_area_cm2"),
                    **calibration,
                }
        for field in ("max_diameter_mm", "ortho_diameter_mm", "total_area_cm2", "pixel_spacing_mm"):
            if field in meas_data and (
                meas_data.get("calibrated") is not True or not _finite_physical_value(meas_data[field])
            ):
                meas_data[field] = None
        image_measurements.append({"laterality": img.laterality, "measurements": meas_data, "reviewed": bool(last_r)})

    doctor_name, doctor_title = _format_doctor_title_and_name(current_user)

    patient_name = (
        study.directory_patient.display_name
        if study.directory_patient
        else (study.patient.name if study.patient else "Chưa ghi nhận")
    )
    patient_gender = (
        study.directory_patient.gender
        if study.directory_patient
        else (study.patient.gender if study.patient else "Chưa ghi nhận")
    )
    patient_dob = (
        (
            study.directory_patient.birth_date
            or (str(study.directory_patient.birth_year) if study.directory_patient.birth_year else None)
        )
        if study.directory_patient
        else (study.patient.dob if study.patient else "Chưa ghi nhận")
    )

    return {
        "facilityKey": study.facility_id or "",
        "hospitalName": hosp_name,
        "departmentName": current_user.department or "Khoa Chẩn đoán Hình ảnh & Sản Phụ khoa",
        "hospitalAddress": facility_address,
        "hospitalContact": directory.get("hotline"),
        "patientId": ma_hien_thi_benh_nhan(study.patient, ma_co_so=study.facility_id),
        "patientName": patient_name,
        "patientGender": patient_gender or "Nữ",
        "patientDob": patient_dob or "Chưa ghi nhận",
        "orderDate": study.study_date or datetime.now(UTC).strftime("%Y-%m-%d"),
        "visitType": "Khám ngoại trú",
        "referringDoctor": doctor_name or "BS phụ trách",
        "serviceName": "Siêu âm phụ khoa / Phần phụ",
        "orderName": "Siêu âm buồng trứng qua ngả âm đạo",
        "completedDate": datetime.now(UTC).strftime("%Y-%m-%d"),
        "rpid": study.visit_no or study.id[:8],
        "clinicalDiagnosis": study.clinical_indication or "Siêu âm tầm soát phần phụ",
        "technique": "Siêu âm đầu dò âm đạo tần số cao 5-9 MHz",
        "imageMeasurements": image_measurements,
        "doctorTitle": doctor_title or "Bác sĩ",
        "doctorName": doctor_name or current_user.full_name or current_user.username,
        "signingLocation": signing_location,
    }


@router.get("/api/cases/{study_id}/report-preview")
def get_case_report_preview(
    study_id: str,
    current_user: UserModel = Depends(require_case_reader),
    db: Session = Depends(lay_db),
):
    """
    Generate an unverified A4 PDF report draft (preview) for clinical review before sign-off.
    """
    study = (
        db.query(StudyModel)
        .filter(
            or_(
                StudyModel.id == study_id,
                StudyModel.visit_no == study_id,
            )
        )
        .first()
    )
    if not study:
        raise HTTPException(status_code=404, detail="Không tìm thấy thông tin ca khám.")

    yeu_cau_truy_cap_doc_ca_benh(db, current_user, study)

    record_clinical_access(
        db,
        current_user,
        loai_hanh_dong="CLINICAL_REPORT_PREVIEW",
        ten_thuc_the="study",
        ma_thuc_the=study.id,
    )

    report_data = _extract_report_data_for_study(study, current_user, db)
    generator = MedicalReportGenerator()
    pdf_bytes = generator.sinh_bao_cao_pdf(report_data)

    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f"inline; filename=draft_report_{study.id}.pdf",
        },
    )


def _signoff_digest(study_id: str, timestamp: datetime, details: dict) -> str:
    # The audit ORM adds actor context at flush, after this digest is created.
    audit_context_fields = {"actor_role_grants", "actor_is_global_admin", "actor_facility_context"}
    signed_fields = {key: value for key, value in details.items() if key not in audit_context_fields}
    payload = json.dumps(
        [study_id, timestamp.isoformat(), signed_fields], sort_keys=True, ensure_ascii=False, separators=(",", ":")
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _verified_signoff(db: Session, study: StudyModel) -> tuple[VerifiedSignoffContext, list | None]:
    log = (
        db.query(AuditLogModel)
        .filter_by(entity_name="study", entity_id=study.id, action_type="CLINICAL_CASE_SIGNOFF")
        .order_by(AuditLogModel.timestamp.desc(), AuditLogModel.id.desc())
        .first()
    )
    invalid = HTTPException(
        status_code=409, detail="Không tìm thấy bản ghi ký duyệt hợp lệ cho trạng thái hiện tại của ca khám."
    )
    if not log or not isinstance(log.details, dict) or not log.timestamp:
        raise invalid
    details = dict(log.details)
    digest = details.pop("signoff_digest", None)
    timestamp = log.timestamp.replace(tzinfo=UTC) if log.timestamp.tzinfo is None else log.timestamp.astimezone(UTC)
    required = ("doctor_id", "doctor_name", "doctor_title", "signed_at", "conclusion")
    if (
        not isinstance(digest, str)
        or not all(isinstance(details.get(field), str) and details[field].strip() for field in required)
        or details.get("status") != study.report_status
        or details.get("doctor_username") != log.actor_id
        or details["signed_at"] != timestamp.strftime("%d/%m/%Y %H:%M")
    ):
        raise invalid
    for field in ("recommendations", "orads_category"):
        if details.get(field) is not None and not isinstance(details[field], str):
            raise invalid
    risk = details.get("iota_adnex_risk")
    if risk is not None and (not _finite_physical_value(risk) or not 0 <= risk <= 100):
        raise invalid
    image_measurements = None
    if details.get("digest_version") == 2:
        image_measurements = details.get("image_measurements")
        if not isinstance(image_measurements, list):
            raise invalid
        expected_digest = _signoff_digest(study.id, timestamp, details)
    elif "digest_version" not in details:
        # Existing persisted sign-offs used these exact fields and the UTC ISO timestamp.
        payload = (
            f"{study.id}|{details['doctor_id']}|{study.report_status}|{details['conclusion']}|"
            f"{details.get('recommendations') or ''}|{details.get('orads_category') or ''}|{timestamp.isoformat()}"
        )
        expected_digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    else:
        raise invalid
    if not digest.isascii() or not hmac.compare_digest(digest, expected_digest):
        raise invalid
    return VerifiedSignoffContext(
        **{field: details[field] for field in required},
        signoff_digest=digest,
        status=study.report_status,
        recommendations=details.get("recommendations"),
        orads_category=details.get("orads_category"),
        iota_adnex_risk=risk,
    ), image_measurements


@router.post("/api/cases/{study_id}/sign-off", response_model=ClinicalSignOffResponse)
def sign_off_case(
    study_id: str,
    payload: ClinicalSignOffRequest,
    current_user: UserModel = Depends(require_case_reader),
    db: Session = Depends(lay_db),
    lease_token: Annotated[str | None, Header(alias="X-Case-Lease-Token")] = None,
    page_instance_id: Annotated[str | None, Header(alias="X-Case-Page-Instance-Id")] = None,
):
    """
    Clinician sign-off gate for a study.
    Updates case status to SIGNED_PRELIM or APPROVED, records immutable WORM audit log.
    """
    study = (
        db.query(StudyModel)
        .filter(
            or_(
                StudyModel.id == study_id,
                StudyModel.visit_no == study_id,
            )
        )
        .first()
    )
    if not study:
        raise HTTPException(status_code=404, detail="Không tìm thấy thông tin ca khám.")

    require_case_edit_access(
        db,
        current_user,
        study,
        allow_finalized=study.report_status == "SIGNED_PRELIM" and payload.final_status == "APPROVED",
        allow_completed=True,
    )
    try:
        khoa_ca_benh_de_ghi(db, study.id)
        db.refresh(study)
    except OperationalError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Ca khám đang được cập nhật. Vui lòng tải lại.") from exc
    approving_preliminary = study.report_status == "SIGNED_PRELIM" and payload.final_status == "APPROVED"
    require_case_edit_access(db, current_user, study, allow_finalized=approving_preliminary, allow_completed=True)
    if payload.expected_revision is not None and study.review_revision != payload.expected_revision:
        raise HTTPException(status_code=409, detail="Phiên bản ca khám đã thay đổi. Vui lòng tải lại.")
    if payload.final_status == "SIGNED_PRELIM" and study.report_status != "REVIEWED":
        raise HTTPException(status_code=409, detail="Lưu rà soát đầy đủ trước khi ký sơ bộ.")
    image_measurements = None
    if approving_preliminary:
        _, image_measurements = _verified_signoff(db, study)
    elif study.exam_status != ExamStatus.COMPLETED and (
        lease_token is not None or page_instance_id is not None or co_quyen_giu_ca_benh_dang_hoat_dong(db, study.id)
    ):
        yeu_cau_quyen_giu_ca_benh_dang_hoat_dong(
            db,
            study.id,
            current_user,
            lease_token,
            page_instance_id,
            allow_reviewed=True,
            expected_revision=payload.expected_revision,
        )

    now_utc = datetime.now(UTC)
    now_formatted = now_utc.strftime("%d/%m/%Y %H:%M")
    doctor_name, doctor_title = _format_doctor_title_and_name(current_user)
    if image_measurements is None:
        image_measurements = _extract_report_data_for_study(study, current_user, db)["imageMeasurements"]
    details = {
        "doctor_id": current_user.id,
        "doctor_username": current_user.username,
        "doctor_name": doctor_name or current_user.full_name or current_user.username,
        "doctor_title": doctor_title or "Bác sĩ",
        "status": payload.final_status,
        "conclusion": payload.conclusion.strip(),
        "recommendations": payload.recommendations,
        "orads_category": payload.orads_category,
        "iota_adnex_risk": payload.iota_adnex_risk,
        "signed_at": now_formatted,
        "digest_version": 2,
        "image_measurements": image_measurements,
        "review_revision": (study.review_revision or 0) + 1,
    }
    if not details["conclusion"]:
        raise HTTPException(status_code=422, detail="Cần nhập kết luận chuyên môn trước khi ký.")
    signoff_digest = _signoff_digest(study.id, now_utc, details)

    audit_entry = AuditLogModel(
        entity_name="study",
        entity_id=study.id,
        action_type="CLINICAL_CASE_SIGNOFF",
        actor_id=current_user.username,
        details={**details, "signoff_digest": signoff_digest},
        timestamp=now_utc,
    )
    db.add(audit_entry)

    study.report_status = payload.final_status
    study.visit_updated_at = now_utc
    study.review_revision = details["review_revision"]
    thu_hoi_moi_quyen_giu_ca_benh(db, study.id)
    db.commit()
    db.refresh(study)

    return ClinicalSignOffResponse(
        success=True,
        study_id=study.id,
        status=study.report_status,
        signed_by=doctor_name or current_user.full_name or current_user.username,
        signed_by_id=current_user.id,
        signed_at=now_formatted,
        signoff_digest=signoff_digest,
        review_revision=study.review_revision,
    )


@router.get("/api/cases/{study_id}/report-pdf")
def get_case_signed_report_pdf(
    study_id: str,
    current_user: UserModel = Depends(require_case_reader),
    db: Session = Depends(lay_db),
):
    """
    Download verified RUO PDF report for a signed-off study.
    Requires a matching persisted sign-off for a signed or approved case.
    """
    study = (
        db.query(StudyModel)
        .filter(
            or_(
                StudyModel.id == study_id,
                StudyModel.visit_no == study_id,
            )
        )
        .first()
    )
    if not study:
        raise HTTPException(status_code=404, detail="Không tìm thấy thông tin ca khám.")

    yeu_cau_truy_cap_doc_ca_benh(db, current_user, study)

    if study.report_status not in {"SIGNED_PRELIM", "APPROVED"}:
        raise HTTPException(
            status_code=400,
            detail="Ca bệnh chưa hoàn tất rà soát hoặc ký duyệt chuyên môn. Vui lòng ký duyệt trước khi xuất báo cáo.",
        )

    verified_ctx, signed_measurements = _verified_signoff(db, study)
    report_data = _extract_report_data_for_study(study, current_user, db)
    if signed_measurements is not None:
        report_data["imageMeasurements"] = signed_measurements
    generator = MedicalReportGenerator()
    pdf_bytes = generator.sinh_bao_cao_pdf(report_data, verified_signoff=verified_ctx)

    record_clinical_access(
        db,
        current_user,
        loai_hanh_dong="CLINICAL_REPORT_EXPORT",
        ten_thuc_the="study",
        ma_thuc_the=study.id,
    )

    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f"inline; filename=report_{study.id}.pdf",
        },
    )


# Backward compatibility aliases
lay_ban_thao_mat_na_thu_cong = get_manual_mask_draft
luu_ban_thao_mat_na_thu_cong = save_manual_mask_draft
yeu_cau_quyen_giu_ca_benh = post_case_lease
xoa_quyen_giu_ca_benh = delete_case_lease
khoa_ca_benh = lock_case
phan_cong_ca_benh = assign_case
nhan_phu_trach_ca_benh = claim_case
hoan_tat_tiep_nhan_cac_ben = complete_intake_sides
tao_ca_benh_moi = create_new_case
danh_sach_ca_benh = list_cases
tim_kiem_ca_benh = search_cases
tim_kiem_ca_benh_khong_gian_lam_viec = search_workspace_cases
lay_tong_hop_bang_dieu_khien_lam_viec = get_workspace_dashboard_summary
lay_ca_benh_khong_gian_lam_viec = get_workspace_cases
lay_chi_tiet_ca_benh = get_case_detail
lay_ca_benh_mau = get_sample_cases
lay_anh_mau = get_sample_image
xoa_ca_benh = delete_case
lay_anh_ca_benh = get_case_image
lay_anh_nguon_png = get_image_source_png
xem_truoc_bao_cao_ca_benh = get_case_report_preview
ky_duyet_ca_benh = sign_off_case
tai_bao_cao_pdf_da_ky = get_case_signed_report_pdf
