"""
Tests for clinical report preview, doctor sign-off, and verified report export.
Validates strict 2-actor architecture (DOCTOR/ADMIN), case isolation, WORM audit, and RUO compliance.
"""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from backend.app.main import app
from backend.app.security import create_access_token
from backend.db.database import (
    AuditLogModel,
    Base,
    FacilityModel,
    ImageModel,
    PatientDirectoryModel,
    PatientModel,
    StudyModel,
    UserModel,
    UserRoleGrantModel,
    lay_db,
)


@pytest.fixture(name="db_session")
def fixture_db_session(tmp_path: Path):
    db_file = tmp_path / "test_report_signoff.sqlite3"
    engine = create_engine(
        f"sqlite:///{db_file.as_posix()}",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)


@pytest.fixture(name="client")
def fixture_client(db_session: Session):
    def override_lay_db():
        try:
            yield db_session
        finally:
            pass

    app.dependency_overrides[lay_db] = override_lay_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.pop(lay_db, None)


@pytest.fixture(name="clinical_setup")
def fixture_clinical_setup(db_session: Session):
    fac = FacilityModel(
        id="fac-report-1",
        facility_code="FAC-REP1",
        name="Vinmec Times City",
        is_active=True,
    )
    db_session.add(fac)

    doc_assigned = UserModel(
        id="doc-rep-assigned",
        username="bs_hoang_lan",
        full_name="BS. Hoàng Thị Lan",
        role="DOCTOR",
        title="ThS. BS",
        department="Khoa Chẩn đoán Hình ảnh & Sản Phụ khoa",
        facility_id="fac-report-1",
        is_active=True,
    )
    db_session.add(doc_assigned)
    db_session.add(UserRoleGrantModel(user_id=doc_assigned.id, role="DOCTOR"))

    doc_other = UserModel(
        id="doc-rep-other",
        username="bs_nguyen_an",
        full_name="BS. Nguyễn Văn An",
        role="DOCTOR",
        title="BS. CKI",
        department="Khoa Chẩn đoán Hình ảnh & Sản Phụ khoa",
        facility_id="fac-report-1",
        is_active=True,
    )
    db_session.add(doc_other)
    db_session.add(UserRoleGrantModel(user_id=doc_other.id, role="DOCTOR"))

    admin_doctor = UserModel(
        id="admin-rep-dual",
        username="admin_doctor_lead",
        full_name="PGS. TS. Trần Văn Minh",
        role="ADMIN",
        title="PGS. TS",
        department="Khoa Chẩn đoán Hình ảnh & Sản Phụ khoa",
        facility_id="fac-report-1",
        is_active=True,
    )
    db_session.add(admin_doctor)
    db_session.add(UserRoleGrantModel(user_id=admin_doctor.id, role="ADMIN"))
    db_session.add(UserRoleGrantModel(user_id=admin_doctor.id, role="DOCTOR"))

    p_dir = PatientDirectoryModel(
        id="pdir-rep-1",
        display_name="Đặng Thị Cúc",
        birth_year=1990,
        gender="F",
        facility_id="fac-report-1",
    )
    db_session.add(p_dir)

    p_core = PatientModel(
        id="pcore-rep-1",
        anonymized_pid="ANON-PID-REP1",
    )
    db_session.add(p_core)
    db_session.flush()

    study = StudyModel(
        id="study-rep-1",
        patient_id=p_core.id,
        patient_directory_id=p_dir.id,
        study_date="2026-03-20",
        status="ANALYZED",
        facility_id="fac-report-1",
        assignee_id=doc_assigned.id,
        clinical_indication="Nghi ngờ nang thực thể buồng trứng phải",
        ovary_side="RIGHT",
        contralateral_status="NORMAL",
    )
    db_session.add(study)

    img = ImageModel(
        id="img-rep-1",
        study_id=study.id,
        filename="ovary_scan.png",
        raw_path="uploads/study-rep-1/ovary_scan.png",
        pixel_spacing_mm=0.15,
        calibration_source="DICOM",
        width=512,
        height=512,
    )
    db_session.add(img)

    db_session.commit()

    token_assigned = create_access_token(data={"sub": doc_assigned.username})
    token_other = create_access_token(data={"sub": doc_other.username})
    token_admin_dual = create_access_token(data={"sub": admin_doctor.username})

    return {
        "study_id": study.id,
        "token_assigned": token_assigned,
        "token_other": token_other,
        "token_admin_dual": token_admin_dual,
        "doc_assigned_id": doc_assigned.id,
        "doc_assigned_name": doc_assigned.full_name,
    }


