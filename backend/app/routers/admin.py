"""
Admin governance, reporting, audit, and dataset summary endpoints.
"""

import csv
import io
import json
import os
import uuid
from collections import Counter, defaultdict
from datetime import UTC, date, datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from fastapi.responses import JSONResponse
from sqlalchemy import String, and_, cast, desc, false, func, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from backend.app.security import require_admin
from backend.core.study_domains import REPORT_REVIEWED_STATUSES, ExamStatus, LegacyCaseStatus
from backend.db.database import (
    AuditLogModel,
    FacilityModel,
    ImageModel,
    PatientModel,
    PendingGoogleIdentityLinkModel,
    PredictionModel,
    RegionCaliperEventModel,
    ReviewModel,
    StudyModel,
    UserModel,
    UserRoleGrantModel,
    lay_db,
)
from backend.schemas.schemas import (
    AdminAnalyticsSummary,
    AdminApproveGoogleLinkRequest,
    AdminCreateUserRequest,
    AdminCreateUserResponse,
    AdminDepartmentCreateRequest,
    AdminDepartmentUpdateRequest,
    AdminUpdateUserRequest,
    DoctorProductivityItem,
)
from backend.services.facility_service import is_global_admin
from backend.services.ground_truth_service import dieu_kien_ground_truth_chinh_thuc
from backend.services.user_roles import co_vai_tro

router = APIRouter(tags=["Admin Governance"], dependencies=[Depends(require_admin)])


def _truy_van_ca_chup_co_so_co_pham_vi(db: Session, nguoi_dung_hien_tai: UserModel):
    query = db.query(StudyModel)
    ma_co_so = getattr(nguoi_dung_hien_tai, "facility_id", None)
    if is_global_admin(nguoi_dung_hien_tai):
        return query
    if not ma_co_so:
        return query.filter(false())
    return query.filter(StudyModel.facility_id == ma_co_so)


def _truy_van_ban_xem_xet_co_so_co_pham_vi(db: Session, nguoi_dung_hien_tai: UserModel):
    query = db.query(ReviewModel)
    ma_co_so = getattr(nguoi_dung_hien_tai, "facility_id", None)
    if is_global_admin(nguoi_dung_hien_tai):
        return query
    if not ma_co_so:
        return query.filter(false())
    return (
        query.join(ImageModel, ReviewModel.image_id == ImageModel.id)
        .join(StudyModel, ImageModel.study_id == StudyModel.id)
        .filter(StudyModel.facility_id == ma_co_so)
    )


def _audit_actor_matches(db: Session, pattern: str):
    """Match audit actor IDs by actor identifier or resolved user name."""
    return or_(
        AuditLogModel.actor_id.ilike(pattern),
        AuditLogModel.actor_id.in_(db.query(UserModel.id).filter(UserModel.full_name.ilike(pattern))),
    )


def _truy_van_kiem_toan_co_so_co_pham_vi(db: Session, nguoi_dung_hien_tai: UserModel):
    """Filter audit rows to resolvable records in the admin's facility."""
    query = db.query(AuditLogModel)
    ma_co_so = getattr(nguoi_dung_hien_tai, "facility_id", None)
    if is_global_admin(nguoi_dung_hien_tai):
        return query
    if not ma_co_so:
        return query.filter(false())

    study_subq = db.query(StudyModel.id).filter(StudyModel.facility_id == ma_co_so)
    image_subq = db.query(ImageModel.id).filter(ImageModel.study_id.in_(study_subq))
    review_subq = db.query(ReviewModel.id).filter(ReviewModel.image_id.in_(image_subq))
    region_subq = db.query(RegionCaliperEventModel.region_id).filter(RegionCaliperEventModel.image_id.in_(image_subq))
    return query.filter(
        or_(
            and_(AuditLogModel.entity_name == "study", AuditLogModel.entity_id.in_(study_subq)),
            and_(
                AuditLogModel.entity_name.in_(["image", "region_assignment"]), AuditLogModel.entity_id.in_(image_subq)
            ),
            and_(AuditLogModel.entity_name == "doctor_reviews", AuditLogModel.entity_id.in_(review_subq)),
            and_(
                AuditLogModel.entity_name.in_(["region_caliper"]),
                AuditLogModel.entity_id.in_(region_subq),
            ),
            AuditLogModel.entity_id.in_(study_subq),
            AuditLogModel.entity_id.in_(image_subq),
        )
    )


_AUDIT_DETAIL_ENUMS = {
    "CLINICAL_CASE_READ": {"outcome": ("ALLOWED", "DENIED")},
    "CLINICAL_CASE_ACCESS_DENIED": {"outcome": ("ALLOWED", "DENIED")},
    "CLINICAL_API_ACCESS_DENIED": {"outcome": ("ALLOWED", "DENIED")},
    "CLINICAL_IMAGE_READ": {"outcome": ("ALLOWED", "DENIED")},
    "CLINICAL_MASK_READ": {"outcome": ("ALLOWED", "DENIED")},
    "CLINICAL_FOLLICLE_BUNDLE_READ": {"outcome": ("ALLOWED", "DENIED")},
    "CLINICAL_REPORT_PREVIEW": {"outcome": ("ALLOWED", "DENIED")},
    "CLINICAL_REPORT_EXPORT": {"outcome": ("ALLOWED", "DENIED")},
    "CLINICAL_CASE_SIGNOFF": {"status": ("SIGNED_PRELIM", "APPROVED")},
    "GOOGLE_IDENTITY_LINK_APPROVE": {"provider": ("google",)},
    "IMAGE_QUALITY_UPDATED": {"quality_status": ("PENDING_REVIEW", "ACCEPTED", "NEEDS_REUPLOAD", "REJECTED")},
    "UPLOAD_IMAGE": {"laterality": ("L", "R", "UNKNOWN")},
}
_AUDIT_DETAIL_COUNTS = {
    "CASE_REASSIGNED": ("review_revision",),
    "CLINICAL_CASE_DELETE": ("images_associated",),
    "CLINICAL_CASE_SIGNOFF": ("review_revision",),
    "DOCTOR_ACCEPTED_RAW": ("previous_revision", "new_revision"),
    "DOCTOR_MODIFIED": ("previous_revision", "new_revision"),
    "DOCTOR_REJECTED_ALL": ("previous_revision", "new_revision"),
    "IMAGE_IQA_WARNING_OVERRIDE": ("review_revision",),
    "IMAGE_QUALITY_UPDATED": ("review_revision",),
}
_AUDIT_DETAIL_FLAGS = {
    "ADMIN_USER_UPDATE": ("is_active",),
    "BACKUP_CREATED": ("included_images",),
    "VALIDATE_IQA": ("is_acceptable",),
}


_STATIC_ACTOR_MAP: dict[str, str] = {
    "admin": "Quản trị viên Hệ thống",
    "demo.admin": "Quản trị viên Hệ thống",
    "local-owner-request": "Quản trị viên",
    "ai-inference-engine": "Hệ thống AI (Suy luận U-Net++)",
    "system_ai_engine": "Hệ thống AI (Tự động)",
    "demo-seed": "Dữ liệu mẫu (Khởi tạo)",
    "demo-seeder": "Dữ liệu mẫu (Khởi tạo)",
    "clinical-admissions": "Bộ phận Tiếp nhận",
    "demo.tk01": "Kỹ thuật viên phòng khám",
}


def _build_user_map(db: Session, logs: list[AuditLogModel]) -> dict[str, str]:
    actor_ids = {log.actor_id for log in logs if log.actor_id}
    user_map: dict[str, str] = dict(_STATIC_ACTOR_MAP)
    if not actor_ids:
        return user_map
    users = (
        db.query(UserModel.id, UserModel.full_name)
        .filter(UserModel.id.in_(actor_ids))
        .all()
    )
    for u in users:
        name = u.full_name.strip() if u.full_name else ""
        if name and u.id:
            user_map[u.id] = name
    for log in logs:
        if log.actor_id and log.actor_id not in user_map and isinstance(log.details, dict):
            doc_name = log.details.get("doctor_name")
            if isinstance(doc_name, str) and doc_name.strip():
                user_map[log.actor_id] = doc_name.strip()
    return user_map


