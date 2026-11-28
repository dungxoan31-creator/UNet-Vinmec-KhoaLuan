"""
Clinical case and sample case endpoints.
"""

import hashlib
import hmac
import json
import os
import uuid
from datetime import UTC, date, datetime
from typing import Annotated, Any, Literal
from uuid import UUID
from zoneinfo import ZoneInfo

import cv2
from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from fastapi.responses import FileResponse
from sqlalchemy import and_, asc, case, desc, func, or_
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session, joinedload, selectinload

from backend.app.config import SYNTHETIC_DEMO_MODE
from backend.app.security import get_current_user, require_case_reader, require_clinical
from backend.core.case_idempotency import (
    case_create_idempotency_digest,
    case_create_payload_digest,
)
from backend.core.study_domains import (
    REPORT_FINAL_STATUSES,
    REPORT_REVIEWED_STATUSES,
    ExamStatus,
    LegacyCaseStatus,
)
from backend.db.database import (
    THU_MUC_CO_SO_VINMEC,
    AuditLogModel,
    CaseLeaseModel,
    FacilityModel,
    ImageModel,
    NotificationModel,
    PatientModel,
    PredictionModel,
    ReviewBatchModel,
    ReviewModel,
    StudyModel,
    UserModel,
    VisitNumberCapacityExceeded,
    lay_db,
    name_contains,
)
from backend.schemas.schemas import (
    AssessmentSuggestionRequest,
    AssessmentSuggestionV1Response,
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
    OvarianVolumeRequest,
    WorkspaceCaseSearchResponse,
)
from backend.services.assessment_suggestion_service import generate_assessment_suggestions_v1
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
    lock_patient_directory,
    require_case_edit_access,
    require_clinical_facility_access,
    require_clinical_facility_scope,
    scope_clinical_cases,
    unfinished_directory_case_confirmation,
    unfinished_exam_filter,
    yeu_cau_truy_cap_doc_ca_benh,
)
from backend.services.facility_service import kiem_tra_truy_cap_co_so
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
from backend.services.patient_identity import (
    BenhNhanChuaDangKy,
    dieu_kien_ma_nguon,
    ma_hien_thi_benh_nhan,
    tim_benh_nhan_theo_ma_nguon,
)
from backend.services.pcos_classifier import withhold_pcos_suggestion
from backend.services.report_generator import MedicalReportGenerator, SavedCaseReportData, VerifiedSignoffContext
from backend.services.review_validation import validate_exam_completion as _validate_exam_completion
from backend.services.user_roles import co_vai_tro

router = APIRouter(tags=["Clinical Cases"])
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
            locked_by=current_user.full_name or current_user.email or current_user.id,
            message="Ca khám đã ở trạng thái khóa hồ sơ lâm sàng.",
        )

    if not study.images:
        raise HTTPException(status_code=422, detail="Ca chụp chưa có hình ảnh, không thể khóa hồ sơ.")

    if study.report_status not in {"REVIEWED", "SIGNED_PRELIM", "APPROVED"}:
        raise HTTPException(status_code=422, detail="Ca chụp chưa hoàn tất rà soát đầy đủ, không thể khóa hồ sơ.")
    _validate_exam_completion(study, db)
    # /exam-status refuses every transition on a LOCKED case, so an open exam could never be completed.
    if study.exam_status != ExamStatus.COMPLETED:
        raise HTTPException(status_code=409, detail="Hoàn tất ca khám trước khi khóa hồ sơ.")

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
            "locked_by": current_user.id,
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
        locked_by=current_user.full_name or current_user.email or current_user.id,
        message="Ca khám đã được khóa hồ sơ lâm sàng thành công.",
    )


