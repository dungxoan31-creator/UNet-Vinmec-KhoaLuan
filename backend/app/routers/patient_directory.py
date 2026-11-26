"""Tenant-scoped, minimal patient directory for intake workflows."""

import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta, timezone
from hashlib import sha256
from typing import Annotated, Literal
from unicodedata import normalize

from fastapi import APIRouter, Body, Depends, Header, HTTPException, Query
from sqlalchemy import case, func, or_, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from backend.app.security import require_clinical
from backend.core.case_idempotency import case_create_idempotency_digest, case_create_payload_digest
from backend.core.patient_identity import bi_mat_pid_benh_nhan, ma_bam_ma_benh_nhan
from backend.core.study_domains import REPORT_FINAL_STATUSES, REPORT_REVIEWED_STATUSES, ExamStatus
from backend.db.database import (
    AuditLogModel,
    PatientModel,
    StudyModel,
    UserModel,
    fold_search_text,
    folded_name,
    lay_db,
    name_contains,
    sinh_ma_benh_nhan,
)
from backend.schemas.schemas import (
    CreateCaseRequest,
    PatientDirectoryCreateRequest,
    PatientDirectoryItem,
    PatientDirectoryUpdateRequest,
)
from backend.services.audit_service import record_clinical_access
from backend.services.correction_access import (
    directory_exam_doctor,
    lock_patient_directory,
    unfinished_directory_case_confirmation,
    yeu_cau_truy_cap_doc_ca_benh,
)
from backend.services.user_roles import co_vai_tro

router = APIRouter(tags=["Patient Directory"])
_LOCAL_TIME = timezone(timedelta(hours=7))


def _national_id_digest(national_id: str, facility_id: str) -> str:
    try:
        secret = bi_mat_pid_benh_nhan(create_if_missing=False)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail="Chưa cấu hình khóa bảo vệ CCCD. Liên hệ quản trị viên.") from exc
    return ma_bam_ma_benh_nhan("CCCD:" + national_id, secret, ma_co_so=facility_id)


def _reject_duplicate(db: Session, facility_id: str, *conditions, exclude_id: str | None = None) -> None:
    query = db.query(PatientModel.id).filter(
        PatientModel.facility_id == facility_id, or_(*conditions)
    )
    if exclude_id is not None:
        query = query.filter(PatientModel.id != exclude_id)
    if query.first():
        raise HTTPException(
            status_code=409,
            detail="Có hồ sơ có thể trùng CCCD hoặc thông tin cá nhân. Kiểm tra lại hoặc dùng Tiếp nhận nhanh để tìm hồ sơ.",
        )


def _intake_identity(row: PatientModel, *, include_birth_date: bool = False) -> dict:
    return {
        "id": row.id,
        "patient_code": row.patient_code,
        "display_name": row.display_name,
        "birth_year": row.birth_year,
        **({"birth_date": row.birth_date} if include_birth_date else {}),
        "gender": row.gender,
        "phone": "•••• " + row.phone[-4:] if row.phone else None,
        "has_national_id": bool(row.national_id_hmac),
    }