def _build_object_map(db: Session, logs: list[AuditLogModel]) -> dict[tuple[str, str], str]:
    """Resolve human-readable object names without N+1 queries."""
    if not logs:
        return {}

    image_ids: set[str] = set()
    study_ids: set[str] = set()
    user_ids: set[str] = set()
    pat_dir_ids: set[str] = set()

    for log in logs:
        ename = log.entity_name or ""
        eid = log.entity_id or ""
        if not eid:
            continue
        if ename == "image":
            image_ids.add(eid)
        elif ename == "study":
            study_ids.add(eid)
        elif ename in ("user", "users"):
            user_ids.add(eid)
        elif ename == "patient_directory":
            pat_dir_ids.add(eid)

    object_map: dict[tuple[str, str], str] = {}

    # 1. Images
    if image_ids:
        images = (
            db.query(ImageModel.id, ImageModel.laterality, ImageModel.raw_path, ImageModel.filename)
            .filter(ImageModel.id.in_(image_ids))
            .all()
        )
        for img in images:
            side = img.laterality or ""
            side_text = "buồng trứng Trái" if side == "L" else ("buồng trứng Phải" if side == "R" else "buồng trứng")
            raw_name = os.path.basename(img.raw_path) if img.raw_path else (img.filename or "")
            has_friendly_file = bool(raw_name and not raw_name.startswith(img.id) and len(raw_name) <= 45)
            if has_friendly_file:
                display = f"Ảnh {side_text} ({raw_name})"
            elif side in ("L", "R"):
                display = f"Ảnh {side_text}"
            else:
                display = f"Ảnh siêu âm ({img.id[:8]})" if len(img.id) > 12 else f"Ảnh siêu âm {img.id}"
            object_map[("image", img.id)] = display

    # 2. Studies
    if study_ids:
        studies = (
            db.query(StudyModel.id, StudyModel.visit_no, StudyModel.patient_id)
            .filter(StudyModel.id.in_(study_ids))
            .all()
        )
        patient_dir_ids_from_studies = {s.patient_id for s in studies if s.patient_id}
        pat_name_map = {}
        if patient_dir_ids_from_studies:
            pats = (
                db.query(PatientModel.id, PatientModel.display_name, PatientModel.patient_code)
                .filter(PatientModel.id.in_(patient_dir_ids_from_studies))
                .all()
            )
            pat_name_map = {p.id: (p.display_name or p.patient_code or "") for p in pats}

        for s in studies:
            pat_name = pat_name_map.get(s.patient_id)
            code = s.visit_no or s.id
            if pat_name:
                display = f"Ca khám - {pat_name} ({code})"
            elif code and not code.startswith(s.id):
                display = f"Ca khám {code}"
            elif s.id.startswith("demo-study-"):
                display = f"Ca khám {s.id}"
            else:
                display = f"Ca khám #{s.id[:8]}" if len(s.id) > 12 else f"Ca khám {s.id}"
            object_map[("study", s.id)] = display

    # 3. Patient Directory
    if pat_dir_ids:
        patients = (
            db.query(PatientModel.id, PatientModel.display_name, PatientModel.patient_code)
            .filter(PatientModel.id.in_(pat_dir_ids))
            .all()
        )
        for p in patients:
            pname = p.display_name or p.patient_code or "Bệnh nhân"
            object_map[("patient_directory", p.id)] = f"Hồ sơ bệnh nhân - {pname}"

    # 4. Users
    if user_ids:
        users = (
            db.query(UserModel.id, UserModel.full_name, UserModel.email)
            .filter(UserModel.id.in_(user_ids))
            .all()
        )
        for u in users:
            uname = u.full_name or u.email or u.id
            object_map[("user", u.id)] = f"Tài khoản {uname}"
            object_map[("users", u.id)] = f"Tài khoản {uname}"

    # 5. Backups and other entities
    for log in logs:
        ename = log.entity_name or ""
        eid = log.entity_id or ""
        key = (ename, eid)
        if key not in object_map:
            if ename == "image" or (log.action_type and ("IMAGE" in log.action_type or "MASK" in log.action_type)):
                side = (log.details or {}).get("laterality") if isinstance(log.details, dict) else None
                side_text = "buồng trứng Trái" if side == "L" else ("buồng trứng Phải" if side == "R" else "buồng trứng")
                if eid.startswith("demo-img-"):
                    object_map[key] = f"Ảnh {side_text} ({eid})"
                else:
                    object_map[key] = f"Ảnh {side_text}"
            elif ename == "study" or (log.action_type and ("CASE" in log.action_type or "VISIT" in log.action_type)):
                if eid.startswith("demo-study-") or eid.startswith("syn-study-"):
                    object_map[key] = f"Ca khám {eid}"
                else:
                    object_map[key] = "Ca khám"
            elif ename == "doctor_reviews":
                if eid.endswith("-L"):
                    object_map[key] = "Đánh giá buồng trứng Trái"
                elif eid.endswith("-R"):
                    object_map[key] = "Đánh giá buồng trứng Phải"
                else:
                    object_map[key] = "Đánh giá của bác sĩ"
            elif ename == "backup":
                object_map[key] = f"Bản sao lưu ({eid})"
            elif ename == "facility_settings":
                object_map[key] = "Cấu hình cơ sở"
            elif ename == "user_feedback":
                object_map[key] = "Ý kiến phản hồi người dùng"
            elif ename == "auth":
                object_map[key] = "Phiên xác thực"

    return object_map


def _serialize_audit_log(
    log_item: AuditLogModel,
    user_map: dict[str, str] | None = None,
    object_map: dict[tuple[str, str], str] | None = None,
) -> dict:
    """Expose operational context by action and value type, excluding arbitrary text and IDs."""
    details = log_item.details if isinstance(log_item.details, dict) else {}
    visible_details = {
        key: details[key]
        for key, allowed in _AUDIT_DETAIL_ENUMS.get(log_item.action_type, {}).items()
        if details.get(key) in allowed
    }
    for key in _AUDIT_DETAIL_COUNTS.get(log_item.action_type, ()):
        value = details.get(key)
        if type(value) is int and value >= 0:
            visible_details[key] = value
    for key in _AUDIT_DETAIL_FLAGS.get(log_item.action_type, ()):
        value = details.get(key)
        if type(value) is bool:
            visible_details[key] = value
    actor_name = user_map.get(log_item.actor_id) if user_map else None
    object_name = object_map.get((log_item.entity_name, log_item.entity_id)) if object_map else None
    return {
        "id": log_item.id,
        "entity_name": log_item.entity_name,
        "entity_id": log_item.entity_id,
        "object_name": object_name,
        "action_type": log_item.action_type,
        "actor_id": log_item.actor_id,
        "actor_name": actor_name,
        "details": visible_details or None,
        "timestamp": log_item.timestamp.strftime("%d/%m/%Y %H:%M:%S") if log_item.timestamp else "",
    }


REPORT_TIMEZONE = timezone(timedelta(hours=7))


def _gio_bao_cao(thoi_diem: datetime) -> datetime:
    """Stored timestamps are naive UTC; reports show Vietnam time."""
    return (thoi_diem if thoi_diem.tzinfo else thoi_diem.replace(tzinfo=UTC)).astimezone(REPORT_TIMEZONE)


ReportProgressFilter = ExamStatus | Literal["NOT_COMPLETED", "REVIEWED", "PENDING", "ACTIVE", "ALL"]


def _filter_report_progress(query, status: ReportProgressFilter | None):
    if status == "NOT_COMPLETED":
        return query.filter(StudyModel.exam_status.in_((ExamStatus.WAITING, ExamStatus.IN_PROGRESS)))
    if status in (ExamStatus.WAITING, ExamStatus.IN_PROGRESS, ExamStatus.COMPLETED):
        return query.filter(StudyModel.exam_status == status)
    if status == "REVIEWED":
        return query.filter(StudyModel.report_status.in_(REPORT_REVIEWED_STATUSES))
    if status in ("PENDING", "ACTIVE"):
        return query.filter(StudyModel.report_status.not_in(REPORT_REVIEWED_STATUSES))
    return query


def _included_ai_review(review: ReviewModel) -> bool:
    feedback = review.hitl_feedback if isinstance(review.hitl_feedback, dict) else {}
    return bool(
        review.prediction_id
        and feedback.get("review_status") in (None, "COMPLETED")
        and feedback.get("disposition") != "EXCLUDED"
    )


def _loc_ca_chup_bao_cao(
    db: Session,
    current_user: UserModel,
    facility_id: str | None,
    start_date: date | None,
    end_date: date | None,
    status: ReportProgressFilter | None,
    days: int | None = None,
):
    """Studies in the admin's scope matching the report filters (dates on studies.created_at, Vietnam time)."""
    study_query = _truy_van_ca_chup_co_so_co_pham_vi(db, current_user)
    if facility_id:
        study_query = study_query.filter(StudyModel.facility_id == facility_id)

    if start_date and end_date and start_date > end_date:
        raise HTTPException(status_code=422, detail="Ngày kết thúc phải bằng hoặc sau ngày bắt đầu.")
    if start_date:
        start_at = datetime.combine(start_date, datetime.min.time(), tzinfo=REPORT_TIMEZONE)
        study_query = study_query.filter(StudyModel.created_at >= start_at.astimezone(UTC))
    if end_date:
        end_at = datetime.combine(end_date, datetime.min.time(), tzinfo=REPORT_TIMEZONE) + timedelta(days=1)
        study_query = study_query.filter(StudyModel.created_at < end_at.astimezone(UTC))

    # Keep relative-day filters for existing API clients.
    if isinstance(days, int) and not (start_date or end_date):
        cutoff = datetime.now(UTC) - timedelta(days=days)
        study_query = study_query.filter(StudyModel.created_at >= cutoff)

    return _filter_report_progress(study_query, status)


