"""Encounter and Facility Management Router (Block 7 & Block 9).

Provides first-class Visit management with high-entropy visit_code (VIS-YYYYMMDD-XXXXXXXX),
tenant isolation across facilities, atomic locking, and comprehensive audit trails.
"""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session, joinedload

from backend.app.security import get_current_user, require_admin, require_clinical
from backend.core.patient_identity import (
    chuan_hoa_ma_benh_nhan_nguon,
    ma_bam_ma_benh_nhan,
    bi_mat_pid_benh_nhan,
)
from backend.db.database import (
    AuditLogModel,
    FacilityModel,
    ImageModel,
    StudyModel,
    UserModel,
    VisitModel,
    sinh_ma_luot_kham,
    lay_db,
)
from backend.schemas.schemas import (
    FacilityCreateRequest,
    FacilityResponse,
    VisitCreateRequest,
    VisitListResponse,
    VisitResponse,
    VisitStudySummary,
)
from backend.services.correction_access import (
    yeu_cau_truy_cap_doc_ca_benh,
    require_clinical_facility_access,
    require_clinical_facility_scope,
)
from backend.services.patient_identity import get_or_create_patient, ma_hien_thi_benh_nhan

logger = logging.getLogger("workstation.visits")

router = APIRouter(tags=["Visits & Multi-Facility Management"])


def _dinh_dang_phan_hoi_luot_kham(visit: VisitModel, db: Session) -> VisitResponse:
    studies = (
        db.query(StudyModel)
        .filter(StudyModel.visit_id == visit.id)
        .order_by(StudyModel.created_at.desc())
        .all()
    )
    study_summaries = []
    for s in studies:
        img_count = db.query(ImageModel).filter(ImageModel.study_id == s.id).count()
        study_summaries.append(
            VisitStudySummary(
                id=s.id,
                study_date=s.study_date or "",
                status=s.status,
                ovary_side=s.ovary_side,
                images_count=img_count,
            )
        )

    patient_pid = ma_hien_thi_benh_nhan(visit.patient, ma_co_so=visit.facility_id)

    return VisitResponse(
        id=visit.id,
        visit_code=visit.visit_code,
        facility_id=visit.facility_id,
        patient_id=patient_pid,
        patient_linked=bool(visit.patient_id),
        status=visit.status,
        is_locked=visit.is_locked,
        created_at=visit.created_at,
        updated_at=visit.updated_at or visit.created_at,
        studies=study_summaries,
    )


def _visit_has_inaccessible_study(db: Session, ma_luot_kham: str, user: UserModel) -> bool:
    return (
        db.query(StudyModel.id)
        .filter(
            StudyModel.visit_id == ma_luot_kham,
            StudyModel.assignee_id.is_not(None),
            StudyModel.assignee_id != user.id,
        )
        .first()
        is not None
    )


# --- Visit Endpoints ---