def _check_intake_duplicates(db, facility_id, payload, demographics, confirmation):
    directory = db.query(PatientModel).filter(PatientModel.facility_id == facility_id)
    confirmed = directory.filter(
        PatientModel.national_id_hmac == demographics["national_id_hmac"]
    ).order_by(PatientModel.created_at, PatientModel.id).all()
    if confirmed:
        active_matches = [_intake_identity(row, include_birth_date=True) for row in confirmed if row.is_active]
        raise HTTPException(409, detail={
            "code": "confirmed_duplicate",
            "message": (
                "CCCD đã có trong danh sách. Kiểm tra và sử dụng hồ sơ hiện có hoặc liên hệ quản trị viên."
                if active_matches
                else "CCCD đang được giữ bởi hồ sơ không còn hoạt động. Liên hệ quản trị viên để kiểm tra."
            ),
            "patients": active_matches,
        })
    name = folded_name(db, PatientModel.display_name) == fold_search_text(payload.display_name)
    same_date = PatientModel.birth_date == demographics["birth_date"]
    phone = PatientModel.phone == demographics["phone"]
    possible = directory.filter(
        PatientModel.is_active.is_(True),
        (name & (same_date | ((PatientModel.birth_year == payload.birth_date.year) & phone)))
        if payload.birth_date
        else (name & same_date),
    ).order_by(PatientModel.created_at, PatientModel.id).all()
    current_confirmation = sha256("\n".join(f"{row.id}:{row.version}" for row in possible).encode()).hexdigest()
    if possible and confirmation != current_confirmation:
        raise HTTPException(409, detail={
            "code": "possible_duplicate",
            "message": "Có hồ sơ có thông tin tương tự. Kiểm tra CCCD và ngày sinh trước khi lưu.",
            "patients": [_intake_identity(row, include_birth_date=True) for row in possible],
            "confirmation": current_confirmation,
        })


def _ma_co_so(nguoi_dung_hien_tai: UserModel) -> str:
    if not nguoi_dung_hien_tai.facility_id:
        raise HTTPException(status_code=403, detail="Tài khoản chưa được gán cơ sở y tế.")
    return nguoi_dung_hien_tai.facility_id