@router.get("/api/admin/doctor-stats", response_model=list[DoctorProductivityItem])
def get_doctor_productivity_stats(
    db: Session = Depends(lay_db),
    current_user: UserModel = Depends(require_admin),
    facility_id: str | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
    status: ReportProgressFilter | None = None,
):
    """Per-clinician review counts and AI consensus over reviews of images in the filtered studies."""
    ma_co_so = getattr(current_user, "facility_id", None)
    users_query = (
        db.query(UserModel)
        .join(UserRoleGrantModel, UserRoleGrantModel.user_id == UserModel.id)
        .filter(UserRoleGrantModel.role == "DOCTOR")
        .distinct()
    )
    if is_global_admin(current_user):
        pass
    elif ma_co_so:
        users_query = users_query.filter(UserModel.facility_id == ma_co_so)
    else:
        users_query = users_query.filter(false())
    if facility_id:
        users_query = users_query.filter(UserModel.facility_id == facility_id)
    danh_sach_bac_si = users_query.all()

    review_query = _truy_van_ban_xem_xet_co_so_co_pham_vi(db, current_user)
    if facility_id or start_date or end_date or status:
        study_ids = _loc_ca_chup_bao_cao(db, current_user, facility_id, start_date, end_date, status).with_entities(
            StudyModel.id
        )
        image_ids = db.query(ImageModel.id).filter(ImageModel.study_id.in_(study_ids))
        review_query = review_query.filter(ReviewModel.image_id.in_(image_ids))
    reviewed_ids = [row[0] for row in review_query.with_entities(ReviewModel.doctor_user_id).distinct().all() if row[0]]

    results: list[DoctorProductivityItem] = []
    processed_keys = set()

    for doc in danh_sach_bac_si:
        if doc.id in processed_keys:
            continue
        processed_keys.add(doc.id)

        revs = review_query.filter(ReviewModel.doctor_user_id == doc.id).all()

        signed_count = len(revs)
        # AI agreement is defined only for reviews of an AI prediction; manual reviews have none.
        ai_revs = [r for r in revs if _included_ai_review(r)]
        raw_accepted = sum(1 for r in ai_revs if r.doctor_action == "ACCEPTED_RAW")
        modified = sum(1 for r in ai_revs if r.doctor_action == "MODIFIED")
        rejected = sum(1 for r in ai_revs if r.doctor_action == "REJECTED_ALL")
        consensus = round((raw_accepted / len(ai_revs)) * 100.0, 1) if ai_revs else None

        durations = [
            r.time_spent_seconds for r in revs if r.time_spent_seconds is not None and r.time_spent_seconds >= 0
        ]
        avg_sec = round(sum(durations) / len(durations), 1) if durations else None

        latest_rev = max(revs, key=lambda r: r.created_at) if revs else None
        last_act = (
            _gio_bao_cao(latest_rev.created_at).strftime("%d/%m/%Y %H:%M")
            if latest_rev and latest_rev.created_at
            else "Chưa hoạt động"
        )

        results.append(
            DoctorProductivityItem(
                doctor_id=doc.id,
                doctor_name=doc.full_name or doc.email or doc.id,
                facility_id=doc.facility_id,
                department=doc.department,
                signed_count=signed_count,
                raw_accepted_count=raw_accepted,
                modified_count=modified,
                rejected_count=rejected,
                consensus_rate_pct=consensus,
                avg_review_seconds=avg_sec,
                review_duration_count=len(durations),
                last_active=last_act,
            )
        )

    for rev_id in reviewed_ids:
        if rev_id in processed_keys or not rev_id:
            continue
        processed_keys.add(rev_id)
        revs = review_query.filter(ReviewModel.doctor_id == rev_id).all()
        signed_count = len(revs)
        # AI agreement is defined only for reviews of an AI prediction; manual reviews have none.
        ai_revs = [r for r in revs if _included_ai_review(r)]
        raw_accepted = sum(1 for r in ai_revs if r.doctor_action == "ACCEPTED_RAW")
        modified = sum(1 for r in ai_revs if r.doctor_action == "MODIFIED")
        rejected = sum(1 for r in ai_revs if r.doctor_action == "REJECTED_ALL")
        consensus = round((raw_accepted / len(ai_revs)) * 100.0, 1) if ai_revs else None
        durations = [
            r.time_spent_seconds for r in revs if r.time_spent_seconds is not None and r.time_spent_seconds >= 0
        ]
        avg_sec = round(sum(durations) / len(durations), 1) if durations else None
        latest_rev = max(revs, key=lambda r: r.created_at) if revs else None
        last_act = (
            _gio_bao_cao(latest_rev.created_at).strftime("%d/%m/%Y %H:%M")
            if latest_rev and latest_rev.created_at
            else "Chưa hoạt động"
        )

        results.append(
            DoctorProductivityItem(
                doctor_id=rev_id,
                doctor_name=f"BS ({rev_id})",
                department=None,
                signed_count=signed_count,
                raw_accepted_count=raw_accepted,
                modified_count=modified,
                rejected_count=rejected,
                consensus_rate_pct=consensus,
                avg_review_seconds=avg_sec,
                review_duration_count=len(durations),
                last_active=last_act,
            )
        )

    return sorted(results, key=lambda x: x.signed_count, reverse=True)


def _phan_loai_nhom_ton_thuong(van_ban_ton_thuong: str | None) -> str:
    """Normalize free-text and code-based morphology/histology labels into canonical clinical pathology types."""
    if not van_ban_ton_thuong or not isinstance(van_ban_ton_thuong, str):
        return "Khác / Chưa ghi nhận"
    txt = van_ban_ton_thuong.casefold()
    # Malignancy first: "ung thư biểu mô tuyến thanh dịch" must not fall into the benign serous group.
    if any(k in txt for k in ["carcinoma", "ung thư", "ác tính"]):
        return "Ung thư / ác tính"
    if any(k in txt for k in ["dermoid", "teratoma", "u quái", "u bì"]):
        return "U quái (Dermoid cyst)"
    if any(k in txt for k in ["chocolate", "endometrioma", "lạc nội mạc"]):
        return "Nang lạc nội mạc tử cung (Chocolate cyst)"
    if any(k in txt for k in ["serous", "thanh dịch"]):
        return "U nang tuyến thanh dịch"
    if any(k in txt for k in ["mucinous", "tuyến nhầy", "nhầy"]):
        return "U nang tuyến nhầy"
    # Morphology-only text ("nang đơn thùy…", "nang nhiều thùy") is not a lesion type.
    if any(k in txt for k in ["simple cyst", "nang đơn giản"]):
        return "Nang đơn giản"
    if any(k in txt for k in ["theca", "tế bào vỏ"]):
        return "U tế bào vỏ (Thecoma)"
    if any(k in txt for k in ["normal", "bình thường"]):
        return "Buồng trứng bình thường"
    return "Khác / Chưa ghi nhận"


def _ban_xem_xet_moi_nhat_cho_ca_chup(study: StudyModel) -> ReviewModel | None:
    danh_sach_ban_xem_xet = [review for image in study.images for review in image.reviews]
    return max(danh_sach_ban_xem_xet, key=lambda review: (review.created_at, review.id), default=None)


def _danh_sach_khoa_loc_bac_si(db: Session, ma_bac_si: str) -> tuple[set[str], str]:
    """Resolve the UI's user ID to persisted review and assignment identifiers."""
    bac_si = db.query(UserModel).filter(UserModel.id == ma_bac_si).first()
    if bac_si is None:
        return {ma_bac_si}, ma_bac_si
    return {bac_si.id}, bac_si.id


def _study_matches_doctor(
    study: StudyModel,
    ban_xem_xet_moi_nhat: ReviewModel | None,
    danh_sach_ma_bac_si_ban_xem_xet: set[str],
    ma_nguoi_duoc_giao: str,
) -> bool:
    if ban_xem_xet_moi_nhat:
        return ban_xem_xet_moi_nhat.doctor_id in danh_sach_ma_bac_si_ban_xem_xet
    return (study.assignee_id or "Chưa phân công") == ma_nguoi_duoc_giao


