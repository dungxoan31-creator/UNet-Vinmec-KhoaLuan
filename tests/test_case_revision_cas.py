from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.app.main import app
from backend.db.database import AuditLogModel, Base, ImageModel, PatientModel, SessionLocal, StudyModel, UserModel
from backend.services.case_lease_service import chiem_giu_quyen_giu_ca_benh
from tests.helpers.fixture_factory import create_test_image


@pytest.fixture
def revision_lease_database(tmp_path):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'revision-lease.sqlite3'}",
        connect_args={"check_same_thread": False, "timeout": 10},
    )
    Base.metadata.create_all(engine)
    test_session = sessionmaker(bind=engine, autoflush=False)
    with test_session() as db:
        db.add(UserModel(id="revision-doctor", username="revision-doctor", full_name="Doctor", role="DOCTOR"))
        db.add(PatientModel(id="revision-patient", anonymized_pid="SYN-REVISION", age_bucket="40-49"))
        db.add(
            StudyModel(
                id="revision-study",
                patient_id="revision-patient",
                study_code="REVISION-1",
                study_date="2026-11-09",
                status="PENDING",
                review_revision=0,
            )
        )
        db.commit()
    try:
        yield test_session
    finally:
        engine.dispose()


def _chiem_giu_quyen_giu_ban_sua_doi(test_session, token_quyen_giu=None):
    with test_session() as db:
        user = db.get(UserModel, "revision-doctor")
        return chiem_giu_quyen_giu_ca_benh(
            db,
            "revision-study",
            user,
            "revision-tab-00000001",
            "revision-page-00000001",
            token_quyen_giu,
        )


def test_new_lease_returns_current_review_revision(revision_lease_database):
    response = _chiem_giu_quyen_giu_ban_sua_doi(revision_lease_database)

    assert response.get("expected_review_revision") == 0


def test_renewed_lease_returns_current_review_revision(revision_lease_database):
    first = _chiem_giu_quyen_giu_ban_sua_doi(revision_lease_database)
    with revision_lease_database() as db:
        study = db.get(StudyModel, "revision-study")
        study.review_revision = 5
        db.commit()

    renewed = _chiem_giu_quyen_giu_ban_sua_doi(revision_lease_database, first["lease_token"])

    assert renewed.get("expected_review_revision") == 5


def _reserved_case(client):
    response = client.post(
        "/api/cases",
        json={"study_date": "2026-11-09T10:15", "active_ovary_side": "UNKNOWN"},
        headers={"Idempotency-Key": str(uuid4())},
    )
    assert response.status_code == 200, response.text
    return response.json()


def _headers_ben_tiep_nhan(client, ma_ca_chup, quyen_giu_ca_benh_dang_hoat_dong):
    lease = quyen_giu_ca_benh_dang_hoat_dong(client, ma_ca_chup)
    return {
        "X-Case-Lease-Token": lease["lease_token"],
        "X-Case-Page-Instance-Id": lease["page_instance_id"],
    }


def test_intake_sides_requires_expected_revision(doctor_access, active_case_lease):
    with TestClient(app) as client:
        case = _reserved_case(client)
        response = client.put(
            f"/api/cases/{case['study_id']}/intake-sides",
            json={"active_ovary_side": "LEFT", "contralateral_status": "NOT_VISUALIZED"},
            headers=_headers_ben_tiep_nhan(client, case["study_id"], active_case_lease),
        )

    assert response.status_code == 422, response.text


def test_intake_sides_stale_revision_has_no_partial_side_effects(doctor_access, active_case_lease):
    with TestClient(app) as client:
        case = _reserved_case(client)
        headers = _headers_ben_tiep_nhan(client, case["study_id"], active_case_lease)
        response = client.put(
            f"/api/cases/{case['study_id']}/intake-sides",
            json={
                "active_ovary_side": "LEFT",
                "contralateral_status": "NOT_VISUALIZED",
                "expected_revision": 1,
            },
            headers=headers,
        )

    assert response.status_code == 409, response.text
    with SessionLocal() as db:
        study = db.get(StudyModel, case["study_id"])
        audit_count = db.query(AuditLogModel).filter_by(
            entity_id=case["study_id"], action_type="INTAKE_SIDES_UPDATED"
        ).count()
        assert study is not None
        assert (study.ovary_side, study.contralateral_status, study.review_revision) == ("UNKNOWN", "UNKNOWN", 0)
        assert audit_count == 0