def _item(
    row: PatientModel,
    *,
    received_by: str | None = None,
    visit: StudyModel | None = None,
    intake_doctor_id: str | None = None,
) -> PatientDirectoryItem:
    received_at = visit.created_at if visit else row.created_at
    if received_at is not None and received_at.tzinfo is None:
        received_at = received_at.replace(tzinfo=UTC)
    return PatientDirectoryItem(
        id=row.id,
        patient_code=row.patient_code,
        display_name=row.display_name,
        birth_year=row.birth_year,
        birth_date=row.birth_date,
        phone=row.phone,
        gender=row.gender or "female",
        has_national_id=bool(row.national_id_hmac),
        received_by=received_by,
        responsible_doctor_id=visit.assignee_id if visit else row.received_by_id,
        directory_doctor_id=row.received_by_id,
        intake_doctor_id=row.received_by_id or intake_doctor_id,
        assignment_revision=visit.review_revision or 0 if visit else 0,
        examination_status="EXAMINED" if visit and visit.report_status in REPORT_REVIEWED_STATUSES else "WAITING",
        exam_status=visit.exam_status if visit else ExamStatus.WAITING,
        visit_no=visit.visit_no if visit else None,
        study_id=visit.id if visit else None,
        received_at=received_at,
        version=row.version,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _require_patient_details(
    payload: PatientDirectoryCreateRequest, existing: PatientModel | None = None
) -> None:
    for field, label in (
        ("birth_date", "Ngày sinh"),
        ("phone", "Số điện thoại"),
        ("gender", "Giới tính"),
    ):
        value = getattr(payload, field) if field in payload.model_fields_set else getattr(existing, field, None)
        if value is None or value == "" or (field == "gender" and value == "unknown"):
            raise HTTPException(status_code=422, detail=f"{label} là thông tin bắt buộc.")
    if "national_id" in payload.model_fields_set:
        has_national_id = bool(payload.national_id)
    else:
        has_national_id = bool(existing and existing.national_id_hmac)
    if not has_national_id:
        raise HTTPException(status_code=422, detail="CCCD là thông tin bắt buộc, gồm đúng 12 chữ số.")


def _demographics(payload: PatientDirectoryCreateRequest, facility_id: str, *, creating: bool = False) -> dict:
    changes = {}
    for field in ("birth_date", "phone", "gender"):
        if creating or field in payload.model_fields_set:
            value = getattr(payload, field)
            changes[field] = value.isoformat() if field == "birth_date" and value else value
    if payload.national_id:
        changes["national_id_hmac"] = _national_id_digest(payload.national_id, facility_id)
    elif "national_id" in payload.model_fields_set:
        changes["national_id_hmac"] = None
    return changes


def _muc_phan_hoi(db: Session, row: PatientModel) -> PatientDirectoryItem:
    visit = (
        db.query(StudyModel)
        .filter(StudyModel.patient_id == row.id, StudyModel.facility_id == row.facility_id)
        .order_by(StudyModel.created_at.desc().nulls_last(), StudyModel.id.desc())
        .first()
    )
    doctor_id = visit.assignee_id if visit else row.received_by_id
    doctor = db.get(UserModel, doctor_id) if doctor_id else None
    return _item(
        row,
        received_by=(doctor.full_name or doctor.email) if doctor else None,
        visit=visit,
        intake_doctor_id=doctor_id,
    )


def _ghi_nhan_kiem_toan(
    db: Session, row: PatientModel, action: str, user: UserModel, fields: list[str]
) -> None:
    db.add(
        AuditLogModel(
            entity_name="patient_directory",
            entity_id=row.id,
            action_type=action,
            actor_id=user.id,
            details={"fields": fields},
            timestamp=datetime.now(UTC),
        )
    )


@dataclass
class _DirectoryFilters:
    limit: Annotated[int, Query(ge=1, le=500)] = 100
    offset: Annotated[int, Query(ge=0)] = 0
    search: Annotated[str | None, Query(max_length=120)] = None
    patient_code: Annotated[str | None, Query(max_length=120)] = None
    visit_no: Annotated[str | None, Query(max_length=120)] = None
    display_name: Annotated[str | None, Query(max_length=120)] = None
    birth_year: Annotated[int | None, Query(ge=1900, le=2100)] = None
    birth_date: date | None = None
    phone: Annotated[str | None, Query(max_length=30)] = None
    received_date: date | None = None
    received_by: Annotated[str | None, Query(max_length=120)] = None
    examination_status: ExamStatus | Literal["EXAMINED", "OPEN"] | None = None
    exam_status: ExamStatus | Literal["OPEN"] | None = None
    prefer_active: bool = False
    intake: bool = False
    doctor_scope: Literal["all", "mine"] = "all"
    sort: Literal["priority", "patient_code", "display_name", "received_at"] = "priority"
    direction: Literal["asc", "desc"] = "asc"
    queue_order: Literal["fifo", "recent"] = "fifo"


def _latest_exam_event(*actions: str):
    return (
        select(AuditLogModel.timestamp)
        .where(
            AuditLogModel.entity_name == "study",
            AuditLogModel.entity_id == StudyModel.id,
            AuditLogModel.action_type.in_(actions),
            AuditLogModel.timestamp.is_not(None),
        )
        .order_by(AuditLogModel.timestamp.desc(), AuditLogModel.id.desc())
        .limit(1)
        .correlate(StudyModel)
        .scalar_subquery()
    )


@router.get("/api/patient-directory")
def list_patient_directory(
    filters: _DirectoryFilters = Depends(),
    current_user: UserModel = Depends(require_clinical),
    db: Session = Depends(lay_db),
):
    return _directory_page(filters, current_user, db)


@router.post("/api/patient-directory/search")
def search_patient_directory(
    search_text: Annotated[str, Body(embed=True, min_length=1, max_length=120)],
    filters: _DirectoryFilters = Depends(),
    current_user: UserModel = Depends(require_clinical),
    db: Session = Depends(lay_db),
    include_identity: bool = Query(False),
):
    return _directory_page(filters, current_user, db, protected_search=search_text, include_identity=include_identity)


def _directory_page(
    filters: _DirectoryFilters,
    current_user: UserModel,
    db: Session,
    *,
    protected_search: str = "",
    include_identity: bool = False,
):
    ma_co_so = _ma_co_so(current_user)
    query = db.query(PatientModel).filter(
        PatientModel.facility_id == ma_co_so,
        PatientModel.is_active.is_(True),
    )
    term = " ".join((protected_search or filters.search or "").split())
    intake_search = bool(filters.intake and protected_search and term)
    full_identity = intake_search and include_identity
    cccd_digest = None
    if term:
        pid = term.upper()
        aliases = [pid]
        if pid.startswith("PID-2610-"):
            aliases.append("BN-2026-" + pid[9:])
        if pid.startswith("PID-"):
            aliases.append("BN-" + pid[4:])
        cccd = bool(protected_search and len(term) == 12 and term.isascii() and term.isdecimal())
        if filters.intake:
            matches = [func.upper(PatientModel.patient_code).in_(aliases)]
        else:
            matches = [PatientModel.patient_code.icontains(alias, autoescape=True) for alias in aliases]
        if not filters.intake or (not cccd and not pid.startswith(("PID-", "BN-"))):
            matches.append(name_contains(db, PatientModel.display_name, term))
        if cccd:
            cccd_digest = _national_id_digest(term, ma_co_so)
            matches.append(PatientModel.national_id_hmac == cccd_digest)
        query = query.filter(or_(*matches))
    if filters.display_name and filters.display_name.strip():
        query = query.filter(name_contains(db, PatientModel.display_name, filters.display_name.strip()))
    for column, value in (
        (PatientModel.patient_code, filters.patient_code),
        (PatientModel.phone, filters.phone),
    ):
        if value and value.strip():
            query = query.filter(column.icontains(value.strip(), autoescape=True))
    if filters.birth_year is not None:
        query = query.filter(PatientModel.birth_year == filters.birth_year)
    if filters.birth_date is not None:
        query = query.filter(PatientModel.birth_date == filters.birth_date.isoformat())
    status = func.coalesce(StudyModel.exam_status, ExamStatus.WAITING)
    assignee = case(
        (StudyModel.id.is_not(None), StudyModel.assignee_id),
        else_=PatientModel.received_by_id,
    )
    in_progress = status == ExamStatus.IN_PROGRESS
    completed = status == ExamStatus.COMPLETED
    if filters.intake:
        completed = completed | func.coalesce(StudyModel.report_status.in_(REPORT_FINAL_STATUSES), False)
    mine = assignee == current_user.id
    received_at = func.coalesce(StudyModel.created_at, PatientModel.created_at)
    started_at = func.coalesce(_latest_exam_event("EXAM_STARTED", "EXAM_REOPENED"), received_at)
    completed_at = func.coalesce(
        _latest_exam_event("EXAM_COMPLETED"),
        StudyModel.visit_updated_at,
        received_at,
    )
    recent = filters.queue_order == "recent"
    priority = case(
        (completed, 5),
        (mine & in_progress, 0),
        (mine, 1),
        (assignee.is_(None) & (status == ExamStatus.WAITING), 4 if recent else 2),
        (in_progress, 2 if recent else 3),
        else_=4,
    )
    queue_order = [
        priority.asc(),
        received_at.desc().nulls_last() if recent
        else case((in_progress, started_at), (~completed, received_at)).asc().nulls_last(),
        case((completed, completed_at)).desc().nulls_last(),
        func.coalesce(StudyModel.id, PatientModel.id).asc(),
    ]
    visit_order = [StudyModel.created_at.desc().nulls_last(), StudyModel.id.desc()]
    if filters.prefer_active:
        visit_order = queue_order
    latest_id = (
        select(StudyModel.id)
        .where(StudyModel.patient_id == PatientModel.id, StudyModel.facility_id == ma_co_so)
        .order_by(*visit_order)
        .limit(1)
        .correlate(PatientModel)
        .scalar_subquery()
    )
    query = query.outerjoin(StudyModel, StudyModel.id == latest_id)
    if filters.doctor_scope == "mine":
        query = query.filter(mine)
    if filters.visit_no and filters.visit_no.strip():
        query = query.filter(StudyModel.visit_no.icontains(filters.visit_no.strip(), autoescape=True))
    if filters.received_by and filters.received_by.strip():
        query = query.outerjoin(UserModel, UserModel.id == assignee)
        query = query.filter(
            func.coalesce(func.nullif(UserModel.full_name, ""), UserModel.email).icontains(
                filters.received_by.strip(), autoescape=True
            )
        )
    if filters.received_date:
        # Intake displays local dates in Vietnam; stored timestamps are UTC.
        start = datetime.combine(filters.received_date, time(), _LOCAL_TIME).astimezone(UTC)
        query = query.filter(received_at >= start, received_at < start + timedelta(days=1))
    if filters.exam_status == "OPEN":
        query = query.filter(status.in_((ExamStatus.WAITING, ExamStatus.IN_PROGRESS)))
    elif filters.exam_status:
        query = query.filter(status == filters.exam_status)
    if filters.examination_status == "OPEN":
        query = query.filter(status.in_((ExamStatus.WAITING, ExamStatus.IN_PROGRESS)))
    elif filters.examination_status in ("WAITING", "EXAMINED"):
        legacy_examined = func.coalesce(StudyModel.report_status.in_(REPORT_REVIEWED_STATUSES), False)
        query = query.filter(legacy_examined if filters.examination_status == "EXAMINED" else ~legacy_examined)
    elif filters.examination_status:
        query = query.filter(status == filters.examination_status)
    columns = {
        "patient_code": func.lower(PatientModel.patient_code),
        "display_name": func.lower(PatientModel.display_name),
        "received_at": received_at,
    }
    column = columns.get(filters.sort)
    order = queue_order
    if column is not None:
        manual_order = column.desc() if filters.direction == "desc" else column.asc()
        order = [priority.asc(), manual_order.nulls_last(), *queue_order[1:]]
    total = query.count()
    rows = (
        query.add_entity(StudyModel)
        .add_columns(directory_exam_doctor())
        .order_by(*order)
        .offset(filters.offset)
        .limit(filters.limit)
        .all()
    )
    # Look up receivers by stored id: role grants (not the legacy role column) define doctors.
    receiver_ids = {visit.assignee_id if visit else row.received_by_id for row, visit, _ in rows}
    receiver_ids.discard(None)
    doctors = (
        {
            doctor.id: doctor.full_name or doctor.email or doctor.id
            for doctor in db.query(UserModel).filter(UserModel.id.in_(receiver_ids)).all()
        }
        if receiver_ids
        else {}
    )
    items = []
    for row, visit, intake_doctor_id in rows:
        if filters.intake:
            identity = _intake_identity(row, include_birth_date=full_identity)
            if full_identity:
                identity["phone"] = row.phone
                # The stored HMAC can verify the submitted CCCD for this exact row.
                if cccd_digest and row.national_id_hmac == cccd_digest:
                    identity["national_id"] = term
            identity["exam_status"] = visit.exam_status if visit and visit.report_status not in REPORT_FINAL_STATUSES else None
            items.append(identity)
            continue
        doctor_id = visit.assignee_id if visit else row.received_by_id
        items.append(
            _item(
                row,
                received_by=doctors.get(doctor_id),
                visit=visit,
                intake_doctor_id=intake_doctor_id,
            ).model_dump(mode="json")
        )
    if intake_search:
        record_clinical_access(
            db, current_user, loai_hanh_dong="CLINICAL_INTAKE_PATIENT_SEARCH",
            ten_thuc_the="facility", ma_thuc_the=ma_co_so,
            route_template="/api/patient-directory/search",
        )
    return {"items": items, "total": total, "limit": filters.limit, "offset": filters.offset}


@router.get("/api/patient-directory/doctors")
def list_intake_doctors(
    current_user: UserModel = Depends(require_clinical),
    db: Session = Depends(lay_db),
):
    doctors = (
        db.query(UserModel)
        .filter(
            UserModel.facility_id == _ma_co_so(current_user),
            UserModel.is_active.is_(True),
        )
        .order_by(UserModel.full_name, UserModel.id)
        .all()
    )
    return [
        {"id": doctor.id, "full_name": doctor.full_name or doctor.email or doctor.id}
        for doctor in doctors
        if co_vai_tro(doctor, "DOCTOR")
    ]


@router.post("/api/patient-directory", response_model=PatientDirectoryItem, status_code=201)
def create_patient_directory_entry(
    payload: PatientDirectoryCreateRequest,
    start_exam: bool = Query(False),
    resolve_duplicates: bool = Query(False),
    confirm_distinct: bool = Query(False),
    idempotency_key: uuid.UUID | None = Header(None, alias="Idempotency-Key"),
    current_user: UserModel = Depends(require_clinical),
    db: Session = Depends(lay_db),
    duplicate_confirmation: Annotated[str | None, Header(alias="X-Intake-Confirmation", max_length=64)] = None,
):
    ma_co_so = _ma_co_so(current_user)
    _require_patient_details(payload)
    if start_exam and resolve_duplicates:
        display_name = normalize("NFC", " ".join(payload.display_name.split()))
        if len(display_name) < 2:
            raise HTTPException(422, detail=[{"loc": ["body", "display_name"], "msg": "Họ và tên tối thiểu 2 ký tự."}])
        payload = payload.model_copy(update={"display_name": display_name})
    lock_patient_directory(db, ma_co_so)
    demographics = _demographics(payload, ma_co_so, creating=True)
    registration = None
    if start_exam:
        if idempotency_key is None:
            raise HTTPException(status_code=422, detail="Thiếu khóa xác nhận tiếp nhận.")
        registration = {**payload.model_dump(mode="json"), "national_id_hmac": demographics["national_id_hmac"]}
        previous = (
            db.query(StudyModel)
            .filter(
                StudyModel.idempotency_key_digest == case_create_idempotency_digest(idempotency_key, current_user.id)
            )
            .first()
        )
        if previous is not None:
            yeu_cau_truy_cap_doc_ca_benh(db, current_user, previous)
            if previous.idempotency_request_digest != case_create_payload_digest(
                {"registration": registration}, current_user.id
            ):
                raise HTTPException(
                    status_code=409, detail="Khóa tiếp nhận đã dùng cho thông tin khác. Mở lại biểu mẫu để tiếp tục."
                )
            if previous.patient is None or not previous.patient.is_active:
                raise HTTPException(404, detail="Không tìm thấy hồ sơ trong cơ sở hiện tại.")
            doctor = db.get(UserModel, previous.assignee_id)
            return _item(
                previous.patient,
                received_by=(doctor.full_name or doctor.email) if doctor else None,
                visit=previous,
            )
    if start_exam and resolve_duplicates:
        _check_intake_duplicates(db, ma_co_so, payload, demographics, duplicate_confirmation if confirm_distinct else None)
    else:
        _reject_duplicate(
            db,
            ma_co_so,
            PatientModel.national_id_hmac == demographics["national_id_hmac"],
            (func.lower(PatientModel.display_name) == func.lower(payload.display_name))
            & (PatientModel.birth_date == demographics["birth_date"])
            & (PatientModel.phone == demographics["phone"]),
        )
    doctor_id = current_user.id if co_vai_tro(current_user, "DOCTOR") else None
    if payload.responsible_doctor_id:
        doctor = db.get(UserModel, payload.responsible_doctor_id)
        if not doctor or not doctor.is_active or doctor.facility_id != ma_co_so or not co_vai_tro(doctor, "DOCTOR"):
            raise HTTPException(status_code=422, detail="Chọn bác sĩ đang hoạt động tại cơ sở hiện tại.")
        doctor_id = doctor.id
    now = datetime.now(UTC)
    patient_code = (payload.patient_code or "").strip() or sinh_ma_benh_nhan(db)
    row = PatientModel(
        id=str(uuid.uuid4()),
        facility_id=ma_co_so,
        patient_code=patient_code,
        display_name=payload.display_name,
        received_by_id=doctor_id,
        **demographics,
        version=1,
        is_active=True,
        created_at=now,
        updated_at=now,
    )
    db.add(row)
    _ghi_nhan_kiem_toan(
        db, row, "PATIENT_DIRECTORY_CREATED", current_user, ["patient_code", "display_name", "birth_date"]
    )
    try:
        if start_exam:
            from backend.app.routers.cases import create_study

            db.flush()
            local_now = now.astimezone(_LOCAL_TIME)
            calculated_age: int | None = None
            if row.birth_date:
                b_date = (
                    row.birth_date
                    if isinstance(row.birth_date, date)
                    else datetime.strptime(str(row.birth_date)[:10], "%Y-%m-%d").date()
                )
                ref_date = local_now.date()
                calculated_age = max(
                    0, ref_date.year - b_date.year - ((ref_date.month, ref_date.day) < (b_date.month, b_date.day))
                )
            elif row.birth_year:
                calculated_age = max(0, local_now.year - row.birth_year)

            result = create_study(
                CreateCaseRequest(
                    patient_directory_id=row.id,
                    study_date=local_now.strftime("%Y-%m-%d %H:%M"),
                    patient_age=str(calculated_age) if calculated_age is not None else "",
                ),
                idempotency_key,
                current_user,
                db,
                registration_payload=registration,
            )
            study = db.get(StudyModel, result["study_id"])
            doctor = db.get(UserModel, study.assignee_id)
            return _item(row, received_by=(doctor.full_name or doctor.email) if doctor else None, visit=study)
        db.commit()
        db.refresh(row)
    except HTTPException:
        db.rollback()
        raise
    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=500, detail="Không thể lưu hồ sơ trong danh sách cơ sở.") from exc
    return _muc_phan_hoi(db, row)