@router.get("/api/admin/analytics/summary", response_model=AdminAnalyticsSummary)
def get_admin_analytics_summary(
    days: int | None = Query(None, ge=1, le=365),
    start_date: date | None = None,
    end_date: date | None = None,
    doctor_id: str | None = None,
    status: ReportProgressFilter | None = None,
    db: Session = Depends(lay_db),
    current_user: UserModel = Depends(require_admin),
    facility_id: str | None = None,
):
    """Returns executive-level MIS metrics across operational, clinical, and AI performance."""
    study_query = _loc_ca_chup_bao_cao(db, current_user, facility_id, start_date, end_date, status, days)

    study_list = study_query.options(selectinload(StudyModel.images).selectinload(ImageModel.reviews)).all()
    latest_reviews_by_study = {study.id: _ban_xem_xet_moi_nhat_cho_ca_chup(study) for study in study_list}
    if doctor_id:
        danh_sach_ma_bac_si_ban_xem_xet, assignee_id = _danh_sach_khoa_loc_bac_si(db, doctor_id)
        study_list = [
            study
            for study in study_list
            if _study_matches_doctor(
                study,
                latest_reviews_by_study[study.id],
                danh_sach_ma_bac_si_ban_xem_xet,
                assignee_id,
            )
        ]

    total_cases = len(study_list)
    completed_cases = sum(1 for s in study_list if s.exam_status == ExamStatus.COMPLETED)
    waiting_cases = sum(1 for s in study_list if s.exam_status == ExamStatus.WAITING)
    in_progress_cases = total_cases - completed_cases - waiting_cases
    pending_cases = waiting_cases + in_progress_cases

    matched_study_ids = [s.id for s in study_list]

    image_query = db.query(ImageModel)
    if matched_study_ids:
        image_query = image_query.filter(ImageModel.study_id.in_(matched_study_ids))
    elif total_cases == 0:
        image_query = image_query.filter(false())
    total_images = image_query.count()

    matched_image_ids = [img.id for img in image_query.all()]

    pred_query = db.query(PredictionModel)
    if matched_image_ids:
        pred_query = pred_query.filter(PredictionModel.image_id.in_(matched_image_ids))
    elif total_images == 0:
        pred_query = pred_query.filter(false())
    total_predictions = pred_query.count()

    scored_predictions = pred_query.filter(PredictionModel.iqa_score.isnot(None))
    iqa_scored_count = scored_predictions.count()
    avg_iqa_val = scored_predictions.with_entities(func.avg(PredictionModel.iqa_score)).scalar()
    avg_iqa_score = round(float(avg_iqa_val), 3) if avg_iqa_val is not None else None
    pass_iqa_count = scored_predictions.filter(PredictionModel.iqa_score >= 0.5).count()
    iqa_pass_rate_pct = round((pass_iqa_count / iqa_scored_count) * 100.0, 1) if iqa_scored_count > 0 else None

    preds_all = pred_query.all()
    iqa_tiers = {
        "Xuất sắc (≥ 0.8)": sum(1 for p in preds_all if p.iqa_score and p.iqa_score >= 0.8),
        "Đạt chuẩn (0.5 - 0.8)": sum(1 for p in preds_all if p.iqa_score and 0.5 <= p.iqa_score < 0.8),
        "Cần chú ý (< 0.5)": sum(1 for p in preds_all if p.iqa_score is not None and p.iqa_score < 0.5),
    }

    rev_query = db.query(ReviewModel)
    if matched_image_ids:
        rev_query = rev_query.filter(ReviewModel.image_id.in_(matched_image_ids))
    elif total_images == 0:
        rev_query = rev_query.filter(false())
    total_reviews = rev_query.count()

    ai_rev_query = rev_query.filter(
        ReviewModel.prediction_id.isnot(None),
        func.coalesce(ReviewModel.hitl_feedback["review_status"].as_string(), "COMPLETED") == "COMPLETED",
        func.coalesce(ReviewModel.hitl_feedback["disposition"].as_string(), "INCLUDED") != "EXCLUDED",
    )
    ai_review_count = ai_rev_query.count()
    raw_accepted = ai_rev_query.filter(ReviewModel.doctor_action == "ACCEPTED_RAW").count()
    modified = ai_rev_query.filter(ReviewModel.doctor_action == "MODIFIED").count()
    rejected = ai_rev_query.filter(ReviewModel.doctor_action == "REJECTED_ALL").count()
    overall_consensus_rate_pct = round((raw_accepted / ai_review_count) * 100.0, 1) if ai_review_count > 0 else None

    action_distribution = {
        "ACCEPTED_RAW": raw_accepted,
        "MODIFIED": modified,
        "REJECTED_ALL": rejected,
    }

    recorded_durations = rev_query.filter(
        ReviewModel.time_spent_seconds.isnot(None), ReviewModel.time_spent_seconds >= 0
    )
    review_duration_count = recorded_durations.count()
    avg_dur = recorded_durations.with_entities(func.avg(ReviewModel.time_spent_seconds)).scalar()
    avg_review_seconds = round(float(avg_dur), 1) if avg_dur is not None else None

    active_docs = rev_query.with_entities(ReviewModel.doctor_id).distinct().count()

    orads_distribution = {
        "O-RADS 0": 0,
        "O-RADS 1": 0,
        "O-RADS 2": 0,
        "O-RADS 3": 0,
        "O-RADS 4": 0,
        "O-RADS 5": 0,
        "Chưa ghi nhận": 0,
    }
    for study in study_list:
        ban_xem_xet_moi_nhat = latest_reviews_by_study[study.id]
        fb = ban_xem_xet_moi_nhat.hitl_feedback if ban_xem_xet_moi_nhat else None
        if isinstance(fb, dict):
            val = str(fb.get("orads") or fb.get("orads_score") or "").upper().strip()
            matched = False
            for k in (
                "O-RADS 0",
                "O-RADS 1",
                "O-RADS 2",
                "O-RADS 3",
                "O-RADS 4",
                "O-RADS 5",
            ):
                if k in val or k.replace("-", " ") in val or k.replace("-", "") in val:
                    orads_distribution[k] += 1
                    matched = True
                    break
            if not matched:
                orads_distribution["Chưa ghi nhận"] += 1
        else:
            orads_distribution["Chưa ghi nhận"] += 1

    lesion_distribution = {
        "U quái (Dermoid cyst)": 0,
        "Nang lạc nội mạc tử cung (Chocolate cyst)": 0,
        "U nang tuyến thanh dịch": 0,
        "U nang tuyến nhầy": 0,
        "Nang đơn giản": 0,
        "U tế bào vỏ (Thecoma)": 0,
        "Ung thư / ác tính": 0,
        "Buồng trứng bình thường": 0,
        "Khác / Chưa ghi nhận": 0,
    }
    for study in study_list:
        ban_xem_xet_moi_nhat = latest_reviews_by_study[study.id]
        fb = (
            ban_xem_xet_moi_nhat.hitl_feedback
            if ban_xem_xet_moi_nhat and isinstance(ban_xem_xet_moi_nhat.hitl_feedback, dict)
            else {}
        )
        raw_val = ban_xem_xet_moi_nhat.lesion_type if ban_xem_xet_moi_nhat else None
        if (not raw_val or raw_val == "UNSPECIFIED") and isinstance(fb, dict):
            raw_val = fb.get("lesion_type") or fb.get("morphology_description")
        category = _phan_loai_nhom_ton_thuong(raw_val)
        if category in lesion_distribution:
            lesion_distribution[category] += 1
        else:
            lesion_distribution["Khác / Chưa ghi nhận"] += 1

    # Timeline Trend
    timeline_trend = []
    if study_list:
        trend_end = end_date or datetime.now(REPORT_TIMEZONE).date()
        effective_days = days if isinstance(days, int) and days > 0 else 14
        trend_days = min((trend_end - start_date).days + 1, 14) if start_date else min(effective_days, 14)
        trend_days = max(trend_days, 1)
        for i in range(trend_days - 1, -1, -1):
            day_date = trend_end - timedelta(days=i)
            day_label = day_date.strftime("%d/%m")
            day_studies = [s for s in study_list if s.created_at and _gio_bao_cao(s.created_at).date() == day_date]
            tot = len(day_studies)
            comp = sum(1 for s in day_studies if s.exam_status == ExamStatus.COMPLETED)
            waiting = sum(1 for s in day_studies if s.exam_status == ExamStatus.WAITING)
            timeline_trend.append(
                {
                    "date": day_label,
                    "total": tot,
                    "completed": comp,
                    "waiting": waiting,
                    "in_progress": tot - comp - waiting,
                }
            )

    return AdminAnalyticsSummary(
        total_cases=total_cases,
        completed_cases=completed_cases,
        pending_cases=pending_cases,
        waiting_cases=waiting_cases,
        in_progress_cases=in_progress_cases,
        total_images=total_images,
        total_predictions=total_predictions,
        total_reviews=total_reviews,
        ai_review_count=ai_review_count,
        overall_consensus_rate_pct=overall_consensus_rate_pct,
        avg_iqa_score=avg_iqa_score,
        iqa_pass_rate_pct=iqa_pass_rate_pct,
        iqa_scored_count=iqa_scored_count,
        active_doctors_count=active_docs,
        orads_distribution=orads_distribution,
        lesion_distribution=lesion_distribution,
        action_distribution=action_distribution,
        iqa_tiers=iqa_tiers,
        timeline_trend=timeline_trend,
        avg_review_seconds=avg_review_seconds,
        review_duration_count=review_duration_count,
        generated_at=datetime.now(REPORT_TIMEZONE).strftime("%d/%m/%Y %H:%M:%S"),
    )


@router.get("/api/admin/reports/doctor-productivity/export-csv")
def export_doctor_productivity_csv(
    db: Session = Depends(lay_db),
    current_user: UserModel = Depends(require_admin),
    facility_id: str | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
    status: ReportProgressFilter | None = None,
    doctor_id: str | None = None,
):
    """Export doctor productivity report as a UTF-8 with BOM CSV file for Excel."""
    stats = get_doctor_productivity_stats(
        db=db,
        current_user=current_user,
        facility_id=facility_id,
        start_date=start_date,
        end_date=end_date,
        status=status,
    )
    if doctor_id:
        stats = [s for s in stats if s.doctor_id == doctor_id]
    csv_buffer = io.StringIO(newline="")
    writer = csv.writer(csv_buffer)
    writer.writerow(
        [
            "Mã BS",
            "Họ và tên",
            "Khoa phòng",
            "Số lượt rà soát",
            "Chấp nhận AI",
            "Chỉnh sửa",
            "Từ chối",
            "Tỷ lệ đồng thuận (%)",
            "Thời gian TB (giây)",
            "Hoạt động cuối",
        ]
    )
    for s in stats:
        writer.writerow(
            [
                s.doctor_id,
                s.doctor_name,
                s.department or "",
                s.signed_count,
                s.raw_accepted_count,
                s.modified_count,
                s.rejected_count,
                "" if s.consensus_rate_pct is None else s.consensus_rate_pct,
                "" if s.avg_review_seconds is None else s.avg_review_seconds,
                s.last_active,
            ]
        )
    csv_content = "\ufeff" + csv_buffer.getvalue()
    return Response(
        content=csv_content.encode("utf-8"),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=doctor_productivity_report.csv"},
    )


@router.get("/api/admin/export-dataset")
def export_ground_truth_dataset(
    db: Session = Depends(lay_db),
    current_user: UserModel = Depends(require_admin),
):
    """Export observed review counts without inferring historical clinical approval."""
    studies = _truy_van_ca_chup_co_so_co_pham_vi(db, current_user)
    danh_sach_ban_xem_xet = _truy_van_ban_xem_xet_co_so_co_pham_vi(db, current_user)
    data_export = {
        "export_date": datetime.now(UTC).isoformat(),
        "dataset_name": "observed_reviews",
        "total_cases_cataloged": studies.count(),
        "total_verified_ground_truth": danh_sach_ban_xem_xet.filter(dieu_kien_ground_truth_chinh_thuc()).count(),
        "historical_m1_claims_status": "unverified_source_patient_ids_and_clinical_mask_approval",
    }
    return JSONResponse(
        content=data_export,
        headers={"Content-Disposition": "attachment; filename=review_summary.json"},
    )


def _settings_facility(db: Session, nguoi_dung_hien_tai: UserModel, requested_id: str | None) -> FacilityModel:
    is_global = is_global_admin(nguoi_dung_hien_tai)
    if is_global:
        if not requested_id:
            raise HTTPException(status_code=422, detail="Quản trị viên toàn hệ thống cần chọn cơ sở.")
        ma_co_so = requested_id
    else:
        if not nguoi_dung_hien_tai.facility_id:
            raise HTTPException(
                status_code=403,
                detail="Cơ sở y tế do quản trị viên gán cho tài khoản. Bạn không thể tự chọn tại đây. Vui lòng liên hệ quản trị viên toàn hệ thống để được gán cơ sở.",
            )
        if requested_id and requested_id != nguoi_dung_hien_tai.facility_id:
            raise HTTPException(status_code=403, detail="Không có quyền cấu hình cơ sở khác.")
        ma_co_so = nguoi_dung_hien_tai.facility_id
    co_so = db.get(FacilityModel, ma_co_so)
    if co_so is None or not co_so.is_active:
        raise HTTPException(status_code=404, detail="Cơ sở không tồn tại hoặc đã ngừng hoạt động.")
    return co_so


_DANH_SACH_KHOA_PHONG_MAC_DINH = [
    {"id": "dep-cdha", "name": "Khoa Chẩn đoán Hình ảnh", "code": "CDHA", "members": 0},
    {"id": "dep-spk", "name": "Khoa Sản Phụ khoa", "code": "SPK", "members": 0},
    {"id": "dep-ps", "name": "Khoa Phụ sản", "code": "PS", "members": 0},
    {"id": "dep-sa", "name": "Khoa Siêu âm", "code": "SA", "members": 0},
    {"id": "dep-kb", "name": "Khoa Khám bệnh", "code": "KB", "members": 0},
    {"id": "dep-nth", "name": "Khoa Nội tổng hợp", "code": "NTH", "members": 0},
    {"id": "dep-ngth", "name": "Khoa Ngoại tổng hợp", "code": "NGTH", "members": 0},
    {"id": "dep-ub", "name": "Khoa Ung bướu", "code": "UB", "members": 0},
    {"id": "dep-nt", "name": "Khoa Nội tiết", "code": "NT", "members": 0},
    {"id": "dep-xn", "name": "Khoa Xét nghiệm", "code": "XN", "members": 0},
    {"id": "dep-cc", "name": "Khoa Cấp cứu", "code": "CC", "members": 0},
    {"id": "dep-gmhs", "name": "Khoa Gây mê Hồi sức", "code": "GMHS", "members": 0},
    {"id": "dep-nhi", "name": "Khoa Nhi", "code": "NHI", "members": 0},
    {"id": "dep-tm", "name": "Khoa Tim mạch", "code": "TM", "members": 0},
    {"id": "dep-tn", "name": "Khoa Tiết niệu", "code": "TN", "members": 0},
    {"id": "dep-gpb", "name": "Khoa Giải phẫu bệnh", "code": "GPB", "members": 0},
    {"id": "dep-qlcl", "name": "Phòng Quản lý chất lượng", "code": "QLCL", "members": 0},
    {"id": "dep-cntt", "name": "Phòng Công nghệ thông tin", "code": "CNTT", "members": 0},
]