_EXAM_TRANSITIONS = {
    "start": (ExamStatus.WAITING, ExamStatus.IN_PROGRESS, "EXAM_WORKSPACE_OPENED", "Ca khám phải đang chờ khám."),
    "complete": (ExamStatus.IN_PROGRESS, ExamStatus.COMPLETED, "EXAM_COMPLETED", "Ca khám phải đang khám."),
    "reopen": (ExamStatus.COMPLETED, ExamStatus.IN_PROGRESS, "EXAM_REOPENED", "Ca khám phải đã khám."),
}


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
            _validate_exam_completion(study, db, require_notes=True)
        elif payload.action == "reopen":
            study.report_status = "PARTIALLY_REVIEWED"

        now = datetime.now(UTC)
        if payload.action == "start":
            target = source  # Opening a workspace cannot start an examination.
        elif payload.action == "reopen" and not study.images:
            target = ExamStatus.WAITING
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
        {"id": doctor.id, "full_name": doctor.full_name or doctor.email or doctor.id}
        for doctor in query.order_by(UserModel.full_name, UserModel.id).all()
        if co_vai_tro(doctor, "DOCTOR")
    ]
    assigned = db.get(UserModel, study.assignee_id) if study.assignee_id else None
    return {
        "study_id": study.id,
        "assignee_id": study.assignee_id,
        "assigned_physician_name": (assigned.full_name or assigned.email or assigned.id) if assigned else None,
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
    if study.report_status in REPORT_FINAL_STATUSES:
        raise HTTPException(status_code=409, detail="Ca đã ký hoặc khóa. Không thể thay đổi phân công.")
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
        holder_name = (holder.full_name or holder.email or holder.id) if holder else "khác"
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
        study_display_code = study.visit_no or "chưa cấp mã"
        db.add(
            NotificationModel(
                id=str(uuid.uuid4()),
                recipient_id=target_user.id,
                study_id=study.id,
                event_type="CASE_ASSIGNED",
                title=f"Phân công ca siêu âm: {study_display_code}",
                message=f"Bác sĩ được giao ca {study_display_code}.",
                created_at=now_utc,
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


def _patient_directory_id(study: StudyModel) -> str | None:
    if study.patient is None or not (study.patient.display_name or "").strip():
        return None
    return study.patient_id


def _phan_hoi_tao_ca_benh(study: StudyModel, *, replayed: bool = False) -> dict:
    return {
        "study_id": study.id,
        "visit_no": study.visit_no,
        "patient_id": ma_hien_thi_benh_nhan(study.patient, ma_co_so=study.facility_id),
        "patient_linked": bool(study.patient_id),
        "patient_directory_id": _patient_directory_id(study),
        "patient_name": study.patient.display_name if study.patient else None,
        "patient_age": study.patient_age,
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
                actor_id=current_user.id,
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
    confirm_unfinished: bool | None = Query(None),
    unfinished_confirmation: Annotated[str | None, Header(alias="X-Intake-Confirmation", max_length=64)] = None,
):
    return create_study(
        req, idempotency_key, current_user, db,
        confirm_unfinished=confirm_unfinished, unfinished_confirmation=unfinished_confirmation,
    )


@router.get("/api/cases/intake-recovery", response_model=CaseCreateResponse)
def recover_intake_case(
    idempotency_key: Annotated[UUID, Header(alias="Idempotency-Key")],
    current_user: UserModel = Depends(require_clinical),
    db: Session = Depends(lay_db),
):
    study = _ca_chup_idempotent(db, case_create_idempotency_digest(idempotency_key, current_user.id))
    if study is None:
        raise HTTPException(404, detail="Không tìm thấy ca tiếp nhận.")
    unavailable = {"code": "intake_unavailable", "message": "Bạn không thể mở ca khám đã lưu từ yêu cầu này."}
    try:
        yeu_cau_truy_cap_doc_ca_benh(db, current_user, study)
    except HTTPException as exc:
        if exc.status_code != 404:
            raise
        raise HTTPException(409, detail=unavailable) from exc
    if study.patient is None or not study.patient.is_active:
        raise HTTPException(409, detail=unavailable)
    return _phan_hoi_tao_ca_benh(study, replayed=True)


def create_study(
    req: CreateCaseRequest,
    idempotency_key: UUID,
    current_user: UserModel,
    db: Session,
    *,
    visit_api: bool = False,
    visit_source_pid: str | None = None,
    initial_intake: tuple[str, list[tuple[str, str, str]]] | None = None,
    start_with_images: bool = False,
    registration_payload: dict | None = None,
    confirm_unfinished: bool | None = None,
    unfinished_confirmation: str | None = None,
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
        if start_with_images:
            request_payload["start_with_images"] = True
    request_digest = case_create_payload_digest(request_payload, current_user.id)
    if req.patient_directory_id and registration_payload is None:
        lock_patient_directory(db, assigned_facility_id)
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
        patient = None
        if req.patient_directory_id:
            directory_record = (
                db.query(PatientModel, directory_exam_doctor())
                .filter(
                    PatientModel.id == req.patient_directory_id,
                    PatientModel.facility_id == assigned_facility_id,
                    PatientModel.is_active.is_(True),
                )
                .first()
            )
            if directory_record is None:
                raise HTTPException(status_code=404, detail="Không tìm thấy hồ sơ trong cơ sở hiện tại.")
            # Ownership belongs to the study, not the directory record: any clinical user in the facility may open a new study.
            patient = directory_record[0]
            if confirm_unfinished is not None:
                current_confirmation = unfinished_directory_case_confirmation(db, patient)
                if current_confirmation and (not confirm_unfinished or unfinished_confirmation != current_confirmation):
                    raise HTTPException(409, detail={
                        "code": "unfinished_exam",
                        "message": "Hồ sơ có ca khám chưa hoàn tất. Xác nhận nếu cần tạo thêm ca khám.",
                        "confirmation": current_confirmation,
                    })
        if clean_pid:
            # The directory is the only patient entity: a source ID must name a registered patient.
            try:
                patient = tim_benh_nhan_theo_ma_nguon(db, clean_pid, ma_co_so=assigned_facility_id)
            except BenhNhanChuaDangKy as exc:
                raise HTTPException(
                    status_code=422, detail="Bệnh nhân chưa có trong danh sách của cơ sở. Tiếp nhận hồ sơ trước."
                ) from exc

        study_id = initial_intake[0] if initial_intake is not None else str(uuid.uuid4())
        study = StudyModel(
            id=study_id,
            patient=patient,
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
            assignee_id=patient.received_by_id if registration_payload is not None else current_user.id,
        )
        db.add(study)
        if visit_api or initial_intake is not None or registration_payload is not None or patient is not None:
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
    patient_record_id=None,
    statuses=None,
    exam_status=None,
    exam_statuses=None,
    report_status=None,
    intake_unfinished=False,
    nguoi_dung_hien_tai=None,
):
    query = (
        db.query(StudyModel)
        .outerjoin(
            PatientModel,
            StudyModel.patient_id == PatientModel.id,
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
    if intake_unfinished:
        query = query.filter(unfinished_exam_filter())
    if ma_benh_nhan is not None:
        query = query.filter(func.upper(PatientModel.patient_code) == ma_benh_nhan.strip().upper())
    if patient_record_id is not None:
        query = query.filter(
            StudyModel.patient_id == patient_record_id,
            PatientModel.facility_id == StudyModel.facility_id,
        )
    if date:
        query = query.filter(StudyModel.study_date.startswith(date))
    if search:
        search_value = search.strip()
        if search_value:
            search_fmt = f"%{search_value}%"
            search_conditions = [
                name_contains(db, PatientModel.display_name, search_value),
                StudyModel.visit_no.ilike(search_fmt),
                StudyModel.clinical_indication.ilike(search_fmt),
            ]
            if cho_phep_pid_nguon:
                search_conditions.append(PatientModel.patient_code.ilike(search_fmt))
            if cho_phep_pid_nguon and len(search_value) <= 64 and nguoi_dung_hien_tai is not None:
                ma_co_so = require_clinical_facility_scope(nguoi_dung_hien_tai)
                try:
                    search_conditions.append(dieu_kien_ma_nguon(search_value, ma_co_so))
                except RuntimeError:
                    pass  # citizen-ID key not configured: patient-code search still applies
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
    patient_record_id=None,
    statuses=None,
    exam_status=None,
    exam_statuses=None,
    report_status=None,
    intake_unfinished=False,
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
        patient_record_id=patient_record_id,
        statuses=statuses,
        exam_status=exam_status,
        exam_statuses=exam_statuses,
        report_status=report_status,
        intake_unfinished=intake_unfinished,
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
        "status": StudyModel.status,
        "exam_status": status_order,
        "study_date": StudyModel.study_date,
        "created_at": StudyModel.created_at,
    }
    order = asc if direction == "asc" else desc
    updated = func.coalesce(StudyModel.visit_updated_at, StudyModel.created_at)
    if sort == "priority":
        assigned = case((StudyModel.assignee_id == getattr(nguoi_dung_hien_tai, "id", None), 0), else_=1)
        query = query.order_by(case((StudyModel.exam_status == ExamStatus.COMPLETED, 1), else_=0), assigned, status_order, StudyModel.created_at.desc(), StudyModel.id.desc())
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
                "patient_linked": bool(s.patient_id),
                "patient_directory_id": _patient_directory_id(s),
                "patient_name": s.patient.display_name if s.patient else None,
                "assigned_physician_name": assigned_physician_name,
                "patient_age": s.patient_age,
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
        patient_record_id=request.patient_directory_id,
        statuses=request.statuses,
        exam_status=request.exam_status,
        exam_statuses=request.exam_statuses,
        report_status=request.report_status,
        intake_unfinished=request.intake_unfinished,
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

    # Study timestamps are stored as either YYYY-MM-DD or YYYY-MM-DD HH:MM.
    counters = db.query(
        func.count(case((StudyModel.study_date.startswith(date), 1))),
        func.count(case((StudyModel.exam_status == ExamStatus.WAITING, 1))),
        func.count(case((StudyModel.exam_status == ExamStatus.IN_PROGRESS, 1))),
        func.count(case((StudyModel.exam_status == ExamStatus.COMPLETED, 1))),
    ).select_from(StudyModel)
    today, waiting, in_progress, completed = _apply_clinical_case_scope(counters, current_user).one()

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
            "today": today,
            "pending": waiting + in_progress,
            "waiting": waiting,
            "in_progress": in_progress,
            "completed": completed,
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
    full_name = (doctor.full_name or doctor.email or "").strip()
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
        else "Bác sĩ"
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
    "EXAM_WORKSPACE_OPENED",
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
    raw_actors = {log.actor_id for log in logs if log.actor_id}
    names_by_id = (
        dict(db.query(UserModel.id, func.coalesce(func.nullif(UserModel.full_name, ""), UserModel.email)).filter(UserModel.id.in_(raw_actors)).all())
        if raw_actors
        else {}
    )

    def actor_name(actor_id: str | None) -> str | None:
        return names_by_id.get(actor_id, actor_id)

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
            CaseTimelineEntry(action=action, actor=actor_name(log.actor_id), at=audit_time(log.timestamp), reason=reason)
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

    record_clinical_access(
        db, current_user, loai_hanh_dong="CLINICAL_CASE_READ", ten_thuc_the="study", ma_thuc_the=study.id
    )
    return _case_report_snapshot(db, study)


def _case_report_snapshot(db: Session, study: StudyModel) -> dict[str, Any]:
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
    if not facility_address and co_so:
        times_city = next((item for item in THU_MUC_CO_SO_VINMEC if item.get("id") == "fac-vinmec-times-city"), None)
        times_city_address = times_city.get("address") if times_city else "Số 458 Minh Khai, Phường Vĩnh Tuy, Quận Hai Bà Trưng, Hà Nội."
        co_so_id = str(co_so.id or "")
        co_so_code = str(co_so.facility_code or "")
        if co_so_id == "fac-vinmec-times-city" or co_so_code == "FAC-VINMEC-TC":
            facility_address = times_city_address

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
                "pcos_classification": withhold_pcos_suggestion(
                    (last_p.response_extras_json or {}).get("pcos_classification")
                ),
                "unified_findings": (last_p.response_extras_json or {}).get("unified_findings"),
            }

        review_data = None
        if last_r:
            verified_source = _nguon_hieu_chuan_ban_xem_xet_da_xac_minh(last_r)
            fb = _phan_hoi_nguoi_dung_ban_xem_xet_an_toan(last_r, verified_source)
            rev_doc = db.get(UserModel, last_r.doctor_user_id) if last_r.doctor_user_id else None
            rev_doc_name, rev_doc_title = _format_doctor_title_and_name(rev_doc)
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
                "reviewer_title": rev_doc_title,
                "doctor_action": last_r.doctor_action,
                "time_spent_seconds": last_r.time_spent_seconds,
                "lesion_type": last_r.lesion_type,
                "orads": fb.get("orads"),
                "orads_score": fb.get("orads") if fb.get("orads_score") in (None, "") else fb["orads_score"],
                "morphology_description": fb.get("morphologyDesc") or fb.get("morphology_description"),
                "clinical_notes": last_r.clinical_notes,
                "hitl_feedback": fb,
                "reviewed_at": last_r.created_at.replace(tzinfo=UTC).isoformat() if last_r.created_at else None,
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

    report_images = _active_report_images(images_data)
    reviewers = {
        (image["review"]["reviewer_name"], image["review"]["reviewer_title"])
        for image in report_images if image["review"]
    }
    resolved_doc_name, resolved_doc_title = next(iter(reviewers)) if len(reviewers) == 1 else (None, None)
    assignee_user = db.get(UserModel, study.assignee_id) if study.assignee_id else None
    assignee_name, assignee_title = _format_doctor_title_and_name(assignee_user)
    assigned_physician_name = (assignee_user.full_name or "").strip() if assignee_user else None
    signoff = None
    if study.report_status in {"SIGNED_PRELIM", "APPROVED", "LOCKED"}:
        try:
            verified, signed_rows = _verified_signoff(db, study)
        except HTTPException as exc:
            if exc.status_code != 409:
                raise
        else:
            review_keys = {
                (image["image_id"], image["review"]["review_id"], image["laterality"])
                for image in report_images
                if image["review"] and image["review"]["disposition"] != "EXCLUDED"
            }
            if _matches_signed_reviews(signed_rows, review_keys):
                signoff = {
                    field: getattr(verified, field) for field in (
                        "status", "doctor_name", "doctor_title", "signed_at", "conclusion",
                        "recommendations", "orads_category", "iota_adnex_risk",
                    )
                }

    completed_at = next((entry.at for entry in reversed(timeline) if entry.action == "EXAM_COMPLETED"), None)
    patient = study.patient
    if patient and patient.facility_id != study.facility_id:
        patient = None
    birth_date = patient.birth_date if patient else None
    age = study.patient_age
    if not age and birth_date and study.study_date:
        try:
            dob = date.fromisoformat(birth_date)
            exam = date.fromisoformat(study.study_date[:10])
        except (TypeError, ValueError):
            pass
        else:
            if exam >= dob:
                age = str(exam.year - dob.year - ((exam.month, exam.day) < (dob.month, dob.day)))

    return {
        "study_id": study.id,
        "visit_no": study.visit_no,
        "patient_id": ma_hien_thi_benh_nhan(study.patient, ma_co_so=study.facility_id),
        "patient_linked": bool(study.patient_id),
        "patient_directory_id": _patient_directory_id(study),
        "patient_name": patient.display_name if patient else None,
        # Report header fields come from the persisted directory record, never the browser form.
        "patient_code": patient.patient_code if patient else None,
        "is_demo": bool(study.is_demo),
        "patient_birth_date": birth_date or (str(patient.birth_year) if patient and patient.birth_year else None),
        "patient_gender": patient.gender if patient else None,
        "report_header": report_header,
        "facility_name": co_so.name if co_so else None,
        "facility_address": facility_address,
        "hospital_address": facility_address,
        "department_name": facility_address,
        "patient_age": age,
        "menopausal_status": study.menopausal_status,
        "study_date": study.study_date,
        "completed_at": completed_at.astimezone(ZoneInfo("Asia/Ho_Chi_Minh"))
        if completed_at and study.exam_status == ExamStatus.COMPLETED else None,
        "status": study.status,
        "exam_status": study.exam_status,
        "report_status": study.report_status,
        "review_revision": getattr(study, "review_revision", 0),
        "report_signoff": signoff,
        "assignee_id": study.assignee_id,
        "assignee_name": assignee_name,
        "assignee_title": assignee_title,
        "assigned_physician_name": assigned_physician_name,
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
        raise HTTPException(
            status_code=404,
            detail="Không tìm thấy tệp ảnh gốc trên máy chủ. Vui lòng liên hệ quản trị viên để khôi phục tệp.",
        )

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
    expected_revision: Annotated[int | None, Header(ge=0, alias="X-Case-Expected-Revision")] = None,
    lease_token: Annotated[str | None, Header(alias="X-Case-Lease-Token")] = None,
    page_instance_id: Annotated[str | None, Header(alias="X-Case-Page-Instance-Id")] = None,
    db: Session = Depends(lay_db),
    current_user: UserModel = Depends(require_clinical),
):
    """
    Manually calibrate image pixel spacing (mm/px) using two caliper points and known distance.
    Restricted to DOCTORs holding the case-edit lease, like POST /api/images/{id}/calibrate.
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
    anh = db.query(ImageModel).filter(ImageModel.id == image_id, ImageModel.study_id == study.id).first()
    if not anh:
        raise HTTPException(status_code=404, detail="Image not found for this case.")

    res = calibrate_by_two_point_caliper(payload.point1, payload.point2, payload.known_distance_mm)
    if not res.get("calibrated") or res.get("pixel_spacing_mm") is None:
        raise HTTPException(status_code=422, detail="Tọa độ caliper hoặc khoảng cách không hợp lệ để hiệu chuẩn.")
    # Scale changes every mm value a later review saves, so it needs the same lease and revision CAS
    # as the viewer's calibrate endpoint; otherwise an open viewer signs values it never saw.
    yeu_cau_quyen_giu_ca_benh_dang_hoat_dong(
        db,
        study.id,
        current_user,
        lease_token,
        page_instance_id,
        allow_reviewed=True,
        expected_revision=expected_revision,
        advance_revision=True,
    )
    db.refresh(study)

    anh.pixel_spacing_mm = res["pixel_spacing_mm"]
    anh.calibration_source = "MANUAL_CALIPER"
    study.visit_updated_at = datetime.now(UTC)

    audit_log = AuditLogModel(
        entity_name="image",
        entity_id=image_id,
        action_type="IMAGE_CALIBRATE_MANUAL",
        actor_id=current_user.id,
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
        "review_revision": study.review_revision or 0,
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


def _assessment_prediction_measurements(prediction, image):
    measurements = prediction.measurements if isinstance(prediction.measurements, dict) else {}
    hieu_chuan = lay_hieu_chuan_anh(image)
    if prediction_measurements_match_calibration(measurements, hieu_chuan, prediction.provenance_json):
        return measurements
    stripped = _strip_unverified_physical_measurements(measurements)
    if (
        isinstance(stripped, dict)
        and hieu_chuan.get("calibration_source") == "auto_scalebar"
        and hieu_chuan.get("detected_pixel_spacing_mm") is not None
    ):
        stripped["calibration_source"] = "auto_scalebar"
        stripped["detected_pixel_spacing_mm"] = hieu_chuan["detected_pixel_spacing_mm"]
    return stripped


def _assessment_review_measurements(db, image_id, fallback):
    review = (
        db.query(ReviewModel)
        .filter(ReviewModel.image_id == image_id)
        .order_by(ReviewModel.created_at.desc().nulls_last(), ReviewModel.id.desc())
        .first()
    )
    if (
        review is None
        or not _nguon_hieu_chuan_ban_xem_xet_da_xac_minh(review)
        or not _finite_physical_value(review.max_diameter_mm)
        or review.max_diameter_mm <= 0
    ):
        return fallback
    return {
        **(fallback or {}),
        "max_diameter_mm": review.max_diameter_mm,
        "ortho_diameter_mm": review.ortho_diameter_mm if _finite_physical_value(review.ortho_diameter_mm) else None,
        "calibrated": True,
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
        meas = _assessment_review_measurements(db, img.id, _assessment_prediction_measurements(pred, img))

        sug = generate_auto_assessment(ai_diag, meas, patient_context)
        if sug:
            res_v1 = generate_assessment_suggestions_v1(
                case_id=study.id,
                image_id=img.id,
                source_version=study.review_revision or 1,
                laterality=img.laterality,
                ai_diagnosis=ai_diag,
                measurements=meas,
                patient_context=patient_context,
            )
            suggestions.append(
                {
                    "image_id": img.id,
                    "laterality": img.laterality,
                    **sug,
                    "status": res_v1["status"],
                    "morphology": res_v1["morphology"],
                    "orads": res_v1["orads"],
                    "notes": res_v1["notes"],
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

    img_rec = (
        db.query(ImageModel).filter(ImageModel.id == payload.image_id, ImageModel.study_id == study.id).first()
        if payload.image_id
        else None
    )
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
                meas = _assessment_prediction_measurements(pred, img_rec)

    sug = generate_auto_assessment(ai_diag, meas, patient_context)
    res_v1 = generate_assessment_suggestions_v1(
        case_id=study.id,
        image_id=payload.image_id,
        source_version=study.review_revision or 1,
        laterality=img_rec.laterality if img_rec else None,
        ai_diagnosis=ai_diag,
        measurements=meas,
        patient_context=patient_context,
    )
    return {
        "study_id": study_id,
        "patient_context": patient_context,
        "suggestion": sug,
        "status": res_v1["status"],
        "case_id": res_v1["case_id"],
        "image_id": res_v1["image_id"],
        "source_version": res_v1["source_version"],
        "morphology": res_v1["morphology"],
        "orads": res_v1["orads"],
        "notes": res_v1["notes"],
    }


@router.get(
    "/api/v1/cases/{case_id}/assessment-suggestions",
    response_model=AssessmentSuggestionV1Response,
)
@router.post(
    "/api/v1/cases/{case_id}/assessment-suggestions",
    response_model=AssessmentSuggestionV1Response,
)
def post_assessment_suggestions_v1(
    case_id: str,
    payload: AssessmentSuggestionRequest | None = None,
    image_id: str | None = Query(None),
    include_notes: bool = Query(True),
    db: Session = Depends(lay_db),
    current_user: UserModel = Depends(require_case_reader),
) -> AssessmentSuggestionV1Response:
    """Evaluates validated IOTA morphology, ACR O-RADS US, and drafts clinical notes."""
    study = (
        db.query(StudyModel)
        .filter(
            or_(
                StudyModel.id == case_id,
                StudyModel.visit_no == case_id,
            )
        )
        .first()
    )
    if not study:
        raise HTTPException(status_code=404, detail="Case not found.")
    yeu_cau_truy_cap_doc_ca_benh(db, current_user, study)

    target_image_id = (payload.image_id if payload else None) or image_id
    if target_image_id:
        img = db.query(ImageModel).filter(ImageModel.id == target_image_id, ImageModel.study_id == study.id).first()
        if not img:
            raise HTTPException(status_code=404, detail="Image not found for this case.")
    else:
        img = db.query(ImageModel).filter(ImageModel.study_id == study.id).first()
        if not img:
            raise HTTPException(status_code=404, detail="No images found for this case.")

    patient_context = {
        "menopausal_status": study.menopausal_status,
        "is_premenopausal": (
            True if study.menopausal_status == "PRE" else False if study.menopausal_status == "POST" else None
        ),
        "patient_age": study.patient_age,
        "study_id": study.id,
        **((payload.patient_context if payload else {}) or {}),
    }

    ai_diag = payload.ai_diagnosis if payload else None
    meas = payload.measurements if payload else None

    if ai_diag is None or meas is None:
        pred = (
            db.query(PredictionModel)
            .filter(PredictionModel.image_id == img.id)
            .order_by(PredictionModel.created_at.desc())
            .first()
        )
        if pred:
            if ai_diag is None:
                ai_diag = (pred.response_extras_json or {}).get("ai_diagnosis")
            if meas is None:
                meas = _assessment_prediction_measurements(pred, img)

    meas = _assessment_review_measurements(db, img.id, meas)

    res_v1 = generate_assessment_suggestions_v1(
        case_id=study.id,
        image_id=img.id,
        source_version=study.review_revision or 1,
        laterality=img.laterality,
        ai_diagnosis=ai_diag,
        measurements=meas,
        patient_context=patient_context,
        findings=payload.clinical_findings if payload else None,
        include_notes=include_notes,
    )
    return AssessmentSuggestionV1Response(**res_v1)


def _matches_signed_reviews(rows: list | None, review_keys: set[tuple]) -> bool:
    if not rows or not any(row.get("review_id") for row in rows):
        return True  # Legacy signatures did not record review IDs.
    return review_keys == {(row["image_id"], row["review_id"], row["laterality"]) for row in rows}


def _use_signed_report_measurements(report_data: SavedCaseReportData, signed_rows: list | None) -> None:
    if not _matches_signed_reviews(signed_rows, {
        (row["image_id"], row["review_id"], row["laterality"]) for row in report_data["imageMeasurements"]
    }):
        raise HTTPException(status_code=409, detail="Bản rà soát hiện tại khác phiên bản đã ký.")
    if signed_rows is not None:
        report_data["imageMeasurements"] = signed_rows


def _active_report_images(images: list[dict]) -> list[dict]:
    superseded = {image["replaces_image_id"] for image in images if image["replaces_image_id"]}
    return [image for image in images if image["image_id"] not in superseded]


def _extract_report_data_for_study(study: StudyModel, db: Session, *, with_images: bool = False) -> SavedCaseReportData:
    case = _case_report_snapshot(db, study)
    facility = db.get(FacilityModel, study.facility_id) if study.facility_id else None
    config = facility.config if facility and isinstance(facility.config, dict) else {}
    directory = config.get("directory")
    directory = directory if isinstance(directory, dict) else {}
    rows = []
    images = _active_report_images(case["images"])
    side_labels = {"R": "Buồng trứng phải", "L": "Buồng trứng trái"}
    opposite = {"LEFT": "R", "RIGHT": "L"}.get(case["ovary_side"])
    side_status = {
        "NOT_VISUALIZED": "Không quan sát thấy buồng trứng",
        "SURGICALLY_ABSENT": "Đã phẫu thuật cắt bỏ",
        "NORMAL": "Đã quan sát, không phát hiện bất thường",
        "SUSPECTED": "Có ghi nhận nghi ngờ",
    }.get(case["contralateral_status"])
    side_notes = []
    for side, label in side_labels.items():
        if side == opposite and side_status:
            side_notes.append(f"{label} · {side_status}")
    for image in images:
        review = image["review"]
        if not review:
            continue
        if review["disposition"] == "EXCLUDED":
            continue
        feedback = review["hitl_feedback"]
        context = feedback.get("measurement_context") or {}
        source = context.get("calibration_source") if context.get("version") == 1 and context.get("status") == "AVAILABLE" else None
        manual = feedback.get("manual_measurements") or {}
        has_manual = bool(manual or feedback.get("manual_calipers"))
        diameters = {
            field: (manual.get(label) or {}).get("diameter_mm") if has_manual else review[field]
            for label, field in (("D1", "max_diameter_mm"), ("D2", "ortho_diameter_mm"))
        }
        follicles = feedback.get("follicle_review") or {}
        marks = follicles.get("marks")
        lesion_type = review["lesion_type"]
        if isinstance(lesion_type, str) and lesion_type.strip().casefold() in ("unspecified", "chưa đánh giá"):
            lesion_type = None
        rows.append({
            "image_id": image["image_id"],
            "review_id": review["review_id"],
            "laterality": image["laterality"],
            "reviewed": bool(review["doctor_id"] and review["doctor_id"] != "UNVERIFIED_REVIEWER"),
            "draft": review["review_status"] == "DRAFT",
            "morphology": review["morphology_description"] or lesion_type,
            "notes": review["clinical_notes"],
            "orads": review["orads_score"],
            "doppler": feedback.get("doppler_score"),
            "follicle_count": len(marks) if follicles.get("confirmed") is True and isinstance(marks, list) else None,
            "measurements": {
                **diameters,
                "total_area_cm2": review["total_area_cm2"],
                "calibrated": source in TRUSTED_CALIBRATION_SOURCES,
                "calibration_source": source,
            },
        })
    return SavedCaseReportData(
        facilityKey=study.facility_id,
        hospitalName=case["report_header"],
        hospitalAddress=case["facility_address"],
        hospitalContact=directory.get("hotline"),
        signingLocation=directory.get("signing_location") or case["facility_address"],
        patientId=case["patient_code"],
        patientName=case["patient_name"],
        patientGender={"M": "Nam", "F": "Nữ", "male": "Nam", "female": "Nữ", "other": "Khác"}.get(case["patient_gender"]),
        patientDob=case["patient_birth_date"],
        patientAge=case["patient_age"],
        menopause={"PRE": "Chưa mãn kinh", "POST": "Đã mãn kinh"}.get(case["menopausal_status"]),
        orderDate=case["study_date"],
        completedDate=case["completed_at"].date().isoformat() if case["completed_at"] else None,
        rpid=case["visit_no"],
        clinicalDiagnosis=case["clinical_indication"],
        technique=case["probe_type"],
        imageMeasurements=rows,
        sideNotes=side_notes,
        reportImages=_report_pdf_images(study, images) if with_images else [],
        doctorTitle=case["assignee_title"],
        doctorName=case["assigned_physician_name"],
    )


def _report_pdf_images(study: StudyModel, images: list[dict]) -> list[dict]:
    paths = {image.id: image.raw_path for image in study.images}
    assets = []
    sides = {"R": [], "L": [], "U": []}
    for image in images:
        review = image["review"] or {}
        if (review.get("review_id") and review.get("doctor_id") not in (None, "", "UNVERIFIED_REVIEWER")
                and review.get("disposition") != "EXCLUDED" and review.get("review_status") != "DRAFT"):
            side = image["laterality"]
            sides[side if side in sides else "U"].append(image)
    candidates = sorted(
        ((index, image) for group in sides.values() for index, image in enumerate(group)),
        key=lambda item: item[0],
    )

    def encode_report_image(image) -> bytes | None:
        height, width = image.shape[:2]
        scale = min(1, 2048 / max(height, width))
        if scale < 1:
            image = cv2.resize(image, (max(1, round(width * scale)), max(1, round(height * scale))),
                               interpolation=cv2.INTER_AREA)
        ok, png = cv2.imencode(".png", image)
        return png.tobytes() if ok else None

    for _, image in candidates:
        path = paths[image["image_id"]]
        source = decode_ultrasound_image(path) if path and os.path.isfile(path) else None
        if source is None:
            continue
        raw = encode_report_image(source)
        if raw is None:
            continue
        assets.append({"laterality": image["laterality"], "raw": raw})
        if len(assets) == 2:
            break
    return assets


@router.get("/api/cases/{study_id}/report-preview")
def get_case_report_preview(
    study_id: str,
    current_user: UserModel = Depends(require_case_reader),
    db: Session = Depends(lay_db),
):
    """
    Preview the saved case as an A4 PDF, including a verified sign-off when present.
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

    report_data = _extract_report_data_for_study(study, db, with_images=True)
    report_data["syntheticData"] = SYNTHETIC_DEMO_MODE or bool(study.is_demo)
    verified = None
    if study.report_status in {"SIGNED_PRELIM", "APPROVED"}:
        verified, signed_rows = _verified_signoff(db, study)
        _use_signed_report_measurements(report_data, signed_rows)
    generator = MedicalReportGenerator()
    pdf_bytes = generator.sinh_bao_cao_pdf(report_data, verified_signoff=verified)

    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f"inline; filename={'report' if verified else 'draft_report'}_{study.id}.pdf",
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
    actor_matches = log.actor_id == details.get("doctor_id") or (
        isinstance(details.get("doctor_username"), str) and details.get("doctor_username") == log.actor_id
    )
    if (
        not isinstance(digest, str)
        or not all(isinstance(details.get(field), str) and details[field].strip() for field in required)
        or details.get("status") not in ("SIGNED_PRELIM", "APPROVED")
        or study.report_status not in {details["status"], "LOCKED"}
        or not actor_matches
        or details["signed_at"] != timestamp.strftime("%d/%m/%Y %H:%M")
    ):
        raise invalid
    signer = db.get(UserModel, details["doctor_id"])
    if (
        signer is None or signer.facility_id != study.facility_id
        or ("facility_id" in details and details["facility_id"] != study.facility_id)
        or ("patient_id" in details and details["patient_id"] != study.patient_id)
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
        if not isinstance(image_measurements, list) or not image_measurements or not all(
            isinstance(row, dict) and isinstance(row.get("image_id"), str) and isinstance(row.get("review_id"), str)
            and row.get("laterality") in ("L", "R", None, "U") and "laterality" in row
            for row in image_measurements
        ):
            raise invalid
        revision = details.get("review_revision")
        if type(revision) is not int or not 0 <= revision <= study.review_revision:
            raise invalid
        if revision != study.review_revision:
            # Exam completion can follow a sign-off without changing any review rows.
            completion = (
                db.query(AuditLogModel)
                .filter_by(entity_name="study", entity_id=study.id, action_type="EXAM_COMPLETED")
                .order_by(AuditLogModel.timestamp.desc(), AuditLogModel.id.desc())
                .first()
            )
            if not (
                study.exam_status == ExamStatus.COMPLETED and study.review_revision == revision + 1
                and completion and isinstance(completion.details, dict)
                and completion.details.get("review_revision") == study.review_revision
            ):
                raise invalid
        expected_digest = _signoff_digest(study.id, timestamp, details)
    elif "digest_version" not in details:
        # Existing persisted sign-offs used these exact fields and the UTC ISO timestamp.
        payload = (
            f"{study.id}|{details['doctor_id']}|{details['status']}|{details['conclusion']}|"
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
        status=details["status"],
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
    Approve a reviewed study and record the immutable sign-off audit entry.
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
        allow_finalized=study.report_status == "SIGNED_PRELIM",
        allow_completed=True,
    )
    if payload.final_status == "SIGNED_PRELIM":
        raise HTTPException(status_code=422, detail="Chỉ hỗ trợ duyệt phiếu; không tạo chữ ký sơ bộ mới.")
    try:
        khoa_ca_benh_de_ghi(db, study.id)
        db.refresh(study)
    except OperationalError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Ca khám đang được cập nhật. Vui lòng tải lại.") from exc
    approving_preliminary = study.report_status == "SIGNED_PRELIM"
    require_case_edit_access(db, current_user, study, allow_finalized=approving_preliminary, allow_completed=True)
    if (study.review_revision or 0) != payload.expected_revision:
        raise HTTPException(status_code=409, detail="Phiên bản ca khám đã thay đổi. Vui lòng tải lại.")
    # New approvals require a saved review or a verified historical preliminary signature.
    if not approving_preliminary and study.report_status != "REVIEWED":
        raise HTTPException(status_code=409, detail="Lưu rà soát đầy đủ trước khi phê duyệt.")
    _validate_exam_completion(study, db)
    image_measurements = None
    if approving_preliminary:
        _, image_measurements = _verified_signoff(db, study)
        report_data = _extract_report_data_for_study(study, db)
        _use_signed_report_measurements(report_data, image_measurements)
        image_measurements = report_data["imageMeasurements"]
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
        image_measurements = _extract_report_data_for_study(study, db)["imageMeasurements"]
    if not image_measurements or any(not row["reviewed"] or row["draft"] for row in image_measurements):
        raise HTTPException(status_code=422, detail="Cần ít nhất một kết quả rà soát hoàn chỉnh để ký.")
    details = {
        "doctor_id": current_user.id,
        "doctor_name": doctor_name or current_user.full_name or current_user.email or current_user.id,
        "doctor_title": doctor_title or "Bác sĩ",
        "status": payload.final_status,
        "facility_id": study.facility_id,
        "patient_id": study.patient_id,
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
        actor_id=current_user.id,
        details={**details, "signoff_digest": signoff_digest},
        timestamp=now_utc,
    )
    db.add(audit_entry)
    db.flush()

    study.report_status = payload.final_status
    study.visit_updated_at = now_utc
    study.review_revision = details["review_revision"]
    thu_hoi_moi_quyen_giu_ca_benh(db, study.id)
    try:
        db.commit()
    except (IntegrityError, OperationalError) as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Hồ sơ hoặc phiên bản rà soát đã thay đổi trước khi ký.") from exc
    db.refresh(study)

    return ClinicalSignOffResponse(
        success=True,
        study_id=study.id,
        status=study.report_status,
        signed_by=doctor_name or current_user.full_name or current_user.email or current_user.id,
        signed_by_id=current_user.id,
        signed_at=now_formatted,
        signoff_digest=signoff_digest,
        review_revision=study.review_revision,
    )


# Backward compatibility aliases
danh_sach_ca_benh = list_cases
