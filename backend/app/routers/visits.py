"""Compatibility routes for clinical visits and facility management."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta, timezone
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from sqlalchemy import func, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.routers.cases import create_study, lock_case
from backend.app.security import get_current_user, require_admin, require_case_reader, require_clinical
from backend.core.study_domains import ExamStatus
from backend.db.database import (
    AuditLogModel,
    FacilityModel,
    ImageModel,
    StudyModel,
    UserModel,
    lay_db,
)
from backend.schemas.schemas import (
    CreateCaseRequest,
    FacilityCreateRequest,
    FacilityResponse,
    VisitCreateRequest,
    VisitListResponse,
    VisitResponse,
    VisitStudySummary,
)
from backend.services.case_lease_service import co_quyen_giu_ca_benh_dang_hoat_dong, khoa_ca_benh_de_ghi
from backend.services.correction_access import (
    require_case_edit_access,
    require_clinical_facility_access,
    require_clinical_facility_scope,
    scope_clinical_cases,
    yeu_cau_truy_cap_doc_ca_benh,
)
from backend.services.facility_service import is_global_admin
from backend.services.patient_identity import BenhNhanChuaDangKy, ma_hien_thi_benh_nhan, tim_benh_nhan_theo_ma_nguon

router = APIRouter(tags=["Visits & Multi-Facility Management"])


_VISIT_TIMEZONE = timezone(timedelta(hours=7))


def _dinh_dang_phan_hoi_luot_kham(study: StudyModel, db: Session) -> VisitResponse:
    is_locked = study.report_status == "LOCKED"
    legacy_status = "LOCKED" if is_locked else "COMPLETED" if study.exam_status == ExamStatus.COMPLETED else "ACTIVE"
    created_at = study.created_at
    return VisitResponse(
        id=study.id,
        visit_code=study.visit_no,
        visit_no=study.visit_no,
        facility_id=study.facility_id,
        patient_id=ma_hien_thi_benh_nhan(study.patient, ma_co_so=study.facility_id),
        patient_linked=bool(study.patient_id),
        status=legacy_status,
        exam_status=study.exam_status,
        is_locked=is_locked,
        created_at=created_at,
        updated_at=study.visit_updated_at or created_at,
        studies=[
            VisitStudySummary(
                id=study.id,
                study_date=study.study_date,
                status=study.status,
                exam_status=study.exam_status,
                ovary_side=study.ovary_side,
                images_count=db.query(ImageModel).filter_by(study_id=study.id).count(),
            )
        ],
    )


def _study_by_visit_code(db: Session, code: str) -> StudyModel:
    study = db.query(StudyModel).filter(StudyModel.visit_no == code).first()
    if study is None:
        raise HTTPException(status_code=404, detail="Lượt khám không tồn tại.")
    return study


@router.post("/api/v1/visits", response_model=VisitResponse, status_code=201)
@router.post("/visits", response_model=VisitResponse, status_code=201)
def create_visit(
    req: VisitCreateRequest,
    db: Session = Depends(lay_db),
    current_user: UserModel = Depends(require_clinical),
    idempotency_key: Annotated[uuid.UUID | None, Header(alias="Idempotency-Key")] = None,
):
    facility_id = require_clinical_facility_scope(current_user)
    if req.facility_id and req.facility_id != facility_id:
        raise HTTPException(status_code=403, detail="Không thể tạo lượt khám ngoài cơ sở của bạn.")
    if req.status not in ("ACTIVE", ExamStatus.WAITING):
        raise HTTPException(status_code=422, detail="Dùng thao tác khóa hoặc hoàn tất ca để thay đổi trạng thái.")

    source_pid = req.patient_id.strip() if req.patient_id is not None else None
    if req.patient_id is not None and (not source_pid or len(source_pid) > 64):
        raise HTTPException(status_code=422, detail="Mã bệnh nhân phải có từ 1 đến 64 ký tự.")

    if not req.study_id:
        created = create_study(
            CreateCaseRequest(facility_id=facility_id, study_date=datetime.now(_VISIT_TIMEZONE).date().isoformat()),
            idempotency_key or uuid.uuid4(),
            current_user,
            db,
            visit_api=True,
            visit_source_pid=source_pid,
        )
        return _dinh_dang_phan_hoi_luot_kham(db.get(StudyModel, created["study_id"]), db)

    study = db.get(StudyModel, req.study_id)
    if study is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy ca khám để liên kết lượt khám.")
    require_case_edit_access(db, current_user, study)
    khoa_ca_benh_de_ghi(db, study.id)
    db.refresh(study)
    require_case_edit_access(db, current_user, study)
    if req.expected_revision is not None and (study.review_revision or 0) != req.expected_revision:
        db.rollback()
        raise HTTPException(status_code=409, detail="Ca khám đã thay đổi. Tải lại trước khi liên kết bệnh nhân.")

    benh_nhan = None
    if source_pid:
        try:
            benh_nhan = tim_benh_nhan_theo_ma_nguon(db, source_pid, ma_co_so=facility_id)
        except BenhNhanChuaDangKy as exc:
            db.rollback()
            raise HTTPException(
                status_code=422, detail="Bệnh nhân chưa có trong danh sách của cơ sở. Tiếp nhận hồ sơ trước."
            ) from exc
        except ValueError as exc:
            db.rollback()
            raise HTTPException(status_code=422, detail="Mã bệnh nhân nguồn không hợp lệ.") from exc
    if benh_nhan is not None and study.patient_id:
        if study.patient_id != benh_nhan.id:
            raise HTTPException(status_code=422, detail="Mã bệnh nhân không khớp với ca khám.")
    elif benh_nhan is not None:
        if co_quyen_giu_ca_benh_dang_hoat_dong(db, study.id):
            db.rollback()
            raise HTTPException(status_code=423, detail="Ca khám đang được chỉnh sửa ở phiên khác.")
        try:
            study.patient = benh_nhan
            # Identity change: advance the revision so open clients refresh instead of writing stale state.
            study.review_revision = (study.review_revision or 0) + 1
            study.visit_updated_at = datetime.now(UTC)
            db.add(
                AuditLogModel(
                    entity_name="study",
                    entity_id=study.id,
                    action_type="VISIT_PATIENT_LINKED",
                    actor_id=current_user.id,
                    details={
                        "visit_code": study.visit_no,
                        "facility_id": facility_id,
                        "review_revision": study.review_revision,
                    },
                )
            )
            db.commit()
        except ValueError as exc:
            db.rollback()
            raise HTTPException(status_code=422, detail="Mã bệnh nhân nguồn không hợp lệ.") from exc
    return _dinh_dang_phan_hoi_luot_kham(study, db)


@router.get("/api/v1/visits", response_model=VisitListResponse)
@router.get("/visits", response_model=VisitListResponse)
def list_visits(
    status: ExamStatus | Literal["ACTIVE", "LOCKED"] | None = None,
    search: str | None = Query(None, description="Search visit_code"),
    facility_id: str | None = Query(None, description="Filter by facility"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(lay_db),
    current_user: UserModel = Depends(require_case_reader),
):
    """List clinical encounters scoped to user's facility with search and pagination."""
    query = scope_clinical_cases(db.query(StudyModel), current_user)
    if facility_id:
        require_clinical_facility_access(current_user, facility_id)
        query = query.filter(StudyModel.facility_id == facility_id)

    if status == "LOCKED":
        query = query.filter(StudyModel.report_status == "LOCKED")
    elif status == "ACTIVE":
        query = query.filter(StudyModel.exam_status != ExamStatus.COMPLETED, StudyModel.report_status != "LOCKED")
    elif status:
        query = query.filter(StudyModel.exam_status == status)

    if search and (term := search.strip()):
        query = query.filter(StudyModel.visit_no.icontains(term, autoescape=True))

    total = query.count()
    danh_sach_luot_kham = (
        query.order_by(StudyModel.created_at.desc(), StudyModel.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )

    items = [_dinh_dang_phan_hoi_luot_kham(v, db) for v in danh_sach_luot_kham]
    return VisitListResponse(items=items, total=total, page=page, page_size=page_size)


@router.get("/api/v1/visits/{visit_code}", response_model=VisitResponse)
@router.get("/visits/{visit_code}", response_model=VisitResponse)
def get_visit_by_code(
    visit_code: str,
    db: Session = Depends(lay_db),
    current_user: UserModel = Depends(require_case_reader),
):
    """Retrieve visit details and linked studies, enforcing tenant boundaries."""
    study = _study_by_visit_code(db, visit_code)
    yeu_cau_truy_cap_doc_ca_benh(db, current_user, study)
    return _dinh_dang_phan_hoi_luot_kham(study, db)


@router.post("/api/v1/visits/{visit_code}/lock", response_model=VisitResponse)
@router.post("/visits/{visit_code}/lock", response_model=VisitResponse)
def lock_visit(
    visit_code: str,
    db: Session = Depends(lay_db),
    current_user: UserModel = Depends(require_clinical),
):
    """Lock visit to prevent subsequent modifications or reassignment."""
    study = _study_by_visit_code(db, visit_code)
    require_clinical_facility_access(current_user, study.facility_id)
    lock_case(study.id, current_user=current_user, db=db)
    return _dinh_dang_phan_hoi_luot_kham(study, db)


# --- Multi-facility Endpoints (Block 9) ---


def _phan_hoi_co_so(facility: FacilityModel) -> FacilityResponse:
    config = facility.config if isinstance(facility.config, dict) else {}
    directory = config.get("directory")
    directory = directory if isinstance(directory, dict) else {}
    facility_type = directory.get("facility_type")
    address = directory.get("address")
    phone = directory.get("phone")
    return FacilityResponse(
        id=facility.id,
        facility_code=facility.facility_code,
        name=facility.name,
        facility_type=facility_type if isinstance(facility_type, str) else None,
        address=address if isinstance(address, str) else None,
        phone=phone if isinstance(phone, str) else None,
        is_active=facility.is_active,
        created_at=facility.created_at,
    )


@router.post(
    "/api/v1/facilities",
    response_model=FacilityResponse,
    response_model_exclude_none=True,
    status_code=201,
)
def create_facility(
    req: FacilityCreateRequest,
    db: Session = Depends(lay_db),
    current_user: UserModel = Depends(require_admin),
):
    """Create a new healthcare facility tenant (System Administrator only)."""
    if not is_global_admin(current_user):
        raise HTTPException(status_code=403, detail="Thao tác này chỉ dành cho quản trị viên toàn hệ thống.")

    matching_code = db.query(FacilityModel).filter(FacilityModel.facility_code == req.facility_code)
    duplicate_message = f"Mã cơ sở '{req.facility_code}' đã tồn tại."
    if matching_code.first():
        raise HTTPException(status_code=409, detail=duplicate_message)

    now = datetime.now(UTC)
    co_so = FacilityModel(
        id=str(uuid.uuid4()),
        facility_code=req.facility_code,
        name=req.name,
        is_active=True,
        config=req.config,
        created_at=now,
    )
    db.add(co_so)

    audit = AuditLogModel(
        entity_name="Facility",
        entity_id=co_so.id,
        action_type="FACILITY_CREATED",
        actor_id=current_user.id,
        details={"facility_code": co_so.facility_code, "name": co_so.name},
        timestamp=now,
    )
    db.add(audit)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if matching_code.first():
            raise HTTPException(status_code=409, detail=duplicate_message) from exc
        raise
    db.refresh(co_so)
    return _phan_hoi_co_so(co_so)


@router.get(
    "/api/v1/facilities",
    response_model=list[FacilityResponse],
    response_model_exclude_none=True,
)
def list_facilities(
    db: Session = Depends(lay_db),
    current_user: UserModel = Depends(get_current_user),
):
    """List all registered facilities."""
    danh_sach_co_so = (
        db.query(FacilityModel).filter(FacilityModel.is_active).order_by(FacilityModel.facility_code).all()
    )
    return [_phan_hoi_co_so(facility) for facility in danh_sach_co_so]


# Backward compatibility aliases
danh_sach_luot_kham = list_visits