def _get_admin_departments_file() -> str:
    env_dir = os.environ.get("APP_DATA_DIR")
    if env_dir:
        from backend.app.config import GOC_DU_AN

        data_dir = (
            os.path.abspath(env_dir) if os.path.isabs(env_dir) else os.path.abspath(os.path.join(GOC_DU_AN, env_dir))
        )
    else:
        from backend.app.config import DATA_DIR

        data_dir = DATA_DIR
    return os.path.join(data_dir, "admin_departments.json")


def _tai_danh_sach_khoa_phong_quan_tri_vien() -> list[dict]:
    filepath = _get_admin_departments_file()
    if os.path.isfile(filepath):
        try:
            with open(filepath, encoding="utf-8") as f:
                saved = json.load(f)
                if isinstance(saved, list):
                    return saved
        except Exception:
            pass
    return [dict(d) for d in _DANH_SACH_KHOA_PHONG_MAC_DINH]


def _lock_facility_config(db: Session, facility: FacilityModel, *, require_active: bool = True) -> None:
    # Serialize changes to the facility catalog and other keys in the same JSON value.
    db.query(FacilityModel).filter_by(id=facility.id).update(
        {FacilityModel.config: FacilityModel.config},
        synchronize_session=False,
    )
    db.refresh(facility)
    if require_active and not facility.is_active:
        raise HTTPException(status_code=404, detail="Cơ sở đã ngừng hoạt động.")


def _department_keys(item: dict) -> set[str]:
    return {item[field].casefold() for field in ("id", "name", "code") if isinstance(item.get(field), str)}


def _facility_departments(db: Session, facility: FacilityModel) -> list[dict]:
    config = facility.config if isinstance(facility.config, dict) else {}
    stored = config.get("departments")
    initial = (
        _tai_danh_sach_khoa_phong_quan_tri_vien() if stored is None else (stored if isinstance(stored, list) else [])
    )
    items = [
        {**d, "facility_id": facility.id, "members": 0}
        for d in initial
        if isinstance(d, dict) and all(isinstance(d.get(field), str) and d[field] for field in ("id", "name", "code"))
    ]
    assigned = (
        db.query(UserModel.department, func.count(UserModel.id))
        .filter(
            UserModel.facility_id == facility.id,
            UserModel.department.is_not(None),
        )
        .group_by(UserModel.department)
        .all()
    )
    legacy = _tai_danh_sach_khoa_phong_quan_tri_vien() if assigned else []
    for name, members in assigned:
        if not name.strip():
            continue
        key = name.casefold()
        item = next((d for d in items if key in _department_keys(d)), None)
        if item is None:
            previous = next(
                (
                    d
                    for d in legacy
                    if isinstance(d, dict)
                    and all(isinstance(d.get(field), str) and d[field] for field in ("id", "name", "code"))
                    and key in _department_keys(d)
                ),
                None,
            )
            identifier = uuid.uuid5(uuid.NAMESPACE_URL, f"{facility.id}/{key}").hex[:12]
            item = {
                "id": previous["id"] if previous else f"dep-{identifier}",
                "name": previous["name"] if previous else name,
                "code": previous["code"] if previous else identifier.upper(),
                "facility_id": facility.id,
                "members": 0,
            }
            if any(_department_keys(d) & _department_keys(item) for d in items):
                item = {**item, "id": f"dep-{identifier}", "name": name, "code": identifier.upper()}
            items.append(item)
        item["members"] += members
    return items


def _save_facility_departments(db: Session, facility: FacilityModel, items: list[dict]) -> None:
    config = dict(facility.config) if isinstance(facility.config, dict) else {}
    config["departments"] = [{field: item[field] for field in ("id", "name", "code")} for item in items]
    facility.config = config
    try:
        db.commit()
    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=500, detail="Không thể lưu danh mục khoa.") from exc


def _resolve_department(db: Session, facility: FacilityModel | None, name: str | None) -> str | None:
    if not name:
        return None
    if facility:
        for item in _facility_departments(db, facility):
            if name.casefold() in _department_keys(item):
                return item["name"]
    raise HTTPException(status_code=422, detail="Chọn khoa hoặc phòng ban thuộc cơ sở đã chọn.")


def parse_date_boundary(date_str: str | None, is_end_of_day: bool = False) -> datetime | None:
    if not date_str:
        return None
    raw = date_str.strip()
    if not raw:
        return None
    try:
        if len(raw) == 10:  # YYYY-MM-DD
            dt = datetime.strptime(raw, "%Y-%m-%d")
            if is_end_of_day:
                return dt.replace(hour=23, minute=59, second=59, microsecond=999999)
            return dt.replace(hour=0, minute=0, second=0, microsecond=0)
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if dt.tzinfo is not None:
            dt = dt.astimezone(UTC).replace(tzinfo=None)
        return dt
    except (ValueError, TypeError):
        return None


AUDIT_ACTION_CATEGORIES: dict[str, list[str]] = {
    "auth": [
        "GOOGLE_LOGIN_SUCCESS",
        "LOGIN_SUCCESS",
        "LOGIN_FAILED",
        "LOGOUT",
        "LOGIN",
        "GOOGLE_IDENTITY_LINK_APPROVE",
    ],
    "case": [
        "CLINICAL_CASE_READ",
        "CLINICAL_CASE_SIGNOFF",
        "CLINICAL_CASE_DELETE",
        "CASE_LOCKED",
        "CASE_REASSIGNED",
        "INTAKE_SIDES_UPDATED",
        "VISIT_CREATED",
        "VISIT_PATIENT_LINKED",
        "EXAM_STARTED",
        "EXAM_WORKSPACE_OPENED",
        "EXAM_COMPLETED",
        "SIGN_PRELIM",
        "APPROVE",
        "REJECT",
        "LOCK",
        "UNLOCK",
        "CLINICAL_CASE_ACCESS_DENIED",
        "CASE_CREATED",
        "CASE_UPDATED",
        "PATIENT_CREATE",
        "PATIENT_UPDATE",
        "PATIENT_DELETE",
    ],
    "image": [
        "CLINICAL_IMAGE_READ",
        "CLINICAL_MASK_READ",
        "CLINICAL_FOLLICLE_BUNDLE_READ",
        "UPLOAD_IMAGE",
        "VALIDATE_IQA",
        "IMAGE_QUALITY_UPDATED",
        "IMAGE_IQA_WARNING_OVERRIDE",
        "IMAGE_CALIBRATE_MANUAL",
        "CALIBRATE_SPACING",
        "RUN_PREDICTION",
        "INFERENCE_RUN",
        "DOCTOR_ACCEPTED_RAW",
        "DOCTOR_MODIFIED",
        "DOCTOR_REJECTED_ALL",
        "MASK_EDIT",
        "GROUND_TRUTH_CONFIRMED",
        "CONFIRM",
        "SAVE",
        "REVIEW_SAVED",
    ],
    "report": [
        "CLINICAL_REPORT_PREVIEW",
        "CLINICAL_REPORT_EXPORT",
        "EXPORT_REPORT",
        "REPORT_EXPORTED",
    ],
}


@router.get("/api/admin/audit-events")
def get_audit_events(
    page: int = Query(1, ge=1, le=1_000_000),
    page_size: int = Query(15, ge=1, le=100),
    q: str | None = None,
    actor: str | None = None,
    action: str | None = None,
    category: str | None = None,
    result: str | None = None,
    from_date: str | None = Query(None, alias="from"),
    from_param: str | None = Query(None, alias="from_date"),
    start_date: str | None = Query(None, alias="start_date"),
    to_date: str | None = Query(None, alias="to"),
    to_param: str | None = Query(None, alias="to_date"),
    end_date: str | None = Query(None, alias="end_date"),
    limit: int | None = Query(None, ge=1, le=10_000),
    offset: int | None = Query(None, ge=0, le=10_000_000),
    current_user: UserModel = Depends(require_admin),
    db: Session = Depends(lay_db),
):
    """Return paginated audit logs conforming to frontend contract."""
    query = _truy_van_kiem_toan_co_so_co_pham_vi(db, current_user)
    if actor:
        query = query.filter(_audit_actor_matches(db, f"%{actor}%"))
    if action:
        query = query.filter(AuditLogModel.action_type == action)
    if category:
        cat_key = category.strip().lower()
        if cat_key in AUDIT_ACTION_CATEGORIES:
            query = query.filter(AuditLogModel.action_type.in_(AUDIT_ACTION_CATEGORIES[cat_key]))
        elif cat_key == "other":
            all_known = [a for acts in AUDIT_ACTION_CATEGORIES.values() for a in acts]
            query = query.filter(~AuditLogModel.action_type.in_(all_known))
    if result:
        res_key = result.strip().lower()
        failure_actions = [
            "LOGIN_FAILED",
            "CLINICAL_CASE_ACCESS_DENIED",
            "CLINICAL_API_ACCESS_DENIED",
            "ACCESS_DENIED",
            "REJECT",
        ]
        details_str = cast(AuditLogModel.details, String)
        if res_key in ("failure", "that_bai", "denied"):
            query = query.filter(
                or_(
                    AuditLogModel.action_type.in_(failure_actions),
                    details_str.ilike('%"outcome"%"DENIED"%'),
                )
            )
        elif res_key in ("success", "thanh_cong", "allowed"):
            query = query.filter(
                ~AuditLogModel.action_type.in_(failure_actions),
                ~details_str.ilike('%"outcome"%"DENIED"%'),
            )
    if q and q.strip():
        search_fmt = f"%{q.strip()}%"
        query = query.filter(
            or_(
                _audit_actor_matches(db, search_fmt),
                AuditLogModel.action_type.ilike(search_fmt),
                AuditLogModel.entity_id.ilike(search_fmt),
            )
        )

    # Date range filters (BE-10)
    effective_from = from_date or from_param or start_date
    effective_to = to_date or to_param or end_date
    from_dt = parse_date_boundary(effective_from, is_end_of_day=False)
    to_dt = parse_date_boundary(effective_to, is_end_of_day=True)
    if from_dt:
        query = query.filter(AuditLogModel.timestamp >= from_dt)
    if to_dt:
        query = query.filter(AuditLogModel.timestamp <= to_dt)

    total = query.count()
    if limit is not None:
        effective_limit = limit
        effective_offset = offset or 0
    else:
        effective_limit = page_size
        effective_offset = (page - 1) * page_size

    logs = query.order_by(desc(AuditLogModel.timestamp)).offset(effective_offset).limit(effective_limit).all()
    user_map = _build_user_map(db, logs)
    object_map = _build_object_map(db, logs)
    items = [_serialize_audit_log(log_item, user_map, object_map) for log_item in logs]
    return {"items": items, "total": total}