@router.post("/api/v1/visits", response_model=VisitResponse, status_code=201)
@router.post("/visits", response_model=VisitResponse, status_code=201)
def create_visit(
    req: VisitCreateRequest,
    db: Session = Depends(lay_db),
    current_user: UserModel = Depends(require_clinical),
):
    """Create a new clinical encounter with high-entropy unique visit_code."""
    ma_benh_nhan_nguon = req.patient_id.strip() if req.patient_id is not None else None
    if req.patient_id is not None and not ma_benh_nhan_nguon:
        raise HTTPException(status_code=422, detail="Mã bệnh nhân không được để trống.")

    clinical_facility_id = require_clinical_facility_scope(current_user)
    ma_co_so = req.facility_id or clinical_facility_id
    if ma_co_so != clinical_facility_id:
        raise HTTPException(status_code=403, detail="Không thể tạo lượt khám ngoài cơ sở của bạn.")

    # Generate unique visit code with collision retry
    for _ in range(5):
        code = sinh_ma_luot_kham()
        if not db.query(VisitModel).filter(VisitModel.visit_code == code).first():
            break
    else:
        raise HTTPException(status_code=500, detail="Không thể sinh mã lượt khám duy nhất.")

    # If linked study provided, validate access and existence
    study = None
    if req.study_id:
        study = (
            db.query(StudyModel)
            .options(joinedload(StudyModel.patient))
            .filter(StudyModel.id == req.study_id)
            .first()
        )
        if not study:
            raise HTTPException(
                status_code=404,
                detail="Không tìm thấy ca khám để liên kết lượt khám.",
            )
        yeu_cau_truy_cap_doc_ca_benh(db, current_user, study)
        if not ma_co_so:
            ma_co_so = study.facility_id
        elif study.facility_id and ma_co_so != study.facility_id:
            raise HTTPException(status_code=403, detail="Cơ sở của ca khám không khớp với lượt khám.")

        study_pid_values = set()
        if study.patient_id:
            study_pid_values.add(study.patient_id)
        if study.patient and study.patient.anonymized_pid:
            study_pid_values.add(study.patient.anonymized_pid)

        if ma_benh_nhan_nguon and study.patient:
            secret = bi_mat_pid_benh_nhan()
            req_norm = chuan_hoa_ma_benh_nhan_nguon(ma_benh_nhan_nguon)
            req_digest = ma_bam_ma_benh_nhan(req_norm, secret, ma_co_so=ma_co_so)
            legacy_digest = ma_bam_ma_benh_nhan(req_norm, secret)
            is_match = (
                ma_benh_nhan_nguon in study_pid_values
                or req_digest == study.patient.source_pid_hmac
                or legacy_digest == study.patient.legacy_source_pid_hmac
            )
            if not is_match:
                raise HTTPException(
                    status_code=422,
                    detail="Mã bệnh nhân của lượt khám không khớp với ca khám được liên kết.",
                )

    if not ma_co_so:
        raise HTTPException(
            status_code=422,
            detail="Vui lòng chỉ định cơ sở y tế (facility_id) cho lượt khám.",
        )

    # Determine patient synchronization between study and visit
    target_patient = None
    if study:
        if study.patient:
            target_patient = study.patient
        else:
            try:
                target_patient = get_or_create_patient(db, ma_benh_nhan_nguon, ma_co_so=ma_co_so)
            except ValueError as exc:
                raise HTTPException(status_code=422, detail="Mã bệnh nhân nguồn không hợp lệ.") from exc
            if target_patient is not None:
                study.patient_id = target_patient.id
                study.patient = target_patient
    else:
        try:
            target_patient = get_or_create_patient(db, ma_benh_nhan_nguon, ma_co_so=ma_co_so)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail="Mã bệnh nhân nguồn không hợp lệ.") from exc

    is_locked = True if req.status == "LOCKED" else False
    now = datetime.now(UTC)

    luot_kham = VisitModel(
        id=str(uuid.uuid4()),
        visit_code=code,
        facility_id=ma_co_so,
        patient_id=target_patient.id if target_patient else None,
        patient=target_patient,
        status=req.status or "ACTIVE",
        is_locked=is_locked,
        created_at=now,
        updated_at=now,
    )
    db.add(luot_kham)

    # If linked study provided, associate it
    if study:
        study.visit_id = luot_kham.id
        if ma_co_so:
            study.facility_id = ma_co_so

    # Audit log
    audit = AuditLogModel(
        entity_name="Visit",
        entity_id=luot_kham.id,
        action_type="VISIT_CREATED",
        actor_id=current_user.id,
        details={"visit_code": code, "facility_id": ma_co_so},
        timestamp=now,
    )
    db.add(audit)
    db.commit()
    db.refresh(luot_kham)
    logger.info("Created visit %s by user %s", code, current_user.username)
    return _dinh_dang_phan_hoi_luot_kham(luot_kham, db)