@router.get("/api/patient-directory/{patient_id}", response_model=PatientDirectoryItem)
def get_patient_directory_entry(
    patient_id: str,
    current_user: UserModel = Depends(require_clinical),
    db: Session = Depends(lay_db),
    intake: bool = Query(False),
):
    row = (
        db.query(PatientModel)
        .filter(
            PatientModel.id == patient_id,
            PatientModel.facility_id == _ma_co_so(current_user),
            PatientModel.is_active.is_(True),
        )
        .first()
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy hồ sơ trong cơ sở hiện tại.")
    if not intake:
        return _muc_phan_hoi(db, row)
    doctor_id = db.query(directory_exam_doctor()).filter(PatientModel.id == row.id).scalar()
    result = _item(row, intake_doctor_id=doctor_id)
    result.unfinished_exam_confirmation = unfinished_directory_case_confirmation(db, row)
    result.phone = _intake_identity(row)["phone"]
    return result


@router.put("/api/patient-directory/{patient_id}", response_model=PatientDirectoryItem)
def update_patient_directory_entry(
    patient_id: str,
    payload: PatientDirectoryUpdateRequest,
    current_user: UserModel = Depends(require_clinical),
    db: Session = Depends(lay_db),
):
    ma_co_so = _ma_co_so(current_user)
    if payload.national_id or payload.responsible_doctor_id:
        lock_patient_directory(db, ma_co_so)
    existing_patient = (
        db.query(PatientModel)
        .filter(
            PatientModel.id == patient_id,
            PatientModel.facility_id == ma_co_so,
            PatientModel.is_active.is_(True),
        )
        .first()
    )
    if existing_patient is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy hồ sơ trong cơ sở hiện tại.")
    progress = _muc_phan_hoi(db, existing_patient)
    if progress.exam_status == ExamStatus.COMPLETED or progress.examination_status == "EXAMINED":
        raise HTTPException(status_code=403, detail="Bệnh nhân đã khám xong; không thể sửa hồ sơ.")
    _require_patient_details(payload, existing_patient)
    now = datetime.now(UTC)
    changes = {
        "display_name": payload.display_name,
        "version": payload.expected_version + 1,
        "updated_at": now,
    }
    fields = ["display_name"]
    if "responsible_doctor_id" in payload.model_fields_set:
        doctor = db.get(UserModel, payload.responsible_doctor_id) if payload.responsible_doctor_id else None
        if not doctor or not doctor.is_active or doctor.facility_id != ma_co_so or not co_vai_tro(doctor, "DOCTOR"):
            raise HTTPException(status_code=422, detail="Chọn bác sĩ đang hoạt động tại cơ sở hiện tại.")
        latest = _muc_phan_hoi(db, existing_patient)
        if latest.study_id and doctor.id != latest.responsible_doctor_id:
            raise HTTPException(status_code=409, detail="Đổi bác sĩ của lượt khám qua thao tác phân công hồ sơ.")
        if not co_vai_tro(current_user, "ADMIN") and doctor.id not in (
            current_user.id,
            existing_patient.received_by_id,
        ):
            raise HTTPException(status_code=403, detail="Bác sĩ chỉ được nhận phân công cho chính mình.")
        if not latest.study_id:
            changes["received_by_id"] = doctor.id
            fields.append("received_by_id")
    if "patient_code" in payload.model_fields_set and payload.patient_code is not None:
        clean_code = payload.patient_code.strip()
        if clean_code:
            changes["patient_code"] = clean_code
            fields.append("patient_code")
    demographic_changes = _demographics(payload, ma_co_so)
    if payload.national_id and demographic_changes["national_id_hmac"] != existing_patient.national_id_hmac:
        _reject_duplicate(
            db,
            ma_co_so,
            PatientModel.national_id_hmac == demographic_changes["national_id_hmac"],
            exclude_id=existing_patient.id,
        )
    changes.update(demographic_changes)
    fields.extend(demographic_changes)
    try:
        updated = (
            db.query(PatientModel)
            .filter(
                PatientModel.id == patient_id,
                PatientModel.facility_id == ma_co_so,
                PatientModel.is_active.is_(True),
                PatientModel.version == payload.expected_version,
            )
            .update(changes, synchronize_session=False)
        )
    except OperationalError as exc:
        db.rollback()
        latest = (
            db.query(PatientModel)
            .filter(
                PatientModel.id == patient_id,
                PatientModel.facility_id == ma_co_so,
                PatientModel.is_active.is_(True),
            )
            .first()
        )
        if latest is None:
            raise HTTPException(status_code=404, detail="Không tìm thấy hồ sơ trong cơ sở hiện tại.") from exc
        if latest.version != payload.expected_version:
            raise HTTPException(
                status_code=409, detail="Hồ sơ đã được cập nhật ở phiên khác. Tải lại trước khi lưu."
            ) from exc
        raise HTTPException(status_code=503, detail="Danh sách đang được cập nhật. Vui lòng thử lại.") from exc
    if updated != 1:
        db.rollback()
        latest = (
            db.query(PatientModel)
            .filter(
                PatientModel.id == patient_id,
                PatientModel.facility_id == ma_co_so,
                PatientModel.is_active.is_(True),
            )
            .first()
        )
        if latest is None:
            raise HTTPException(status_code=404, detail="Không tìm thấy hồ sơ trong cơ sở hiện tại.")
        raise HTTPException(status_code=409, detail="Hồ sơ đã được cập nhật ở phiên khác. Tải lại trước khi lưu.")
    row = (
        db.query(PatientModel)
        .filter(
            PatientModel.id == patient_id,
            PatientModel.facility_id == ma_co_so,
            PatientModel.is_active.is_(True),
        )
        .first()
    )
    if row is None:
        db.rollback()
        raise HTTPException(status_code=404, detail="Không tìm thấy hồ sơ trong cơ sở hiện tại.")
    _ghi_nhan_kiem_toan(db, row, "PATIENT_DIRECTORY_UPDATED", current_user, fields)
    try:
        db.commit()
        db.refresh(row)
    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=500, detail="Không thể lưu thay đổi hồ sơ.") from exc
    return _muc_phan_hoi(db, row)


# Function aliases
danh_sach_benh_nhan = list_patient_directory
danh_sach_bac_si_tiep_nhan = list_intake_doctors
tao_muc_danh_sach_benh_nhan = create_patient_directory_entry
lay_muc_danh_sach_benh_nhan = get_patient_directory_entry
cap_nhat_muc_danh_sach_benh_nhan = update_patient_directory_entry