def test_intake_sides_current_revision_advances_with_update(doctor_access, active_case_lease):
    with TestClient(app) as client:
        case = _reserved_case(client)
        response = client.put(
            f"/api/cases/{case['study_id']}/intake-sides",
            json={
                "active_ovary_side": "LEFT",
                "contralateral_status": "NOT_VISUALIZED",
                "expected_revision": 0,
            },
            headers=_headers_ben_tiep_nhan(client, case["study_id"], active_case_lease),
        )

    assert response.status_code == 200, response.text
    assert response.json()["review_revision"] == 1


def _ca_benh_hieu_chuan(client):
    case = _reserved_case(client)
    image_id = "revision-image-" + uuid4().hex
    with SessionLocal() as db:
        create_test_image(db, case["study_id"], ma_anh=image_id)
    return case, image_id


def test_calibration_requires_expected_revision(doctor_access, active_case_lease):
    with TestClient(app) as client:
        case, image_id = _ca_benh_hieu_chuan(client)
        response = client.post(
            f"/api/images/{image_id}/calibrate?pixel_spacing_mm=0.4",
            headers=_headers_ben_tiep_nhan(client, case["study_id"], active_case_lease),
        )

    assert response.status_code == 422, response.text
    with SessionLocal() as db:
        study = db.get(StudyModel, case["study_id"])
        image = db.get(ImageModel, image_id)
        audit_count = db.query(AuditLogModel).filter_by(
            entity_id=image_id, action_type="CALIBRATE_SPACING"
        ).count()
        assert study is not None and image is not None
        assert study.review_revision == 0
        assert image.pixel_spacing_mm is None
        assert audit_count == 0


def test_calibration_stale_revision_has_no_partial_side_effects(doctor_access, active_case_lease):
    with TestClient(app) as client:
        case, image_id = _ca_benh_hieu_chuan(client)
        headers = _headers_ben_tiep_nhan(client, case["study_id"], active_case_lease)
        headers["X-Case-Expected-Revision"] = "1"
        response = client.post(
            f"/api/images/{image_id}/calibrate?pixel_spacing_mm=0.4",
            headers=headers,
        )

    assert response.status_code == 409, response.text
    with SessionLocal() as db:
        study = db.get(StudyModel, case["study_id"])
        image = db.get(ImageModel, image_id)
        audit_count = db.query(AuditLogModel).filter_by(
            entity_id=image_id, action_type="CALIBRATE_SPACING"
        ).count()
        assert study is not None and image is not None
        assert study.review_revision == 0
        assert image.pixel_spacing_mm is None
        assert audit_count == 0


def test_calibration_current_revision_advances_with_update(doctor_access, active_case_lease):
    with TestClient(app) as client:
        case, image_id = _ca_benh_hieu_chuan(client)
        headers = _headers_ben_tiep_nhan(client, case["study_id"], active_case_lease)
        headers["X-Case-Expected-Revision"] = "0"
        response = client.post(
            f"/api/images/{image_id}/calibrate?pixel_spacing_mm=0.4",
            headers=headers,
        )

    assert response.status_code == 200, response.text
    assert response.json()["review_revision"] == 1
    with SessionLocal() as db:
        study = db.get(StudyModel, case["study_id"])
        image = db.get(ImageModel, image_id)
        audit_count = db.query(AuditLogModel).filter_by(
            entity_id=image_id, action_type="CALIBRATE_SPACING"
        ).count()
        assert study is not None and image is not None
        assert study.review_revision == 1
        assert image.pixel_spacing_mm == pytest.approx(0.4)
        assert audit_count == 1