@router.get("/api/v1/visits", response_model=VisitListResponse)
@router.get("/visits", response_model=VisitListResponse)
def list_visits(
    status: str | None = Query(None, description="Filter by status: ACTIVE, COMPLETED, LOCKED"),
    search: str | None = Query(None, description="Search visit_code"),
    facility_id: str | None = Query(None, description="Filter by facility"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(lay_db),
    current_user: UserModel = Depends(require_clinical),
):
    """List clinical encounters scoped to user's facility with search and pagination."""
    query = db.query(VisitModel)

    # Clinical visibility follows the doctor's facility and case assignments.
    clinical_facility_id = require_clinical_facility_scope(current_user)
    query = query.filter(VisitModel.facility_id == clinical_facility_id)
    query = query.filter(
        ~db.query(StudyModel.id)
        .filter(
            StudyModel.visit_id == VisitModel.id,
            StudyModel.assignee_id.is_not(None),
            StudyModel.assignee_id != current_user.id,
        )
        .exists()
    )

    if status:
        query = query.filter(VisitModel.status == status)
    if search:
        query = query.filter(VisitModel.visit_code.ilike(f"%{search}%"))

    total = query.count()
    danh_sach_luot_kham = (
        query.order_by(VisitModel.created_at.desc())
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
    current_user: UserModel = Depends(require_clinical),
):
    """Retrieve visit details and linked studies, enforcing tenant boundaries."""
    luot_kham = db.query(VisitModel).filter(VisitModel.visit_code == visit_code).first()
    if not luot_kham:
        raise HTTPException(status_code=404, detail=f"Không tìm thấy lượt khám với mã {visit_code}")

    require_clinical_facility_access(current_user, luot_kham.facility_id)
    if _visit_has_inaccessible_study(db, luot_kham.id, current_user):
        raise HTTPException(status_code=403, detail="Không có quyền truy cập lượt khám này.")
    return _dinh_dang_phan_hoi_luot_kham(luot_kham, db)


@router.post("/api/v1/visits/{visit_code}/lock", response_model=VisitResponse)
@router.post("/visits/{visit_code}/lock", response_model=VisitResponse)
def lock_visit(
    visit_code: str,
    db: Session = Depends(lay_db),
    current_user: UserModel = Depends(require_clinical),
):
    """Lock visit to prevent subsequent modifications or reassignment."""
    luot_kham = db.query(VisitModel).filter(VisitModel.visit_code == visit_code).first()
    if not luot_kham:
        raise HTTPException(status_code=404, detail="Lượt khám không tồn tại.")

    require_clinical_facility_access(current_user, luot_kham.facility_id)
    if _visit_has_inaccessible_study(db, luot_kham.id, current_user):
        raise HTTPException(status_code=403, detail="Không có quyền cập nhật lượt khám này.")
    if luot_kham.is_locked:
        return _dinh_dang_phan_hoi_luot_kham(luot_kham, db)

    now = datetime.now(UTC)
    luot_kham.is_locked = True
    luot_kham.status = "LOCKED"
    luot_kham.updated_at = now

    audit = AuditLogModel(
        entity_name="Visit",
        entity_id=luot_kham.id,
        action_type="VISIT_LOCKED",
        actor_id=current_user.id,
        details={"visit_code": visit_code},
        timestamp=now,
    )
    db.add(audit)
    db.commit()
    db.refresh(luot_kham)
    logger.info("Locked visit %s by user %s", visit_code, current_user.username)
    return _dinh_dang_phan_hoi_luot_kham(luot_kham, db)


# --- Multi-facility Endpoints (Block 9) ---


def _phan_hoi_co_so(facility: FacilityModel) -> FacilityResponse:
    config = facility.config if isinstance(facility.config, dict) else {}
    directory = config.get("directory")
    directory = directory if isinstance(directory, dict) else {}
    facility_type = directory.get("facility_type")
    address = directory.get("address")
    return FacilityResponse(
        id=facility.id,
        facility_code=facility.facility_code,
        name=facility.name,
        facility_type=facility_type if isinstance(facility_type, str) else None,
        address=address if isinstance(address, str) else None,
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
    existing = db.query(FacilityModel).filter(FacilityModel.facility_code == req.facility_code).first()
    if existing:
        raise HTTPException(status_code=409, detail=f"Mã cơ sở '{req.facility_code}' đã tồn tại.")

    now = datetime.now(UTC)
    co_so = FacilityModel(
        id=str(uuid.uuid4()),
        facility_code=req.facility_code.strip().upper(),
        name=req.name.strip(),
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
    db.commit()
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
    danh_sach_co_so = db.query(FacilityModel).filter(FacilityModel.is_active).order_by(FacilityModel.facility_code).all()
    return [_phan_hoi_co_so(facility) for facility in danh_sach_co_so]