@router.get("/api/admin/audit-events/export")
def export_audit_events(
    q: str | None = None,
    actor: str | None = None,
    action: str | None = None,
    category: str | None = None,
    result: str | None = None,
    from_date: str | None = Query(None, alias="from"),
    from_param: str | None = Query(None, alias="from_date"),
    start_date: str | None = Query(None, alias="start_date"),
    to_date: str | None = Query(None, alias="to"),
    to_param: str | None = Query(None, alias="to_date"),
    end_date: str | None = Query(None, alias="end_date"),
    limit: int = Query(5000, ge=1, le=10_000),
    current_user: UserModel = Depends(require_admin),
    db: Session = Depends(lay_db),
):
    """Export audit events filtered by query criteria for admin compliance review (BE-11)."""
    query = _truy_van_kiem_toan_co_so_co_pham_vi(db, current_user)
    if actor:
        query = query.filter(_audit_actor_matches(db, f"%{actor}%"))
    if action:
        query = query.filter(AuditLogModel.action_type == action)
    if category:
        cat_key = category.strip().lower()
        if cat_key in AUDIT_ACTION_CATEGORIES:
            query = query.filter(AuditLogModel.action_type.in_(AUDIT_ACTION_CATEGORIES[cat_key]))
        elif cat_key == "other":
            all_known = [a for acts in AUDIT_ACTION_CATEGORIES.values() for a in acts]
            query = query.filter(~AuditLogModel.action_type.in_(all_known))
    if result:
        res_key = result.strip().lower()
        failure_actions = [
            "LOGIN_FAILED",
            "CLINICAL_CASE_ACCESS_DENIED",
            "CLINICAL_API_ACCESS_DENIED",
            "ACCESS_DENIED",
            "REJECT",
        ]
        details_str = cast(AuditLogModel.details, String)
        if res_key in ("failure", "that_bai", "denied"):
            query = query.filter(
                or_(
                    AuditLogModel.action_type.in_(failure_actions),
                    details_str.ilike('%"outcome"%"DENIED"%'),
                )
            )
        elif res_key in ("success", "thanh_cong", "allowed"):
            query = query.filter(
                ~AuditLogModel.action_type.in_(failure_actions),
                ~details_str.ilike('%"outcome"%"DENIED"%'),
            )
    if q and q.strip():
        search_fmt = f"%{q.strip()}%"
        query = query.filter(
            or_(
                _audit_actor_matches(db, search_fmt),
                AuditLogModel.action_type.ilike(search_fmt),
                AuditLogModel.entity_id.ilike(search_fmt),
            )
        )

    effective_from = from_date or from_param or start_date
    effective_to = to_date or to_param or end_date
    from_dt = parse_date_boundary(effective_from, is_end_of_day=False)
    to_dt = parse_date_boundary(effective_to, is_end_of_day=True)
    if from_dt:
        query = query.filter(AuditLogModel.timestamp >= from_dt)
    if to_dt:
        query = query.filter(AuditLogModel.timestamp <= to_dt)

    logs = query.order_by(desc(AuditLogModel.timestamp)).limit(min(limit, 10000)).all()
    user_map = _build_user_map(db, logs)
    object_map = _build_object_map(db, logs)
    items = [_serialize_audit_log(log_item, user_map, object_map) for log_item in logs]
    return {"items": items, "total": len(items)}


@router.get("/api/admin/departments")
def get_admin_departments(
    facility_id: str | None = Query(None, min_length=1, max_length=36),
    current_user: UserModel = Depends(require_admin),
    db: Session = Depends(lay_db),
):
    if is_global_admin(current_user) and facility_id is None:
        facilities = db.query(FacilityModel).filter(FacilityModel.is_active).order_by(FacilityModel.facility_code).all()
    else:
        facilities = [_settings_facility(db, current_user, facility_id)]
    return [item for facility in facilities for item in _facility_departments(db, facility)]


@router.post("/api/admin/departments")
def create_admin_department(
    dept: AdminDepartmentCreateRequest,
    facility_id: str | None = Query(None, min_length=1, max_length=36),
    current_user: UserModel = Depends(require_admin),
    db: Session = Depends(lay_db),
):
    facility = _settings_facility(db, current_user, facility_id)
    _lock_facility_config(db, facility)
    items = _facility_departments(db, facility)
    item = {
        "id": dept.id,
        "name": dept.name,
        "code": dept.code or dept.id.upper(),
        "facility_id": facility.id,
        "members": 0,
    }
    if any(_department_keys(existing) & _department_keys(item) for existing in items):
        raise HTTPException(status_code=409, detail="Mã hoặc tên khoa đã tồn tại trong cơ sở.")
    _save_facility_departments(db, facility, [*items, item])
    return {"status": "SUCCESS", "department": item}


@router.patch("/api/admin/departments/{dept_id}")
def update_admin_department(
    dept_id: str,
    dept: AdminDepartmentUpdateRequest,
    facility_id: str | None = Query(None, min_length=1, max_length=36),
    current_user: UserModel = Depends(require_admin),
    db: Session = Depends(lay_db),
):
    if dept.id and dept.id != dept_id:
        raise HTTPException(status_code=422, detail="Mã khoa trong nội dung không khớp đường dẫn.")
    facility = _settings_facility(db, current_user, facility_id)
    _lock_facility_config(db, facility)
    items = _facility_departments(db, facility)
    item = next((d for d in items if d["id"] == dept_id), None)
    if item is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy khoa trong cơ sở.")
    previous_keys = _department_keys(item)
    item.update(dept.model_dump(exclude_unset=True, exclude={"id"}))
    if any(other is not item and _department_keys(other) & _department_keys(item) for other in items):
        raise HTTPException(status_code=409, detail="Mã hoặc tên khoa đã tồn tại trong cơ sở.")
    if item["members"]:
        users = db.query(UserModel).filter_by(facility_id=facility.id).all()
        for user in users:
            if user.department and user.department.casefold() in previous_keys:
                user.department = item["name"]
    _save_facility_departments(db, facility, items)
    return {"status": "SUCCESS", "department": item}


@router.delete("/api/admin/departments/{dept_id}")
def delete_admin_department(
    dept_id: str,
    facility_id: str | None = Query(None, min_length=1, max_length=36),
    current_user: UserModel = Depends(require_admin),
    db: Session = Depends(lay_db),
):
    facility = _settings_facility(db, current_user, facility_id)
    _lock_facility_config(db, facility)
    items = _facility_departments(db, facility)
    item = next((d for d in items if d["id"] == dept_id), None)
    if item is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy khoa trong cơ sở.")
    if item["members"]:
        raise HTTPException(status_code=409, detail="Chuyển người dùng sang khoa khác trước khi xóa khoa.")
    _save_facility_departments(db, facility, [other for other in items if other is not item])
    return {"status": "SUCCESS"}


def _tom_tat_ra_soat_ai(db: Session, study_ids: list[str]):
    summaries: dict[str, Counter[str]] = defaultdict(Counter)
    details: dict[str, list[dict]] = defaultdict(list)
    if not study_ids:
        return summaries, details

    latest_prediction = (
        db.query(PredictionModel.id)
        .filter(PredictionModel.image_id == ImageModel.id)
        .order_by(PredictionModel.created_at.desc().nulls_last(), PredictionModel.id.desc())
        .limit(1)
        .correlate(ImageModel)
        .scalar_subquery()
    )
    latest_review = (
        db.query(ReviewModel.id)
        .filter(ReviewModel.image_id == ImageModel.id)
        .order_by(ReviewModel.created_at.desc().nulls_last(), ReviewModel.id.desc())
        .limit(1)
        .correlate(ImageModel)
        .scalar_subquery()
    )
    rows = (
        db.query(
            ImageModel.study_id,
            ImageModel.laterality,
            PredictionModel.id,
            ReviewModel.prediction_id,
            ReviewModel.doctor_action,
            ReviewModel.hitl_feedback["review_status"].as_string(),
            ReviewModel.hitl_feedback["disposition"].as_string(),
        )
        .select_from(ImageModel)
        .join(PredictionModel, PredictionModel.id == latest_prediction)
        .outerjoin(ReviewModel, ReviewModel.id == latest_review)
        .filter(ImageModel.study_id.in_(study_ids))
        .order_by(ImageModel.study_id, ImageModel.laterality, ImageModel.id)
        .all()
    )
    for study_id, laterality, prediction_id, reviewed_prediction_id, action, review_status, disposition in rows:
        decision = "PENDING"
        if reviewed_prediction_id == prediction_id and review_status in (None, "COMPLETED"):
            if disposition == "EXCLUDED":
                decision = "EXCLUDED"
            elif action in ("ACCEPTED_RAW", "MODIFIED", "REJECTED_ALL"):
                decision = action
        summaries[study_id][decision] += 1
        details[study_id].append({"laterality": laterality, "decision": decision})
    return summaries, details


