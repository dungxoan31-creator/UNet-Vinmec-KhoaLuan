"""
Shared Fixture Factory for Tests.
Ensures 100% valid relational integrity, foreign key consistency, and tenant isolation.
"""

import uuid
from datetime import date

from sqlalchemy.orm import Session

from backend.db.database import (
    FacilityModel,
    ImageModel,
    PatientModel,
    StudyModel,
    UserModel,
)


def create_test_facility(
    db: Session,
    facility_id: str | None = None,
    name: str = "Test Facility",
    facility_code: str | None = None,
) -> FacilityModel:
    fac_id = facility_id or f"FAC-{uuid.uuid4().hex[:8].upper()}"
    code = facility_code or f"FC-{uuid.uuid4().hex[:6].upper()}"
    co_so = db.query(FacilityModel).filter_by(id=fac_id).first()
    if not co_so:
        co_so = FacilityModel(id=fac_id, name=name, facility_code=code, is_active=True)
        db.add(co_so)
        db.commit()
    return co_so


def create_test_user(
    db: Session,
    ma_co_so: str | None = None,
    username: str | None = None,
    role: str = "DOCTOR",
    ten_day_du: str = "Dr. Test User",
    la_quan_tri_vien_toan_cuc: bool = False,
    email: str | None = None,
) -> UserModel:
    usr_id = f"USR-{uuid.uuid4().hex[:8]}"
    resolved_email = email or (f"{username}@test.local" if username else f"{usr_id.lower()}@test.local")

    # If not global admin and no facility specified, ensure default facility exists
    fac_id = ma_co_so
    if not la_quan_tri_vien_toan_cuc and not fac_id:
        default_fac = create_test_facility(db, "FAC-DEFAULT-TEST", "Default Facility", "FAC-DEF-TEST")
        fac_id = default_fac.id

    nguoi_dung = db.query(UserModel).filter_by(email=resolved_email).first()
    if not nguoi_dung:
        nguoi_dung = UserModel(
            id=usr_id,
            email=resolved_email,
            email_verified=True,
            # Only canonical grants carry authority; retired labels (e.g. SENIOR) create none.
            role=role if role in ("ADMIN", "DOCTOR") else None,
            full_name=ten_day_du,
            facility_id=fac_id,
            is_active=True,
            token_version=1,
        )
        if la_quan_tri_vien_toan_cuc:
            nguoi_dung.is_global_admin = True
        db.add(nguoi_dung)
        db.commit()
    return nguoi_dung


def create_test_patient(
    db: Session,
    ma_benh_nhan: str | None = None,
    anonymized_pid: str | None = None,
) -> PatientModel:
    pat_id = ma_benh_nhan or f"PAT-{uuid.uuid4().hex[:8]}"
    anon_pid = anonymized_pid or f"ANON-{uuid.uuid4().hex[:6].upper()}"
    benh_nhan = db.query(PatientModel).filter_by(id=pat_id).first()
    if not benh_nhan:
        benh_nhan = PatientModel(id=pat_id, display_name=anon_pid, patient_code=anon_pid)
        db.add(benh_nhan)
        db.commit()
    return benh_nhan


def create_test_study(
    db: Session,
    ma_co_so: str | None = None,
    ma_benh_nhan: str | None = None,
    study_id: str | None = None,
    is_demo: bool = False,
    ma_nguoi_duoc_giao: str | None = None,
    status: str = "PENDING",
) -> StudyModel:
    std_id = study_id or str(uuid.uuid4())
    fac_id = ma_co_so
    if not fac_id:
        default_fac = create_test_facility(db, "FAC-DEFAULT-TEST")
        fac_id = default_fac.id

    study = StudyModel(
        id=std_id,
        is_demo=is_demo,
        study_date=str(date.today()),
        status=status,
        facility_id=fac_id,
        patient_id=ma_benh_nhan,
        assignee_id=ma_nguoi_duoc_giao,
        ovary_side="UNKNOWN",
        contralateral_status="UNKNOWN",
    )
    db.add(study)
    db.commit()
    return study


def create_test_image(
    db: Session,
    ma_ca_chup: str,
    ma_anh: str | None = None,
    filename: str = "ultrasound_test.png",
    duong_dan_tho: str | None = None,
) -> ImageModel:
    img_id = ma_anh or f"IMG-{uuid.uuid4().hex[:8]}"
    img_path = duong_dan_tho or f"/tmp/uploads/{img_id}_{filename}"
    img = ImageModel(
        id=img_id,
        study_id=ma_ca_chup,
        filename=filename,
        raw_path=str(img_path),
        source_content_sha256=f"sha256-{uuid.uuid4().hex[:16]}",
        laterality="R",
    )
    db.add(img)
    db.commit()
    return img


def create_test_case_hierarchy(db: Session, ma_co_so: str = "FAC-TEST") -> dict:
    """Creates a complete, mutually consistent study-user-facility-patient-image hierarchy."""
    co_so = create_test_facility(db, facility_code=ma_co_so)
    bac_si = create_test_user(db, ma_co_so=co_so.id, role="DOCTOR")
    benh_nhan = create_test_patient(db)
    study = create_test_study(db, ma_co_so=co_so.id, ma_benh_nhan=benh_nhan.id, ma_nguoi_duoc_giao=bac_si.id)
    anh = create_test_image(db, ma_ca_chup=study.id)
    return {
        "facility": co_so,
        "doctor": bac_si,
        "patient": benh_nhan,
        "study": study,
        "image": anh,
    }
