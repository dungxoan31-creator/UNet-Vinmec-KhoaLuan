"""Tenant-scoped, minimal patient directory for intake workflows."""

import uuid
from datetime import UTC, date, datetime, time, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import case, func, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from backend.app.security import require_clinical
from backend.core.patient_identity import bi_mat_pid_benh_nhan, ma_bam_ma_benh_nhan
from backend.db.database import AuditLogModel, PatientDirectoryModel, StudyModel, UserModel, lay_db, sinh_ma_benh_nhan
from backend.schemas.schemas import PatientDirectoryCreateRequest, PatientDirectoryItem, PatientDirectoryUpdateRequest
from backend.services.user_roles import co_vai_tro

router = APIRouter(tags=["Patient Directory"])


def _ma_co_so(nguoi_dung_hien_tai: UserModel) -> str:
    if not nguoi_dung_hien_tai.facility_id:
        raise HTTPException(status_code=403, detail="Tài khoản chưa được gán cơ sở y tế.")
    return nguoi_dung_hien_tai.facility_id


def _item(
    row: PatientDirectoryModel, *, received_by: str | None = None, visit: StudyModel | None = None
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
        nationality=row.nationality,
        phone=row.phone,
        gender=row.gender or "female",
        has_national_id=bool(row.national_id_hmac),
        received_by=received_by,
        responsible_doctor_id=visit.assignee_id if visit else row.received_by_id,
        directory_doctor_id=row.received_by_id,
        assignment_revision=visit.review_revision or 0 if visit else 0,
        examination_status=(
            "EXAMINED" if visit and visit.status in {"REVIEWED", "SIGNED_PRELIM", "APPROVED", "LOCKED"} else "WAITING"
        ),
        visit_no=visit.visit_no if visit else None,
        study_id=visit.id if visit else None,
        received_at=received_at,
        version=row.version,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _require_patient_details(
    payload: PatientDirectoryCreateRequest, existing: PatientDirectoryModel | None = None
) -> None:
    for field, label in (
        ("birth_year", "Năm sinh"),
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
    for field in ("birth_date", "nationality", "phone", "gender"):
        if creating or field in payload.model_fields_set:
            value = getattr(payload, field)
            changes[field] = value.isoformat() if field == "birth_date" and value else value
    if payload.birth_date is not None and not creating:
        changes["birth_year"] = payload.birth_date.year
    if payload.national_id:
        try:
            secret = bi_mat_pid_benh_nhan(create_if_missing=False)
        except RuntimeError as exc:
            raise HTTPException(
                status_code=503, detail="Chưa cấu hình khóa bảo vệ CCCD. Liên hệ quản trị viên."
            ) from exc
        changes["national_id_hmac"] = ma_bam_ma_benh_nhan("CCCD:" + payload.national_id, secret, ma_co_so=facility_id)
    elif "national_id" in payload.model_fields_set:
        changes["national_id_hmac"] = None
    return changes


def _muc_phan_hoi(db: Session, row: PatientDirectoryModel) -> PatientDirectoryItem:
    visit = (
        db.query(StudyModel)
        .filter(StudyModel.patient_directory_id == row.id, StudyModel.facility_id == row.facility_id)
        .order_by(StudyModel.created_at.desc(), StudyModel.id.desc())
        .first()
    )
    doctor_id = visit.assignee_id if visit else row.received_by_id
    doctor = db.get(UserModel, doctor_id) if doctor_id else None
    return _item(row, received_by=doctor.full_name or doctor.username if doctor else None, visit=visit)


def _ghi_nhan_kiem_toan(
    db: Session, row: PatientDirectoryModel, action: str, user: UserModel, fields: list[str]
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


@router.get("/api/patient-directory")
def list_patient_directory(
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    search: str | None = Query(None, max_length=120),
    patient_code: str | None = Query(None, max_length=120),
    visit_no: str | None = Query(None, max_length=120),
    display_name: str | None = Query(None, max_length=120),
    birth_year: int | None = Query(None, ge=1900, le=2100),
    birth_date: date | None = Query(None),
    phone: str | None = Query(None, max_length=30),
    received_date: date | None = Query(None),
    received_by: str | None = Query(None, max_length=120),
    examination_status: Literal["WAITING", "EXAMINED"] | None = Query(None),
    current_user: UserModel = Depends(require_clinical),
    db: Session = Depends(lay_db),
):
    ma_co_so = _ma_co_so(current_user)
    query = db.query(PatientDirectoryModel).filter(
        PatientDirectoryModel.facility_id == ma_co_so,
        PatientDirectoryModel.is_active.is_(True),
    )
    if search and search.strip():
        term = f"%{search.strip()}%"
        query = query.filter(
            (PatientDirectoryModel.display_name.ilike(term)) | (PatientDirectoryModel.patient_code.ilike(term))
        )
    for column, value in (
        (PatientDirectoryModel.patient_code, patient_code),
        (PatientDirectoryModel.display_name, display_name),
        (PatientDirectoryModel.phone, phone),
    ):
        if value and value.strip():
            query = query.filter(column.icontains(value.strip(), autoescape=True))
    if birth_year is not None:
        query = query.filter(PatientDirectoryModel.birth_year == birth_year)
    if birth_date is not None:
        query = query.filter(PatientDirectoryModel.birth_date == birth_date.isoformat())
    latest_id = (
        select(StudyModel.id)
        .where(StudyModel.patient_directory_id == PatientDirectoryModel.id, StudyModel.facility_id == ma_co_so)
        .order_by(StudyModel.created_at.desc(), StudyModel.id.desc())
        .limit(1)
        .correlate(PatientDirectoryModel)
        .scalar_subquery()
    )
    query = query.outerjoin(StudyModel, StudyModel.id == latest_id)
    examined = func.coalesce(StudyModel.status.in_(["REVIEWED", "SIGNED_PRELIM", "APPROVED", "LOCKED"]), False)
    received_at = func.coalesce(StudyModel.created_at, PatientDirectoryModel.created_at)
    if visit_no and visit_no.strip():
        query = query.filter(StudyModel.visit_no.icontains(visit_no.strip(), autoescape=True))
    if received_by and received_by.strip():
        query = query.outerjoin(
            UserModel,
            UserModel.id
            == case((StudyModel.id.is_not(None), StudyModel.assignee_id), else_=PatientDirectoryModel.received_by_id),
        )
        query = query.filter(
            func.coalesce(func.nullif(UserModel.full_name, ""), UserModel.username).icontains(
                received_by.strip(), autoescape=True
            )
        )
    if received_date:
        # Intake displays local dates in Vietnam; stored timestamps are UTC.
        start = datetime.combine(received_date, time(), timezone(timedelta(hours=7))).astimezone(UTC)
        query = query.filter(received_at >= start, received_at < start + timedelta(days=1))
    if examination_status:
        query = query.filter(examined if examination_status == "EXAMINED" else ~examined)
    total = query.count()
    rows = (
        query.order_by(
            case((examined, 1), else_=0).asc(),
            # Only pending cases get assignment priority; completed ordering stays unchanged.
            case(
                (
                    ~examined
                    & (
                        case(
                            (StudyModel.id.is_not(None), StudyModel.assignee_id),
                            else_=PatientDirectoryModel.received_by_id,
                        )
                        == current_user.id
                    )
                    & co_vai_tro(current_user, "DOCTOR"),
                    0,
                ),
                else_=1,
            ).asc(),
            case((~examined, received_at), else_=None).asc(),
            case((examined, received_at), else_=None).desc(),
            StudyModel.visit_no.asc().nulls_last(),
            PatientDirectoryModel.patient_code.asc().nulls_last(),
            PatientDirectoryModel.id.asc(),
        )
        .offset(offset)
        .limit(limit)
        .all()
    )
    latest = {}
    if rows:
        visits = (
            db.query(StudyModel)
            .filter(StudyModel.patient_directory_id.in_([row.id for row in rows]), StudyModel.facility_id == ma_co_so)
            .order_by(StudyModel.created_at.desc(), StudyModel.id.desc())
            .all()
        )
        for visit in visits:
            latest.setdefault(visit.patient_directory_id, visit)
    # Look up receivers by stored id: role grants (not the legacy role column) define doctors.
    receiver_ids = {row.received_by_id for row in rows} | {visit.assignee_id for visit in latest.values()}
    receiver_ids.discard(None)
    doctors = (
        {
            doctor.id: doctor.full_name or doctor.username
            for doctor in db.query(UserModel).filter(UserModel.id.in_(receiver_ids)).all()
        }
        if receiver_ids
        else {}
    )
    items = []
    for row in rows:
        visit = latest.get(row.id)
        doctor_id = visit.assignee_id if visit else row.received_by_id
        items.append(_item(row, received_by=doctors.get(doctor_id), visit=visit).model_dump(mode="json"))
    return {"items": items, "total": total, "limit": limit, "offset": offset}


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
        {"id": doctor.id, "full_name": doctor.full_name or doctor.username}
        for doctor in doctors
        if co_vai_tro(doctor, "DOCTOR")
    ]


@router.post("/api/patient-directory", response_model=PatientDirectoryItem, status_code=201)
def create_patient_directory_entry(
    payload: PatientDirectoryCreateRequest,
    current_user: UserModel = Depends(require_clinical),
    db: Session = Depends(lay_db),
):
    ma_co_so = _ma_co_so(current_user)
    _require_patient_details(payload)
    doctor_id = current_user.id if co_vai_tro(current_user, "DOCTOR") else None
    if payload.responsible_doctor_id:
        doctor = db.get(UserModel, payload.responsible_doctor_id)
        if not doctor or not doctor.is_active or doctor.facility_id != ma_co_so or not co_vai_tro(doctor, "DOCTOR"):
            raise HTTPException(status_code=422, detail="Chọn bác sĩ đang hoạt động tại cơ sở hiện tại.")
        doctor_id = doctor.id
    now = datetime.now(UTC)
    patient_code = (payload.patient_code or "").strip() or sinh_ma_benh_nhan(db)
    row = PatientDirectoryModel(
        id=str(uuid.uuid4()),
        facility_id=ma_co_so,
        patient_code=patient_code,
        display_name=payload.display_name,
        birth_year=payload.birth_date.year if payload.birth_date else payload.birth_year,
        received_by_id=doctor_id,
        **_demographics(payload, ma_co_so, creating=True),
        version=1,
        is_active=True,
        created_at=now,
        updated_at=now,
    )
    db.add(row)
    _ghi_nhan_kiem_toan(
        db, row, "PATIENT_DIRECTORY_CREATED", current_user, ["patient_code", "display_name", "birth_year"]
    )
    try:
        db.commit()
        db.refresh(row)
    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=500, detail="Không thể lưu hồ sơ trong danh sách cơ sở.") from exc
    return _muc_phan_hoi(db, row)


@router.get("/api/patient-directory/{patient_id}", response_model=PatientDirectoryItem)
def get_patient_directory_entry(
    patient_id: str,
    current_user: UserModel = Depends(require_clinical),
    db: Session = Depends(lay_db),
):
    row = (
        db.query(PatientDirectoryModel)
        .filter(
            PatientDirectoryModel.id == patient_id,
            PatientDirectoryModel.facility_id == _ma_co_so(current_user),
            PatientDirectoryModel.is_active.is_(True),
        )
        .first()
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy hồ sơ trong cơ sở hiện tại.")
    return _muc_phan_hoi(db, row)


@router.put("/api/patient-directory/{patient_id}", response_model=PatientDirectoryItem)
def update_patient_directory_entry(
    patient_id: str,
    payload: PatientDirectoryUpdateRequest,
    current_user: UserModel = Depends(require_clinical),
    db: Session = Depends(lay_db),
):
    ma_co_so = _ma_co_so(current_user)
    existing_patient = (
        db.query(PatientDirectoryModel)
        .filter(
            PatientDirectoryModel.id == patient_id,
            PatientDirectoryModel.facility_id == ma_co_so,
            PatientDirectoryModel.is_active.is_(True),
        )
        .first()
    )
    if existing_patient is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy hồ sơ trong cơ sở hiện tại.")
    if _muc_phan_hoi(db, existing_patient).examination_status == "EXAMINED":
        raise HTTPException(status_code=403, detail="Bệnh nhân đã khám xong; không thể sửa hồ sơ.")
    _require_patient_details(payload, existing_patient)
    now = datetime.now(UTC)
    if "birth_year" in payload.model_fields_set and "birth_date" not in payload.model_fields_set:
        existing = (
            db.query(PatientDirectoryModel)
            .filter(
                PatientDirectoryModel.id == patient_id,
                PatientDirectoryModel.facility_id == ma_co_so,
                PatientDirectoryModel.is_active.is_(True),
            )
            .first()
        )
        if existing and existing.birth_date and payload.birth_year != int(existing.birth_date[:4]):
            raise HTTPException(status_code=422, detail="Ngày sinh và năm sinh không khớp. Cập nhật ngày sinh trước.")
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
    if "birth_year" in payload.model_fields_set:
        changes["birth_year"] = payload.birth_year
        fields.append("birth_year")
    demographic_changes = _demographics(payload, ma_co_so)
    changes.update(demographic_changes)
    fields.extend(demographic_changes)
    try:
        updated = (
            db.query(PatientDirectoryModel)
            .filter(
                PatientDirectoryModel.id == patient_id,
                PatientDirectoryModel.facility_id == ma_co_so,
                PatientDirectoryModel.is_active.is_(True),
                PatientDirectoryModel.version == payload.expected_version,
            )
            .update(changes, synchronize_session=False)
        )
    except OperationalError as exc:
        db.rollback()
        latest = (
            db.query(PatientDirectoryModel)
            .filter(
                PatientDirectoryModel.id == patient_id,
                PatientDirectoryModel.facility_id == ma_co_so,
                PatientDirectoryModel.is_active.is_(True),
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
            db.query(PatientDirectoryModel)
            .filter(
                PatientDirectoryModel.id == patient_id,
                PatientDirectoryModel.facility_id == ma_co_so,
                PatientDirectoryModel.is_active.is_(True),
            )
            .first()
        )
        if latest is None:
            raise HTTPException(status_code=404, detail="Không tìm thấy hồ sơ trong cơ sở hiện tại.")
        raise HTTPException(status_code=409, detail="Hồ sơ đã được cập nhật ở phiên khác. Tải lại trước khi lưu.")
    row = (
        db.query(PatientDirectoryModel)
        .filter(
            PatientDirectoryModel.id == patient_id,
            PatientDirectoryModel.facility_id == ma_co_so,
            PatientDirectoryModel.is_active.is_(True),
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


@router.delete("/api/patient-directory/{patient_id}", status_code=204)
def deactivate_patient_directory_entry(
    patient_id: str,
    expected_version: int = Query(..., ge=1),
    current_user: UserModel = Depends(require_clinical),
    db: Session = Depends(lay_db),
):
    ma_co_so = _ma_co_so(current_user)
    row = (
        db.query(PatientDirectoryModel)
        .filter(
            PatientDirectoryModel.id == patient_id,
            PatientDirectoryModel.facility_id == ma_co_so,
            PatientDirectoryModel.is_active.is_(True),
        )
        .first()
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy hồ sơ trong cơ sở hiện tại.")
    if row.version != expected_version:
        raise HTTPException(status_code=409, detail="Hồ sơ đã được cập nhật ở phiên khác. Tải lại trước khi xóa.")
    now = datetime.now(UTC)
    updated = (
        db.query(PatientDirectoryModel)
        .filter(
            PatientDirectoryModel.id == patient_id,
            PatientDirectoryModel.facility_id == ma_co_so,
            PatientDirectoryModel.is_active.is_(True),
            PatientDirectoryModel.version == expected_version,
        )
        .update(
            {"is_active": False, "version": expected_version + 1, "updated_at": now},
            synchronize_session=False,
        )
    )
    if updated != 1:
        db.rollback()
        raise HTTPException(status_code=409, detail="Hồ sơ đã được cập nhật ở phiên khác. Tải lại trước khi xóa.")
    row.is_active = False
    row.version = expected_version + 1
    row.updated_at = now
    _ghi_nhan_kiem_toan(db, row, "PATIENT_DIRECTORY_DEACTIVATED", current_user, ["is_active"])
    try:
        db.commit()
    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=500, detail="Không thể xóa hồ sơ khỏi danh sách.") from exc
    return Response(status_code=204)


# Function aliases
danh_sach_benh_nhan = list_patient_directory
danh_sach_bac_si_tiep_nhan = list_intake_doctors
tao_muc_danh_sach_benh_nhan = create_patient_directory_entry
lay_muc_danh_sach_benh_nhan = get_patient_directory_entry
cap_nhat_muc_danh_sach_benh_nhan = update_patient_directory_entry
vo_hieu_hoa_muc_danh_sach_benh_nhan = deactivate_patient_directory_entry

# Backward compatibility aliases
danh_sach_danh_sach_benh_nhan = danh_sach_benh_nhan
danh_sach_danh_ba_benh_nhan = danh_sach_benh_nhan
tao_muc_danh_ba_benh_nhan = tao_muc_danh_sach_benh_nhan
lay_muc_danh_ba_benh_nhan = lay_muc_danh_sach_benh_nhan
cap_nhat_muc_danh_ba_benh_nhan = cap_nhat_muc_danh_sach_benh_nhan
vo_hieu_hoa_muc_danh_ba_benh_nhan = vo_hieu_hoa_muc_danh_sach_benh_nhan