@router.get("/api/admin/cases")
def get_admin_cases(
    q: str | None = None,
    search: str | None = None,
    status: LegacyCaseStatus | ExamStatus | None = None,
    exam_status: ExamStatus | Literal["ALL"] | None = None,
    include_ai_details: bool = False,
    date: str | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    limit: int | None = Query(None, ge=1, le=100),
    offset: int | None = Query(None, ge=0),
    db: Session = Depends(lay_db),
    current_user: UserModel = Depends(require_admin),
):
    """Return a minimal operational summary without patient or image metadata."""
    search_query = q or search
    query = _truy_van_ca_chup_co_so_co_pham_vi(db, current_user)
    if search_query:
        term = f"%{search_query.strip()}%"
        query = query.filter(StudyModel.visit_no.ilike(term))
    if status and status != "ALL":
        column = StudyModel.exam_status if status in tuple(ExamStatus) else StudyModel.report_status
        query = query.filter(column == status)
    if exam_status and exam_status != "ALL":
        query = query.filter(StudyModel.exam_status == exam_status)
    if date:
        query = query.filter(StudyModel.study_date.startswith(date))

    total = query.count()
    if limit is not None or offset is not None:
        effective_limit = limit if limit is not None else page_size
        effective_offset = offset if offset is not None else 0
    else:
        effective_limit = page_size
        effective_offset = (page - 1) * page_size

    studies = query.order_by(desc(StudyModel.created_at)).offset(effective_offset).limit(effective_limit).all()
    ai_review_summaries, ai_review_details = _tom_tat_ra_soat_ai(db, [study.id for study in studies])
    assignee_ids = {study.assignee_id for study in studies if study.assignee_id}
    physician_names = {}
    if assignee_ids:
        users = (
            db.query(UserModel.id, UserModel.full_name, UserModel.email)
            .filter(UserModel.id.in_(assignee_ids))
            .all()
        )
        physician_names = {u[0]: (u[1] or u[2] or u[0]) for u in users}
    return {
        "items": [
            {
                "study_id": study.id,
                "visit_no": study.visit_no,
                "assigned_physician_name": physician_names.get(study.assignee_id) if study.assignee_id else None,
                "status": study.report_status,
                "exam_status": study.exam_status,
                "ai_review_summary": ai_review_summaries.get(study.id, {}),
                **({"ai_review_details": ai_review_details.get(study.id, [])} if include_ai_details else {}),
                "department": None,
                "created_at": study.created_at.isoformat() if study.created_at else None,
                "version": study.review_revision,
            }
            for study in studies
        ],
        "total": total,
    }


ANH_XA_VAI_TRO_CHUAN_TAC = {
    "DOCTOR": "DOCTOR",
    "ADMIN": "ADMIN",
}


def canonicalize_user_role(role_val: str | None) -> str:
    if not role_val:
        return "DOCTOR"
    raw_str = str(role_val).strip().upper()
    canonical_role = ANH_XA_VAI_TRO_CHUAN_TAC.get(raw_str)
    if canonical_role is None:
        raise HTTPException(status_code=422, detail="Vai trò phải là DOCTOR hoặc ADMIN.")
    return canonical_role


@router.post("/api/admin/users", response_model=AdminCreateUserResponse)
def create_admin_user(
    user_data: AdminCreateUserRequest,
    current_user: UserModel = Depends(require_admin),
    db: Session = Depends(lay_db),
):
    is_global = is_global_admin(current_user)
    approval_id = user_data.pending_google_link_id
    if approval_id and not is_global:
        raise HTTPException(status_code=403, detail="Chỉ quản trị viên toàn cục được duyệt yêu cầu chưa được cấp tài khoản.")
    if approval_id and not user_data.department:
        raise HTTPException(status_code=422, detail="Cần chỉ định khoa hoặc phòng ban trước khi duyệt yêu cầu.")
    if not is_global and not current_user.facility_id:
        raise HTTPException(
            status_code=403,
            detail="Cơ sở y tế do quản trị viên gán cho tài khoản. Bạn không thể tự chọn tại đây. Vui lòng liên hệ quản trị viên toàn hệ thống để được gán cơ sở.",
        )
    user_fac_id = getattr(user_data, "facility_id", None)
    if not is_global and user_fac_id and user_fac_id != current_user.facility_id:
        raise HTTPException(status_code=403, detail="Không có quyền tạo tài khoản cho cơ sở khác.")
    assigned_facility_id = user_fac_id if is_global else current_user.facility_id
    if not assigned_facility_id:
        raise HTTPException(status_code=422, detail="Cần chỉ định cơ sở y tế cho tài khoản mới.")
    email = user_data.email.casefold()
    nguoi_dung = db.query(UserModel).filter(func.lower(UserModel.email) == email).with_for_update().first()
    pending_provision = None
    if nguoi_dung is not None:
        if is_global and not nguoi_dung.is_active and nguoi_dung.facility_id is None and not nguoi_dung.role_grants:
            pending_provision = db.query(PendingGoogleIdentityLinkModel).filter_by(
                user_id=nguoi_dung.id, status="UNPROVISIONED",
            ).first()
        if pending_provision is None:
            raise HTTPException(status_code=409, detail="Địa chỉ email đã được cấp cho một tài khoản.")
    if approval_id and (pending_provision is None or pending_provision.id != approval_id):
        raise HTTPException(status_code=409, detail="Yêu cầu không còn chờ cấp tài khoản hoặc không khớp email.")

    co_so = db.get(FacilityModel, assigned_facility_id)
    if co_so is None or not co_so.is_active:
        raise HTTPException(status_code=422, detail="Cơ sở y tế không tồn tại hoặc đã ngừng hoạt động.")

    _lock_facility_config(db, co_so)
    department = _resolve_department(db, co_so, user_data.department)

    try:
        if pending_provision is not None and not approval_id:
            if db.query(PendingGoogleIdentityLinkModel).filter_by(
                id=pending_provision.id, status="UNPROVISIONED",
            ).update({PendingGoogleIdentityLinkModel.trang_thai: "PENDING"}, synchronize_session=False) != 1:
                raise HTTPException(status_code=409, detail="Yêu cầu đã được cấp tài khoản.")
        elif nguoi_dung is None:
            nguoi_dung = UserModel(id=str(uuid.uuid4()), email=email, email_verified=False)
            db.add(nguoi_dung)
        nguoi_dung.full_name = user_data.full_name
        nguoi_dung.department = department
        nguoi_dung.facility_id = assigned_facility_id
        nguoi_dung.is_active = True
        db.flush()
        db.add(UserRoleGrantModel(user_id=nguoi_dung.id, role="DOCTOR"))
        db.add(
            AuditLogModel(
                entity_name="user",
                entity_id=nguoi_dung.id,
                action_type="ADMIN_USER_CREATE",
                actor_id=current_user.id,
                details={"email": email, "role_grants": ["DOCTOR"], "facility_id": assigned_facility_id},
                timestamp=datetime.now(UTC),
            )
        )
        if approval_id:
            _apply_google_link_approval(db, pending_provision, nguoi_dung, current_user, expected_status="UNPROVISIONED")
        db.commit()
    except HTTPException:
        db.rollback()
        raise
    except IntegrityError as exc:
        db.rollback()
        if approval_id:
            raise HTTPException(status_code=409, detail="Không thể cấp tài khoản và duyệt liên kết Google.") from exc
        raise HTTPException(status_code=409, detail="Địa chỉ email đã được cấp cho một tài khoản.") from exc
    return {
        "status": "SUCCESS",
        "user_id": nguoi_dung.id,
        "email": nguoi_dung.email,
        "roles": ["DOCTOR"],
    }


@router.get("/api/admin/google/links")
def list_pending_google_links(
    current_user: UserModel = Depends(require_admin),
    db: Session = Depends(lay_db),
):
    query = (
        db.query(PendingGoogleIdentityLinkModel, UserModel)
        .join(UserModel, PendingGoogleIdentityLinkModel.user_id == UserModel.id)
        .filter(PendingGoogleIdentityLinkModel.status.in_(("PENDING", "UNPROVISIONED")))
        .order_by(PendingGoogleIdentityLinkModel.created_at.asc())
    )
    if not is_global_admin(current_user):
        query = query.filter(
            PendingGoogleIdentityLinkModel.status == "PENDING",
            UserModel.facility_id == current_user.facility_id,
            ~UserModel.is_global_admin,
        )
    return [
        {
            "id": pending.id,
            "user_id": user.id,
            "full_name": user.full_name if pending.status == "PENDING" else None,
            "email": pending.email,
            "created_at": pending.created_at,
            "requires_provisioning": pending.status == "UNPROVISIONED",
        }
        for pending, user in query.all()
    ]


@router.post("/api/admin/google/links/{link_id}/approve")
def approve_google_identity_link(
    link_id: str,
    payload: AdminApproveGoogleLinkRequest,
    current_user: UserModel = Depends(require_admin),
    db: Session = Depends(lay_db),
):
    pending = db.get(PendingGoogleIdentityLinkModel, link_id)
    if pending is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy yêu cầu liên kết.")
    if pending.user_id != payload.user_id:
        raise HTTPException(status_code=409, detail="Yêu cầu chỉ được liên kết với tài khoản đã xác định.")

    nguoi_dung = db.get(UserModel, pending.user_id)
    if nguoi_dung is None or (
        not is_global_admin(current_user)
        and (pending.status == "UNPROVISIONED" or is_global_admin(nguoi_dung)
             or nguoi_dung.facility_id != current_user.facility_id)
    ):
        raise HTTPException(status_code=404, detail="Không tìm thấy yêu cầu liên kết.")
    if pending.status == "UNPROVISIONED":
        raise HTTPException(status_code=409, detail="Cần cấp tài khoản trước khi duyệt yêu cầu.")
    if pending.status != "PENDING":
        raise HTTPException(status_code=409, detail="Yêu cầu liên kết đã được xử lý.")
    if not nguoi_dung.is_active:
        raise HTTPException(status_code=409, detail="Tài khoản được yêu cầu không còn hoạt động.")
    try:
        _apply_google_link_approval(db, pending, nguoi_dung, current_user, expected_status="PENDING")
        db.commit()
    except HTTPException:
        db.rollback()
        raise
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Google identity đã được liên kết với tài khoản khác.") from exc
    return {"status": "SUCCESS", "link_id": pending.id, "user_id": nguoi_dung.id}


