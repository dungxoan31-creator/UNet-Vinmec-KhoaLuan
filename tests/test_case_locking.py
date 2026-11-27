from datetime import UTC, datetime
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from backend.app.main import app
from backend.app.security import create_access_token
from backend.db.database import (
    AuditLogModel,
    Base,
    CaseLeaseModel,
    FacilityModel,
    ImageModel,
    PatientModel,
    ReviewModel,
    StudyModel,
    UserModel,
    lay_db,
)


@pytest.fixture
def case_locking_env(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_JWT_SECRET", "isolated-case-locking-test-secret-123456")
    db_path = tmp_path / "case_locking_test.sqlite3"
    engine = create_engine(
        f"sqlite:///{db_path}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)

    with Session(engine) as db:
        fac = FacilityModel(id="FAC-LOCK-1", facility_code="FAC-LOCK", name="Hospital 1", is_active=True)
        fac_other = FacilityModel(id="FAC-LOCK-2", facility_code="FAC-LOCK-2", name="Hospital 2", is_active=True)
        doctor = UserModel(
            id="doc-1",
            full_name="Dr. Lock",
            role="DOCTOR",
            facility_id="FAC-LOCK-1",
            is_active=True,
        )
        doctor_other_facility = UserModel(
            id="doc-2",
            full_name="Dr. Other",
            role="DOCTOR",
            facility_id="FAC-LOCK-2",
            is_active=True,
        )
        admin = UserModel(
            id="admin-1",
            full_name="Admin User",
            role="ADMIN",
            facility_id="FAC-LOCK-1",
            is_active=True,
        )
        db.add_all([fac, fac_other, doctor, doctor_other_facility, admin])
        db.commit()

    def temporary_db():
        with Session(engine) as db:
            yield db

    app.dependency_overrides[lay_db] = temporary_db
    client = TestClient(app)

    token_doctor = create_access_token(data={"sub": "doc-1", "uid": "doc-1", "role": "DOCTOR", "facility_id": "FAC-LOCK-1"})
    token_doctor_other = create_access_token(
        data={"sub": "doc-2", "uid": "doc-2", "role": "DOCTOR", "facility_id": "FAC-LOCK-2"}
    )
    token_admin = create_access_token(data={"sub": "admin-1", "uid": "admin-1", "role": "ADMIN", "facility_id": "FAC-LOCK-1"})

    yield {
        "engine": engine,
        "client": client,
        "token_doctor": token_doctor,
        "token_doctor_other": token_doctor_other,
        "token_admin": token_admin,
    }

    app.dependency_overrides.pop(lay_db, None)


def _seed_study(engine, *, study_id="study-lock-test", status="REVIEWED", with_images=True, facility_id="FAC-LOCK-1"):
    with Session(engine) as db:
        uid = uuid4().hex[:8]
        pat_dir = PatientModel(
            id=f"pat-dir-{uid}",
            facility_id=facility_id,
            display_name="Nguyen Thi Test",
            birth_date="1995-01-01",
            phone="0901234567",
            gender="female",
            is_active=True,
            version=1,
        )
        db.add(pat_dir)

        pat = PatientModel(
            id=f"pat-{uid}",
            facility_id=facility_id,
            display_name=f"anon-pid-{uid}", patient_code=f"anon-pid-{uid}",
        )
        db.add(pat)

        study = StudyModel(
            id=study_id,
            patient_id=pat_dir.id,
            assignee_id="doc-1",
            facility_id=facility_id,
            study_date="2026-11-14",
            status=status,
            exam_status="COMPLETED",
            ovary_side="LEFT",
            review_revision=1,
        )
        db.add(study)

        if with_images:
            img = ImageModel(
                id=f"img-lock-{uid}",
                study_id=study.id,
                filename="test.png",
                raw_path="mock/path.png",
                laterality="L",
            )
            db.add(img)

            rev = ReviewModel(
                id=f"rev-lock-{uid}",
                image_id=img.id,
                doctor_id="doc-1",
                doctor_action="ACCEPTED_RAW",
                verified_mask_rle={"counts": [512 * 512], "shape": [512, 512], "first_val": 0},
                hitl_feedback={"review_status": "COMPLETED"},
            )
            db.add(rev)

        db.commit()


def test_doctor_can_lock_reviewed_case(case_locking_env):
    env = case_locking_env
    _seed_study(env["engine"], study_id="study-lock-ok", status="REVIEWED")

    headers = {"Authorization": f"Bearer {env['token_doctor']}"}
    response = env["client"].post("/api/cases/study-lock-ok/lock", headers=headers)
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["study_id"] == "study-lock-ok"
    assert data["status"] == "LOCKED"
    assert data["locked_by"] == "Dr. Lock"
    assert "khóa hồ sơ" in data["message"].lower()

    # Verify database state
    with Session(env["engine"]) as db:
        study = db.query(StudyModel).filter(StudyModel.id == "study-lock-ok").first()
        assert study is not None
        assert study.status == "LOCKED"

        assert study.visit_updated_at is not None

        # Check Audit Log
        audit = (
            db.query(AuditLogModel)
            .filter(
                AuditLogModel.entity_name == "study",
                AuditLogModel.entity_id == "study-lock-ok",
                AuditLogModel.action_type == "CASE_LOCKED",
            )
            .first()
        )
        assert audit is not None
        assert audit.actor_id == "doc-1"


def test_non_doctor_cannot_lock_case(case_locking_env):
    env = case_locking_env
    _seed_study(env["engine"], study_id="study-lock-auth", status="REVIEWED")

    # Admin cannot lock (2-Actor model: only DOCTOR has clinical review/lock authority)
    admin_headers = {"Authorization": f"Bearer {env['token_admin']}"}
    response_admin = env["client"].post("/api/cases/study-lock-auth/lock", headers=admin_headers)
    assert response_admin.status_code == 403, response_admin.text

    # Doctor from another facility cannot lock (Tenant isolation)
    other_headers = {"Authorization": f"Bearer {env['token_doctor_other']}"}
    response_other = env["client"].post("/api/cases/study-lock-auth/lock", headers=other_headers)
    assert response_other.status_code in {403, 404}, response_other.text


def test_cannot_lock_unreviewed_or_empty_case(case_locking_env):
    env = case_locking_env
    headers = {"Authorization": f"Bearer {env['token_doctor']}"}

    # 1. Empty case (no images)
    _seed_study(env["engine"], study_id="study-empty", status="PENDING", with_images=False)
    resp_empty = env["client"].post("/api/cases/study-empty/lock", headers=headers)
    assert resp_empty.status_code == 422, resp_empty.text

    # 2. Unreviewed case
    _seed_study(env["engine"], study_id="study-unreviewed", status="PENDING", with_images=True)
    resp_unreviewed = env["client"].post("/api/cases/study-unreviewed/lock", headers=headers)
    assert resp_unreviewed.status_code == 422, resp_unreviewed.text


def test_locked_case_is_immutable(case_locking_env):
    env = case_locking_env
    _seed_study(env["engine"], study_id="study-locked-immutable", status="LOCKED")

    with Session(env["engine"]) as db:
        img = db.query(ImageModel).filter(ImageModel.study_id == "study-locked-immutable").first()
        assert img is not None
        img_id = img.id

    headers = {"Authorization": f"Bearer {env['token_doctor']}"}

    # 1. Attempt batch review -> 409 Conflict
    batch_payload = {
        "study_id": "study-locked-immutable",
        "expected_revision": 1,
        "request_id": str(uuid4()),
        "reviews": [
            {
                "image_id": img_id,
                "study_id": "study-locked-immutable",
                "expected_revision": 1,
                "request_id": str(uuid4()),
                "verified_mask_rle": {
                    "shape": [512, 512],
                    "counts": [512 * 512],
                    "first_val": 0,
                },
            }
        ],
    }
    resp_batch = env["client"].post("/api/reviews/batch", headers=headers, json=batch_payload)
    assert resp_batch.status_code == 409, resp_batch.text


def test_case_locking_revokes_leases(case_locking_env):
    env = case_locking_env
    _seed_study(env["engine"], study_id="study-lease-test", status="REVIEWED")

    now = datetime.now(UTC)
    # Add an active lease in database
    with Session(env["engine"]) as db:
        lease = CaseLeaseModel(
            study_id="study-lease-test",
            owner_user_id="doc-1",
            tab_id="tab-1234567890123456",
            page_instance_id="page-1234567890123456",
            token_hash="mock-token-hash",
            acquired_at=now,
            expires_at=now,
        )
        db.add(lease)
        db.commit()

    headers = {"Authorization": f"Bearer {env['token_doctor']}"}
    response = env["client"].post("/api/cases/study-lease-test/lock", headers=headers)
    assert response.status_code == 200, response.text

    # Verify lease was revoked
    with Session(env["engine"]) as db:
        remaining_leases = db.query(CaseLeaseModel).filter(CaseLeaseModel.study_id == "study-lease-test").all()
        assert len(remaining_leases) == 0


def test_lock_requires_completed_exam_so_case_cannot_be_stuck(case_locking_env):
    # LOCKED blocks every /exam-status transition, so locking an open exam would leave it IN_PROGRESS forever.
    env = case_locking_env
    _seed_study(env["engine"], study_id="study-lock-open-exam", status="REVIEWED")
    with Session(env["engine"]) as db:
        db.get(StudyModel, "study-lock-open-exam").exam_status = "IN_PROGRESS"
        db.commit()

    headers = {"Authorization": f"Bearer {env['token_doctor']}"}
    response = env["client"].post("/api/cases/study-lock-open-exam/lock", headers=headers)
    assert response.status_code == 409, response.text
    with Session(env["engine"]) as db:
        study = db.get(StudyModel, "study-lock-open-exam")
        assert (study.exam_status, study.report_status) == ("IN_PROGRESS", "REVIEWED")
        assert not db.query(AuditLogModel).filter_by(entity_id=study.id, action_type="CASE_LOCKED").count()


@pytest.mark.parametrize("visit_prefix", ["/api/v1", ""])  # legacy alias shares the handler
def test_doctor_can_lock_reviewed_visit_by_visit_code(case_locking_env, visit_prefix):
    env = case_locking_env
    study_id = f"study-visit-lock-{len(visit_prefix)}"
    visit_code = "731" + str(len(visit_prefix)).zfill(3)
    _seed_study(env["engine"], study_id=study_id, status="REVIEWED")
    with Session(env["engine"]) as db:
        db.get(StudyModel, study_id).visit_no = visit_code
        db.commit()

    headers = {"Authorization": f"Bearer {env['token_doctor']}"}
    admin = env["client"].post(f"{visit_prefix}/visits/{visit_code}/lock",
                               headers={"Authorization": f"Bearer {env['token_admin']}"})
    assert admin.status_code == 403, admin.text
    with Session(env["engine"]) as db:
        assert db.get(StudyModel, study_id).status == "REVIEWED"

    response = env["client"].post(f"{visit_prefix}/visits/{visit_code}/lock", headers=headers)
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["id"] == study_id and data["visit_code"] == visit_code
    assert data["is_locked"] is True

    with Session(env["engine"]) as db:
        assert db.get(StudyModel, study_id).status == "LOCKED"
        audits = db.query(AuditLogModel).filter_by(entity_id=study_id, action_type="CASE_LOCKED").all()
        assert [a.actor_id for a in audits] == ["doc-1"]