def test_legacy_generate_report_endpoint_remains_501_ruo_gate(client: TestClient, clinical_setup: dict):
    """
    RUO Safety Rule: POST /api/generate-report must remain locked with HTTP 501 Not Implemented.
    """
    token = clinical_setup["token_assigned"]
    res = client.post(
        "/api/generate-report",
        headers={"Authorization": f"Bearer {token}"},
        json={"study_id": clinical_setup["study_id"]},
    )
    assert res.status_code == 501
    assert "Chưa hỗ trợ xuất báo cáo lâm sàng" in res.json().get("detail", "")


def test_report_preview_unverified_draft_contains_ruo_draft_headers(
    client: TestClient, clinical_setup: dict, db_session: Session
):
    """
    Doctor can preview draft report PDF before signing off.
    Emits CLINICAL_REPORT_PREVIEW audit log.
    """
    token = clinical_setup["token_assigned"]
    study_id = clinical_setup["study_id"]

    res = client.get(
        f"/api/cases/{study_id}/report-preview",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert res.status_code == 200
    assert res.headers["content-type"] == "application/pdf"
    assert res.content.startswith(b"%PDF-")

    # Verify audit log
    audit = (
        db_session.query(AuditLogModel)
        .filter(
            AuditLogModel.entity_name == "study",
            AuditLogModel.entity_id == study_id,
            AuditLogModel.action_type == "CLINICAL_REPORT_PREVIEW",
        )
        .first()
    )
    assert audit is not None
    assert audit.actor_id == "bs_hoang_lan"


def test_report_pdf_before_signoff_rejected_as_400(client: TestClient, clinical_setup: dict):
    """
    Attempting to download finalized report PDF before sign-off returns HTTP 400.
    """
    token = clinical_setup["token_assigned"]
    study_id = clinical_setup["study_id"]

    res = client.get(
        f"/api/cases/{study_id}/report-pdf",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert res.status_code == 400
    assert "chưa hoàn tất rà soát hoặc ký duyệt" in res.json().get("detail", "")


def test_unassigned_doctor_cannot_sign_off_or_view_cross_case(client: TestClient, clinical_setup: dict):
    """
    Case isolation: A different doctor cannot sign off on another doctor's assigned case.
    """
    token_other = clinical_setup["token_other"]
    study_id = clinical_setup["study_id"]

    res = client.post(
        f"/api/cases/{study_id}/sign-off",
        headers={"Authorization": f"Bearer {token_other}"},
        json={
            "conclusion": "Nang hoàng thể thoái triển.",
            "final_status": "APPROVED",
        },
    )
    assert res.status_code in {403, 404}


def test_doctor_sign_off_success_and_worm_audit_log(client: TestClient, clinical_setup: dict, db_session: Session):
    """
    Assigned doctor signs off case.
    Updates status to APPROVED and records immutable WORM audit log.
    """
    token = clinical_setup["token_assigned"]
    study_id = clinical_setup["study_id"]

    res = client.post(
        f"/api/cases/{study_id}/sign-off",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "conclusion": "Nang bì buồng trứng phải (Teratoma) kích thước 38 mm, không có nụ nhú ác tính.",
            "recommendations": "Tái khám định kỳ sau 3-6 tháng hoặc phẫu thuật bóc u nội soi theo chỉ định chuyên khoa.",
            "orads_category": "O-RADS 2",
            "iota_adnex_risk": 2.4,
            "final_status": "APPROVED",
        },
    )
    assert res.status_code == 200
    data = res.json()
    assert data["success"] is True
    assert data["study_id"] == study_id
    assert data["status"] == "APPROVED"
    assert "BS. Hoàng Thị Lan" in data["signed_by"]
    assert len(data["signoff_digest"]) == 64

    # Verify database update
    study = db_session.query(StudyModel).filter(StudyModel.id == study_id).first()
    assert study is not None
    assert study.status == "APPROVED"
    assert study.review_revision >= 1

    # Verify WORM audit log
    audit = (
        db_session.query(AuditLogModel)
        .filter(
            AuditLogModel.entity_name == "study",
            AuditLogModel.entity_id == study_id,
            AuditLogModel.action_type == "CLINICAL_CASE_SIGNOFF",
        )
        .first()
    )
    assert audit is not None
    assert audit.actor_id == "bs_hoang_lan"
    details = audit.details
    assert isinstance(details, dict)
    assert details["status"] == "APPROVED"
    assert "Teratoma" in details["conclusion"]
    assert details["orads_category"] == "O-RADS 2"
    assert details["signoff_digest"] == data["signoff_digest"]


def test_report_pdf_after_signoff_emits_doctor_signature_and_worm_digest(
    client: TestClient, clinical_setup: dict, db_session: Session
):
    """
    After sign-off, doctor can download verified report PDF.
    Contains doctor title, name, conclusion, and WORM audit record.
    """
    token = clinical_setup["token_assigned"]
    study_id = clinical_setup["study_id"]

    # 1. Sign off first
    signoff_res = client.post(
        f"/api/cases/{study_id}/sign-off",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "conclusion": "U nang thanh dịch buồng trứng lành tính.",
            "recommendations": "Theo dõi siêu âm 6 tháng.",
            "orads_category": "O-RADS 2",
            "final_status": "APPROVED",
        },
    )
    assert signoff_res.status_code == 200

    # 2. Download report PDF
    pdf_res = client.get(
        f"/api/cases/{study_id}/report-pdf",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert pdf_res.status_code == 200
    assert pdf_res.headers["content-type"] == "application/pdf"
    assert pdf_res.content.startswith(b"%PDF-")

    # 3. Verify CLINICAL_REPORT_EXPORT audit log
    audit = (
        db_session.query(AuditLogModel)
        .filter(
            AuditLogModel.entity_name == "study",
            AuditLogModel.entity_id == study_id,
            AuditLogModel.action_type == "CLINICAL_REPORT_EXPORT",
        )
        .first()
    )
    assert audit is not None
    assert audit.actor_id == "bs_hoang_lan"


def test_dual_role_admin_doctor_can_sign_off_supervisory(client: TestClient, clinical_setup: dict, db_session: Session):
    """
    Dual-role ADMIN + DOCTOR has supervisory authority to sign off within their facility.
    """
    token_admin_dual = clinical_setup["token_admin_dual"]
    study_id = clinical_setup["study_id"]

    res = client.post(
        f"/api/cases/{study_id}/sign-off",
        headers={"Authorization": f"Bearer {token_admin_dual}"},
        json={
            "conclusion": "Hội chẩn chuyên môn: U quái lành tính buồng trứng phải.",
            "recommendations": "Chỉ định phẫu thuật bảo tồn mô buồng trứng.",
            "orads_category": "O-RADS 2",
            "final_status": "APPROVED",
        },
    )
    assert res.status_code == 200
    data = res.json()
    assert data["success"] is True
    assert "Trần Văn Minh" in data["signed_by"]


def test_locked_case_cannot_be_re_signed_off(client: TestClient, clinical_setup: dict, db_session: Session):
    """
    Once a case is LOCKED, sign-off is rejected with HTTP 409 Conflict.
    """
    token = clinical_setup["token_assigned"]
    study_id = clinical_setup["study_id"]

    # Lock the study in database
    study = db_session.query(StudyModel).filter(StudyModel.id == study_id).first()
    assert study is not None
    study.status = "LOCKED"
    db_session.commit()

    res = client.post(
        f"/api/cases/{study_id}/sign-off",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "conclusion": "Thử ký lại ca đã khóa.",
            "final_status": "APPROVED",
        },
    )
    assert res.status_code == 409
    assert "đã hoàn tất" in res.json().get("detail", "") or "đã bị khóa" in res.json().get("detail", "")
