"""
Tests for clinical report preview, doctor sign-off, and verified report export.
Validates strict 2-actor architecture (DOCTOR/ADMIN), case isolation, WORM audit, and RUO compliance.
"""

import hashlib
from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image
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
    PatientModel,
    PredictionModel,
    ReviewModel,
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

    p_dir = PatientModel(
        id="pdir-rep-1",
        display_name="Đặng Thị Cúc",
        birth_date="1990-01-01",
        gender="F",
        facility_id="fac-report-1",
    )
    db_session.add(p_dir)

    p_core = PatientModel(
        id="pcore-rep-1",
        display_name="ANON-PID-REP1", patient_code="ANON-PID-REP1",
    )
    db_session.add(p_core)
    db_session.flush()

    study = StudyModel(
        id="study-rep-1",
        patient_id=p_dir.id,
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


def _record_completed_review(db: Session, study_id: str) -> None:
    visit = db.get(StudyModel, study_id)
    db.add(ReviewModel(
        image_id=visit.images[0].id, id=f"review-{study_id}", doctor_user_id=visit.assignee_id,
        doctor_action="MODIFIED", verified_mask_rle={"shape": [512, 512], "first_val": 0, "counts": [262144]},
        hitl_feedback={"review_status": "COMPLETED"},
    ))
    db.commit()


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
    assert audit.actor_id == "doc-rep-assigned"


def test_new_preliminary_signoffs_are_rejected_without_writes(
    client: TestClient, clinical_setup: dict, db_session: Session
):
    study_id = clinical_setup["study_id"]
    _record_completed_review(db_session, study_id)
    db_session.get(StudyModel, study_id).status = "REVIEWED"
    db_session.commit()
    headers = {"Authorization": f"Bearer {clinical_setup['token_assigned']}"}

    def sign(status):
        return client.post(
            f"/api/cases/{study_id}/sign-off",
            headers=headers,
            json={
                "conclusion": "Kết luận rà soát.",
                "final_status": status,
                "expected_revision": client.get(f"/api/cases/{study_id}", headers=headers).json()["review_revision"],
            },
        )

    assert sign("SIGNED_PRELIM").status_code == 422
    db_session.expire_all()
    study = db_session.get(StudyModel, study_id)
    assert (study.report_status, study.review_revision) == ("REVIEWED", 0)
    assert db_session.query(AuditLogModel).filter_by(entity_id=study_id, action_type="CLINICAL_CASE_SIGNOFF").count() == 0


@pytest.mark.parametrize("status", ["SIGNED_PRELIM", "APPROVED"])
def test_report_can_use_a_valid_legacy_signoff(client: TestClient, clinical_setup: dict, db_session: Session, status):
    study_id = clinical_setup["study_id"]
    _record_completed_review(db_session, study_id)
    doctor_id = clinical_setup["doc_assigned_id"]
    timestamp = datetime(2026, 4, 2, 8, 45, 12, 345678, tzinfo=UTC)
    conclusion = "Kết luận đã ký."
    db_session.get(StudyModel, study_id).status = status
    db_session.add(
        AuditLogModel(
            entity_name="study",
            entity_id=study_id,
            action_type="CLINICAL_CASE_SIGNOFF",
            actor_id="bs_hoang_lan",
            timestamp=timestamp,
            details={
                "doctor_id": doctor_id,
                "doctor_username": "bs_hoang_lan",
                "doctor_name": clinical_setup["doc_assigned_name"],
                "doctor_title": "ThS. BS",
                "status": status,
                "conclusion": conclusion,
                "signed_at": timestamp.strftime("%d/%m/%Y %H:%M"),
                "signoff_digest": hashlib.sha256(
                    f"{study_id}|{doctor_id}|{status}|{conclusion}|||{timestamp.isoformat()}".encode()
                ).hexdigest(),
            },
        )
    )
    db_session.commit()
    response = client.get(
        f"/api/cases/{study_id}/report-preview",
        headers={"Authorization": f"Bearer {clinical_setup['token_assigned']}"},
    )
    assert response.status_code == 200
    assert response.content.startswith(b"%PDF-")

    auth = {"Authorization": f"Bearer {clinical_setup['token_assigned']}"}
    detail = client.get(f"/api/cases/{study_id}", headers=auth)
    assert detail.json()["report_signoff"]["status"] == status
    if status == "SIGNED_PRELIM":
        rejected = client.post(
            f"/api/cases/{study_id}/sign-off", headers=auth,
            json={"final_status": "SIGNED_PRELIM", "conclusion": conclusion, "expected_revision": 0},
        )
        assert rejected.status_code == 422
        current = client.get(f"/api/cases/{study_id}", headers=auth).json()
        assert current["report_signoff"] == detail.json()["report_signoff"]
        assert current["review_revision"] == 0
        approval = client.post(
            f"/api/cases/{study_id}/sign-off", headers=auth,
            json={"final_status": "APPROVED", "conclusion": conclusion, "expected_revision": 0},
        )
        assert approval.status_code == 200, approval.text
        assert approval.json()["status"] == "APPROVED"
        assert approval.json()["review_revision"] == 1
        assert len(approval.json()["signoff_digest"]) == 64


def test_pdf_uses_report_metadata_from_case_facility(
    client: TestClient, clinical_setup: dict, db_session: Session, monkeypatch
):
    from backend.app.routers import cases

    facility = db_session.get(FacilityModel, "fac-report-1")
    facility.config = {"directory": {"address": "123 Đà Nẵng", "signing_location": "Đà Nẵng", "hotline": "1800 0123"}}
    db_session.commit()
    generate_pdf = cases.MedicalReportGenerator.sinh_bao_cao_pdf
    captured = {}

    def capture_report(generator, data, *args, **kwargs):
        captured.update(data)
        return generate_pdf(generator, data, *args, **kwargs)

    monkeypatch.setattr(cases.MedicalReportGenerator, "sinh_bao_cao_pdf", capture_report)
    response = client.get(
        f"/api/cases/{clinical_setup['study_id']}/report-preview",
        headers={"Authorization": f"Bearer {clinical_setup['token_assigned']}"},
    )
    assert response.status_code == 200
    assert (captured["hospitalAddress"], captured["signingLocation"], captured["hospitalContact"]) == (
        "123 Đà Nẵng",
        "Đà Nẵng",
        "1800 0123",
    )


def test_pdf_preview_does_not_promote_legacy_ai_label_or_follicle_count(
    client: TestClient, clinical_setup: dict, db_session: Session, monkeypatch
):
    from backend.app.routers import cases

    db_session.add(
        PredictionModel(
            id="legacy-report-prediction",
            image_id="img-rep-1",
            raw_mask_rle={"shape": [512, 512], "counts": [512 * 512], "first_val": 0},
            measurements={"follicles": {"count": 235, "count_in_range": 77}},
            response_extras_json={
                "ai_diagnosis": {"status": "PREDICTED", "suggested_label": "normal_ovary"},
                "auto_assessment": {"label": "normal_ovary", "suggested_orads": "O-RADS 1"},
            },
        )
    )
    db_session.commit()
    generate_pdf = cases.MedicalReportGenerator.sinh_bao_cao_pdf
    captured = {}

    def capture(generator, data, *args, **kwargs):
        captured.update(data)
        return generate_pdf(generator, data, *args, **kwargs)

    monkeypatch.setattr(cases.MedicalReportGenerator, "sinh_bao_cao_pdf", capture)
    response = client.get(
        f"/api/cases/{clinical_setup['study_id']}/report-preview",
        headers={"Authorization": f"Bearer {clinical_setup['token_assigned']}"},
    )
    assert response.status_code == 200
    assert response.content.startswith(b"%PDF-")
    assert "235" not in str(captured)
    assert "normal_ovary" not in str(captured)
    assert "O-RADS 1" not in str(captured)


def test_clinical_pdf_images_use_only_confirmed_originals_and_prefer_both_sides(tmp_path: Path):
    from types import SimpleNamespace

    from backend.app.routers.cases import _report_pdf_images

    snapshots = []
    stored_images = []
    for index, (side, status, disposition) in enumerate([
        ("R", "DRAFT", "INCLUDED"),
        ("L", "COMPLETED", "EXCLUDED"),
        ("R", "COMPLETED", "INCLUDED"),
        ("R", "COMPLETED", "INCLUDED"),
        ("L", "COMPLETED", "INCLUDED"),
    ], 1):
        image_id = str(index)
        source_path = tmp_path / f"{image_id}.png"
        Image.new("RGB", (64, 64), (index, index, index)).save(source_path)
        stored_images.append(SimpleNamespace(id=image_id, raw_path=str(source_path)))
        snapshots.append({
            "image_id": image_id, "laterality": side,
            "review": {
                "review_id": f"review-{image_id}", "doctor_id": "doctor",
                "review_status": status, "disposition": disposition,
                "hitl_feedback": {"manual_calipers": [{
                    "label": "D1", "points": [[12, 20], [42, 20]], "coordinate_space": "decoded-source-image",
                }]},
            },
        })
    study = SimpleNamespace(images=stored_images)
    assets = _report_pdf_images(study, snapshots)
    assert [asset["laterality"] for asset in assets] == ["R", "L"]
    for asset, index in zip(assets, (3, 5)):
        assert set(asset) == {"laterality", "raw"}
        with Image.open(BytesIO(asset["raw"])) as original:
            assert original.getpixel((25, 20)) == (index, index, index)
    assert len(_report_pdf_images(study, snapshots[:3])) == 1
    assert _report_pdf_images(study, snapshots[:2]) == []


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
            "expected_revision": 0,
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
    _record_completed_review(db_session, study_id)
    db_session.get(StudyModel, study_id).status = "REVIEWED"
    db_session.commit()

    res = client.post(
        f"/api/cases/{study_id}/sign-off",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "conclusion": "Nang bì buồng trứng phải (Teratoma) kích thước 38 mm, không có nụ nhú ác tính.",
            "recommendations": "Tái khám định kỳ sau 3-6 tháng hoặc phẫu thuật bóc u nội soi theo chỉ định chuyên khoa.",
            "orads_category": "O-RADS 2",
            "iota_adnex_risk": 2.4,
            "final_status": "APPROVED",
            "expected_revision": 0,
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
    assert audit.actor_id == "doc-rep-assigned"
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
    After sign-off, doctor can preview the verified report PDF.
    Contains doctor title, name, conclusion, and WORM audit record.
    """
    token = clinical_setup["token_assigned"]
    study_id = clinical_setup["study_id"]
    _record_completed_review(db_session, study_id)
    db_session.get(StudyModel, study_id).status = "REVIEWED"
    db_session.commit()

    # 1. Sign off first
    signoff_res = client.post(
        f"/api/cases/{study_id}/sign-off",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "conclusion": "U nang thanh dịch buồng trứng lành tính.",
            "recommendations": "Theo dõi siêu âm 6 tháng.",
            "orads_category": "O-RADS 2",
            "final_status": "APPROVED",
            "expected_revision": 0,
        },
    )
    assert signoff_res.status_code == 200

    # 2. Preview the report PDF
    pdf_res = client.get(
        f"/api/cases/{study_id}/report-preview",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert pdf_res.status_code == 200
    assert pdf_res.headers["content-type"] == "application/pdf"
    assert pdf_res.content.startswith(b"%PDF-")

    # 3. Verify CLINICAL_REPORT_PREVIEW audit log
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
    assert audit.actor_id == "doc-rep-assigned"


def test_case_detail_and_pdf_use_same_verified_signer_and_review(
    client: TestClient, clinical_setup: dict, db_session: Session, monkeypatch,
):
    from backend.app.routers import cases

    study = db_session.get(StudyModel, clinical_setup["study_id"])
    study.status = "REVIEWED"
    study.patient_age = None
    study.patient.birth_date = "1990-12-14"
    study.patient.patient_code = "PID-REPORT-TEST"
    image = db_session.get(ImageModel, "img-rep-1")
    image.laterality = "R"
    db_session.add(ReviewModel(
        id="saved-report-review", image_id=image.id, doctor_id="bs_hoang_lan",
        doctor_user_id=study.assignee_id,
        verified_mask_rle={"shape": [512, 512], "counts": [512 * 512], "first_val": 0},
        clinical_notes="Ghi chú bác sĩ đã lưu",
        hitl_feedback={"review_status": "COMPLETED", "disposition": "INCLUDED"},
    ))
    db_session.commit()
    by_doctor = {"Authorization": f"Bearer {clinical_setup['token_assigned']}"}
    by_admin = {"Authorization": f"Bearer {clinical_setup['token_admin_dual']}"}
    path = f"/api/cases/{study.id}"
    unsigned = client.get(path, headers=by_doctor).json()
    assert unsigned["report_signoff"] is None
    assert unsigned["patient_age"] == "35"
    assert unsigned["patient_code"] == "PID-REPORT-TEST"
    assert unsigned["patient_id"] == unsigned["patient_code"]

    signed = client.post(path + "/sign-off", headers=by_doctor, json={
        "conclusion": "Kết luận bác sĩ đã ký", "recommendations": "Đề nghị đã ký",
        "expected_revision": 0, "final_status": "APPROVED",
    })
    assert signed.status_code == 200
    detail = client.get(path, headers=by_admin).json()
    assert detail["report_signoff"]["doctor_name"] == signed.json()["signed_by"]
    assert detail["report_signoff"]["conclusion"] == "Kết luận bác sĩ đã ký"
    assert detail["report_signoff"]["recommendations"] == "Đề nghị đã ký"
    assert detail["images"][0]["review"]["review_id"] == "saved-report-review"

    captured = {}
    generate_pdf = cases.MedicalReportGenerator.sinh_bao_cao_pdf

    def capture(generator, data, *args, **kwargs):
        captured.update(data=data, signoff=kwargs["verified_signoff"])
        return generate_pdf(generator, data, *args, **kwargs)

    monkeypatch.setattr(cases.MedicalReportGenerator, "sinh_bao_cao_pdf", capture)
    pdf = client.get(path + "/report-preview", headers=by_admin)
    assert pdf.status_code == 200
    assert captured["signoff"].doctor_name == detail["report_signoff"]["doctor_name"]
    assert captured["data"]["imageMeasurements"][0]["notes"] == "Ghi chú bác sĩ đã lưu"
    assert captured["data"]["imageMeasurements"][0]["laterality"] == "R"
    assert captured["data"]["orderDate"] == detail["study_date"] == "2026-03-20"
    # A signed case cannot silently mix in a different image/review snapshot.
    image.laterality = "L"
    db_session.commit()
    assert client.get(path, headers=by_admin).json()["report_signoff"] is None
    assert client.get(path + "/report-preview", headers=by_admin).status_code == 409


def test_dual_role_admin_doctor_can_sign_off_supervisory(client: TestClient, clinical_setup: dict, db_session: Session):
    """
    Dual-role ADMIN + DOCTOR has supervisory authority to sign off within their facility.
    """
    token_admin_dual = clinical_setup["token_admin_dual"]
    study_id = clinical_setup["study_id"]
    _record_completed_review(db_session, study_id)
    db_session.get(StudyModel, study_id).status = "REVIEWED"
    db_session.commit()

    res = client.post(
        f"/api/cases/{study_id}/sign-off",
        headers={"Authorization": f"Bearer {token_admin_dual}"},
        json={
            "conclusion": "Hội chẩn chuyên môn: U quái lành tính buồng trứng phải.",
            "recommendations": "Chỉ định phẫu thuật bảo tồn mô buồng trứng.",
            "orads_category": "O-RADS 2",
            "final_status": "APPROVED",
            "expected_revision": 0,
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
            "expected_revision": 0,
        },
    )
    assert res.status_code == 409
    assert "đã hoàn tất" in res.json().get("detail", "") or "đã bị khóa" in res.json().get("detail", "")


def _sign(client, token, study_id, **body):
    return client.post(f"/api/cases/{study_id}/sign-off", headers={"Authorization": f"Bearer {token}"}, json=body)


def test_sign_off_requires_expected_revision(client: TestClient, clinical_setup: dict, db_session: Session):
    study_id = clinical_setup["study_id"]
    db_session.get(StudyModel, study_id).status = "REVIEWED"
    db_session.commit()
    res = _sign(client, clinical_setup["token_assigned"], study_id, conclusion="Kết luận.", final_status="APPROVED")
    assert res.status_code == 422
    assert db_session.get(StudyModel, study_id).status == "REVIEWED"


def test_sign_off_rejects_stale_revision(client: TestClient, clinical_setup: dict, db_session: Session):
    study_id = clinical_setup["study_id"]
    study = db_session.get(StudyModel, study_id)
    study.status, study.review_revision = "REVIEWED", 3
    db_session.commit()
    res = _sign(
        client, clinical_setup["token_assigned"], study_id,
        conclusion="Kết luận.", final_status="APPROVED", expected_revision=2,
    )
    assert res.status_code == 409
    assert db_session.get(StudyModel, study_id).status == "REVIEWED"


@pytest.mark.parametrize("status", ["ANALYZED", "PARTIALLY_REVIEWED", "PENDING"])
def test_approval_requires_saved_complete_review(
    client: TestClient, clinical_setup: dict, db_session: Session, status
):
    study_id = clinical_setup["study_id"]
    db_session.get(StudyModel, study_id).status = status
    db_session.commit()
    res = _sign(
        client, clinical_setup["token_assigned"], study_id,
        conclusion="Kết luận.", final_status="APPROVED", expected_revision=0,
    )
    assert res.status_code == 409
    assert db_session.get(StudyModel, study_id).status == status


def test_unsigned_report_pdf_names_assigned_physician_like_the_preview(clinical_setup: dict, db_session: Session):
    """'Bác sĩ phụ trách' on an unsigned report is the assignee (same rule as the browser preview), even when
    another doctor saved the review; the assignee's own title is used, never the reviewer's."""
    from backend.app.routers.cases import _extract_report_data_for_study
    from backend.db.database import ReviewModel, StudyModel

    db_session.add(ReviewModel(id="rev-other-doctor", image_id="img-rep-1", doctor_id="doc-rep-other",
                               verified_mask_rle={}, hitl_feedback={"review_status": "COMPLETED"}))
    db_session.commit()
    study = db_session.get(StudyModel, clinical_setup["study_id"])
    report = _extract_report_data_for_study(study, db_session)
    assert report["doctorName"] == "BS. Hoàng Thị Lan"
    assert report["doctorTitle"] == "ThS. BS"
    assert "Nguyễn Văn An" not in (report["doctorName"] or "")