def _apply_google_link_approval(
    db: Session,
    pending: PendingGoogleIdentityLinkModel,
    nguoi_dung: UserModel,
    current_user: UserModel,
    *,
    expected_status: str,
) -> None:
    if (nguoi_dung.email or "").casefold() != pending.email.casefold():
        raise HTTPException(status_code=409, detail="Email yêu cầu không khớp tài khoản đã cấp.")
    if nguoi_dung.google_subject and nguoi_dung.google_subject != pending.google_subject:
        raise HTTPException(status_code=409, detail="Tài khoản đã liên kết với một Google identity khác.")
    subject_owner = (
        db.query(UserModel.id)
        .filter(UserModel.google_subject == pending.google_subject, UserModel.id != nguoi_dung.id)
        .first()
    )
    if subject_owner:
        raise HTTPException(status_code=409, detail="Google identity đã được liên kết với tài khoản khác.")

    reviewed_at = datetime.now(UTC)
    updated_user = db.query(UserModel).filter(
        UserModel.id == nguoi_dung.id,
        UserModel.is_active.is_(True),
        func.lower(UserModel.email) == pending.email.casefold(),
        or_(UserModel.google_subject.is_(None), UserModel.google_subject == pending.google_subject),
    ).update({
        UserModel.dinh_danh_google_subject: pending.google_subject,
        UserModel.email_da_xac_thuc: True,
    }, synchronize_session=False)
    updated_link = db.query(PendingGoogleIdentityLinkModel).filter_by(
        id=pending.id, status=expected_status,
    ).update({
        PendingGoogleIdentityLinkModel.trang_thai: "APPROVED",
        PendingGoogleIdentityLinkModel.duyet_luc: reviewed_at,
        PendingGoogleIdentityLinkModel.nguoi_duyet_id: current_user.id,
    }, synchronize_session=False)
    if updated_user != 1 or updated_link != 1:
        raise HTTPException(status_code=409, detail="Tài khoản hoặc yêu cầu đã thay đổi. Hãy làm mới danh sách.")
    db.add(AuditLogModel(
        entity_name="google_identity_link",
        entity_id=pending.id,
        action_type="GOOGLE_IDENTITY_LINK_APPROVE",
        actor_id=current_user.id,
        details={"target_user_id": nguoi_dung.id, "provider": "google"},
        timestamp=reviewed_at,
    ))


@router.patch("/api/admin/users/{user_id}")
def update_admin_user(
    user_id: str,
    payload: AdminUpdateUserRequest,
    current_user: UserModel = Depends(require_admin),
    db: Session = Depends(lay_db),
):
    """Update user account attributes."""
    is_global = is_global_admin(current_user)
    nguoi_dung = db.query(UserModel).filter(UserModel.id == user_id).first()
    if not nguoi_dung:
        raise HTTPException(status_code=404, detail="Không tìm thấy người dùng.")
    if not is_global and (is_global_admin(nguoi_dung) or nguoi_dung.facility_id != current_user.facility_id):
        raise HTTPException(status_code=404, detail="Không tìm thấy người dùng.")
    payload_data = payload.model_dump(exclude_unset=True)
    if "role" in payload_data:
        requested_role = canonicalize_user_role(payload_data["role"])
        if nguoi_dung.id == current_user.id and co_vai_tro(nguoi_dung, "ADMIN") and requested_role != "ADMIN":
            raise HTTPException(status_code=400, detail="Không thể tự hạ cấp tài khoản của chính mình.")
    if "role" in payload_data or ("facility_id" in payload_data and not is_global):
        raise HTTPException(
            status_code=501,
            detail="Thay đổi vai trò chưa được hỗ trợ; chỉ quản trị viên toàn cục được đổi cơ sở.",
        )
    updated_fields = {}
    if "department" in payload_data or "facility_id" in payload_data:
        source_id = nguoi_dung.facility_id
        target_id = payload_data.get("facility_id", source_id)
        target = db.get(FacilityModel, target_id) if target_id else None
        facilities = (
            db.query(FacilityModel)
            .filter(FacilityModel.id.in_({value for value in (source_id, target_id) if value}))
            .order_by(FacilityModel.id)
            .all()
        )
        for facility in facilities:
            _lock_facility_config(db, facility, require_active=False)
        db.refresh(nguoi_dung)
        if nguoi_dung.facility_id != source_id:
            raise HTTPException(status_code=409, detail="Cơ sở của người dùng đã thay đổi. Hãy tải lại.")
        new_department = payload_data.get("department")
        if "department" not in payload_data and target_id == source_id:
            new_department = nguoi_dung.department if target and target.is_active else None
        department = _resolve_department(db, target if target and target.is_active else None, new_department)
        if nguoi_dung.department != department:
            nguoi_dung.department = department
            updated_fields["department"] = department
    if "facility_id" in payload_data:
        target_is_global = is_global_admin(nguoi_dung)
        destination = db.get(FacilityModel, payload_data["facility_id"]) if payload_data["facility_id"] else None
        clear_workplace = target_is_global and payload_data["facility_id"] is None
        if not clear_workplace and (not destination or not destination.is_active):
            raise HTTPException(status_code=422, detail="Chọn một cơ sở đang hoạt động.")
        destination_id = destination.id if destination else None
        if nguoi_dung.facility_id != destination_id:
            open_assignment = db.query(StudyModel.id).filter(
                StudyModel.assignee_id == nguoi_dung.id,
                StudyModel.exam_status != "COMPLETED",
                StudyModel.facility_id.is_distinct_from(destination_id),
            ).first()
            if open_assignment:
                raise HTTPException(
                    status_code=409,
                    detail="Hãy chuyển phân công các ca chưa hoàn tất trước khi đổi cơ sở của bác sĩ.",
                )
            nguoi_dung.facility_id = destination_id
            try:
                db.flush()
            except IntegrityError as exc:
                if "Clinical integrity: users.linked_scope" not in str(exc.orig):
                    raise
                db.rollback()
                raise HTTPException(
                    status_code=409,
                    detail="Tài khoản còn liên kết với hồ sơ tại cơ sở cũ. Cần đối soát trước khi chuyển cơ sở.",
                ) from exc
            if not target_is_global:
                nguoi_dung.token_version = (nguoi_dung.token_version or 1) + 1
            updated_fields["facility_id"] = destination_id
    if "full_name" in payload_data:
        nguoi_dung.full_name = payload_data["full_name"]
        updated_fields["full_name"] = payload_data["full_name"]
    if "is_active" in payload_data:
        val = payload_data["is_active"]
        new_active: bool
        if isinstance(val, bool):
            new_active = val
        elif type(val) is int and val in (0, 1):
            new_active = bool(val)
        elif isinstance(val, str):
            norm = val.strip().lower()
            if norm in ("true", "1", "yes", "on", "active"):
                new_active = True
            elif norm in ("false", "0", "no", "off", "inactive"):
                new_active = False
            else:
                raise HTTPException(
                    status_code=422,
                    detail="Giá trị is_active không hợp lệ. Phải là kiểu boolean (true/false).",
                )
        else:
            raise HTTPException(
                status_code=422,
                detail="Giá trị is_active không hợp lệ. Phải là kiểu boolean (true/false).",
            )

        if nguoi_dung.id == current_user.id and not new_active:
            raise HTTPException(status_code=400, detail="Không thể tự khóa tài khoản của chính mình.")
        if new_active and (nguoi_dung.email or "").strip() and not nguoi_dung.email_verified:
            raise HTTPException(
                status_code=409,
                detail="Không thể kích hoạt tài khoản trước khi email được xác thực.",
            )
        if nguoi_dung.is_global_admin and not new_active:
            remaining = (
                db.query(UserModel)
                .filter(
                    UserModel.is_global_admin,
                    UserModel.id != nguoi_dung.id,
                    UserModel.is_active.is_(True),
                )
                .count()
            )
            if remaining == 0:
                raise HTTPException(status_code=400, detail="Không thể khóa quản trị viên hệ thống duy nhất.")
        if nguoi_dung.is_active and not new_active:
            nguoi_dung.token_version = (nguoi_dung.token_version or 1) + 1
        nguoi_dung.is_active = new_active
        updated_fields["is_active"] = nguoi_dung.is_active

    db.add(
        AuditLogModel(
            entity_name="user",
            entity_id=nguoi_dung.id,
            action_type="ADMIN_USER_UPDATE",
            actor_id=current_user.id,
            details=updated_fields,
            timestamp=datetime.now(UTC),
        )
    )
    db.commit()
    return {"status": "SUCCESS", "user_id": nguoi_dung.id}


@router.delete("/api/admin/users/{user_id}")
def delete_admin_user(
    user_id: str,
    current_user: UserModel = Depends(require_admin),
    db: Session = Depends(lay_db),
):
    """Delete a user account administratively."""
    is_global = is_global_admin(current_user)
    nguoi_dung = db.query(UserModel).filter(UserModel.id == user_id).first()
    if not nguoi_dung:
        raise HTTPException(status_code=404, detail="Không tìm thấy người dùng.")
    if not is_global and (is_global_admin(nguoi_dung) or nguoi_dung.facility_id != current_user.facility_id):
        raise HTTPException(status_code=404, detail="Không tìm thấy người dùng.")
    if nguoi_dung.id == current_user.id:
        raise HTTPException(status_code=400, detail="Không thể tự xóa tài khoản của chính mình.")
    if nguoi_dung.is_global_admin:
        remaining = db.query(UserModel).filter(UserModel.is_global_admin, UserModel.id != nguoi_dung.id).count()
        if remaining == 0:
            raise HTTPException(status_code=400, detail="Không thể xóa quản trị viên hệ thống duy nhất.")
    # Create/update are audited; a deletion must be too. Same transaction, so a refused delete leaves no row.
    db.add(
        AuditLogModel(
            entity_name="user",
            entity_id=nguoi_dung.id,
            action_type="ADMIN_USER_DELETE",
            actor_id=current_user.id,
            details={"email": nguoi_dung.email, "facility_id": nguoi_dung.facility_id},
            timestamp=datetime.now(UTC),
        )
    )
    db.delete(nguoi_dung)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Không thể xóa tài khoản còn được tham chiếu bởi dữ liệu hệ thống.",
        ) from exc
    return {"status": "SUCCESS", "message": "Đã xóa tài khoản."}
