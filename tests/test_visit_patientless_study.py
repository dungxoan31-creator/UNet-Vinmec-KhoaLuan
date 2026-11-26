import os

os.environ.setdefault("APP_JWT_SECRET", "test-secret-at-least-32-chars-long-12345")

import uuid

import pytest
from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.security import create_access_token
from backend.db.database import (
    FacilityModel,
    SessionLocal,
    StudyModel,
    UserModel,
    UserRoleGrantModel,
)
from backend.services.patient_identity import ma_bam_cccd


@pytest.fixture
def visit_sync_env():
    prefix = uuid.uuid4().hex[:8]
    test_db = SessionLocal()

    fac = FacilityModel(
        id=f"FAC-VS-{prefix}",
        name=f"Facility Sync {prefix}",
        facility_code=f"FVS-{prefix}",
        is_active=True,
    )
    test_db.add(fac)
    test_db.commit()

    doc = UserModel(
        id=f"doc-vs-{prefix}",
        full_name="Dr. Sync",
        role="DOCTOR",
        facility_id=fac.id,
        is_active=True,
    )
    test_db.add(doc)
    test_db.add(UserRoleGrantModel(user_id=doc.id, role="DOCTOR"))
    test_db.commit()

    token_doc = create_access_token({"sub": doc.id, "uid": doc.id, "role": "DOCTOR", "facility_id": fac.id})

    client = TestClient(app)
    try:
        yield {
            "client": client,
            "fac": fac,
            "doc": doc,
            "token_doc": token_doc,
            "db": test_db,
            "prefix": prefix,
        }
    finally:
        test_db.close()


def test_visit_for_patientless_study_with_pid(visit_sync_env):
    """Linking visit with PID to a patientless study assigns the same PatientModel to both atomically."""
    client = visit_sync_env["client"]
    db = visit_sync_env["db"]
    fac = visit_sync_env["fac"]
    token_doc = visit_sync_env["token_doc"]
    prefix = visit_sync_env["prefix"]

    from backend.db.database import PatientModel

    db.add(PatientModel(id=f'patient-{prefix}', facility_id=fac.id, patient_code=f'PATIENT-{prefix}-1'))
    # Create patientless study
    study = StudyModel(
        id=f"study-pl-1-{prefix}",
        study_date="2026-11-01",
        facility_id=fac.id,
        assignee_id=visit_sync_env["doc"].id,
        patient_id=None,
        status="PENDING",
    )
    db.add(study)
    db.commit()

    resp = client.post(
        "/api/v1/visits",
        headers={"Authorization": f"Bearer {token_doc}"},
        json={
            "facility_id": fac.id,
            "study_id": study.id,
            "patient_id": f"PATIENT-{prefix}-1",
        },
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()

    assert data["id"] == study.id
    assert data["visit_no"] == study.visit_no
    assert data["patient_linked"] is True
    db.refresh(study)
    assert study.patient_id is not None


def test_visit_for_patientless_study_without_pid(visit_sync_env):
    """Linking visit without PID to a patientless study keeps both patientless."""
    client = visit_sync_env["client"]
    db = visit_sync_env["db"]
    fac = visit_sync_env["fac"]
    token_doc = visit_sync_env["token_doc"]
    prefix = visit_sync_env["prefix"]

    study = StudyModel(
        id=f"study-pl-2-{prefix}",
        study_date="2026-11-01",
        facility_id=fac.id,
        assignee_id=visit_sync_env["doc"].id,
        patient_id=None,
        status="PENDING",
    )
    db.add(study)
    db.commit()

    resp = client.post(
        "/api/v1/visits",
        headers={"Authorization": f"Bearer {token_doc}"},
        json={
            "facility_id": fac.id,
            "study_id": study.id,
            "patient_id": None,
        },
    )
    assert resp.status_code == 201, resp.text

    db.refresh(study)
    assert study.patient_id is None
    assert resp.json()["id"] == study.id
    assert resp.json()["visit_no"] == study.visit_no
    assert resp.json()["patient_linked"] is False


def test_visit_for_study_with_existing_patient_hmac_validation(visit_sync_env):
    """When study already has a patient, valid PID matches via HMAC; conflicting PID raises 422."""
    client = visit_sync_env["client"]
    db = visit_sync_env["db"]
    fac = visit_sync_env["fac"]
    token_doc = visit_sync_env["token_doc"]
    prefix = visit_sync_env["prefix"]

    from backend.db.database import PatientModel

    raw_pid = "902000578151"
    benh_nhan = PatientModel(id=f"patient-hmac-{prefix}", facility_id=fac.id,
                             national_id_hmac=ma_bam_cccd(raw_pid, fac.id))
    db.add(benh_nhan)
    db.flush()

    study = StudyModel(
        id=f"study-pl-3-{prefix}",
        study_date="2026-11-01",
        facility_id=fac.id,
        assignee_id=visit_sync_env["doc"].id,
        patient_id=benh_nhan.id,
        status="PENDING",
    )
    db.add(study)
    db.commit()

    # 1. Matching PID
    resp_ok = client.post(
        "/api/v1/visits",
        headers={"Authorization": f"Bearer {token_doc}"},
        json={
            "facility_id": fac.id,
            "study_id": study.id,
            "patient_id": raw_pid,
        },
    )
    assert resp_ok.status_code == 201, resp_ok.text

    # 2. Conflicting PID -> 422
    resp_conflict = client.post(
        "/api/v1/visits",
        headers={"Authorization": f"Bearer {token_doc}"},
        json={
            "facility_id": fac.id,
            "study_id": study.id,
            "patient_id": "DIFFERENT-PATIENT-ID",
        },
    )
    assert resp_conflict.status_code == 422, resp_conflict.text


def test_s3_patient_link_is_atomic_revisioned_and_never_overwrites(visit_sync_env):
    """S3: initial link, duplicate, wrong patient, stale revision, active edit lease, directory-patient mixing."""
    from datetime import UTC, datetime, timedelta

    from backend.db.database import AuditLogModel, CaseLeaseModel, PatientModel

    client, db, fac, prefix = (visit_sync_env[k] for k in ("client", "db", "fac", "prefix"))
    headers = {"Authorization": f"Bearer {visit_sync_env['token_doc']}"}

    def new_study(suffix, **fields):
        study = StudyModel(id=f"study-s3-{suffix}-{prefix}", study_date="2026-11-01", facility_id=fac.id,
                           assignee_id=visit_sync_env["doc"].id, status="PENDING", review_revision=0, **fields)
        db.add(study)
        db.commit()
        return study

    def link(study, pid, **extra):
        return client.post("/api/v1/visits", headers=headers,
                           json={"facility_id": fac.id, "study_id": study.id, "patient_id": pid, **extra})

    for code in (f"S3-PID-{prefix}", f"S3-LEASE-{prefix}", f"OTHER-{prefix}", f"S3-MIX-{prefix}"):
        db.add(PatientModel(id=code, facility_id=fac.id, patient_code=code))
    db.commit()
    study = new_study("a")
    assert link(study, f"S3-PID-{prefix}", expected_revision=7).status_code == 409  # stale revision
    db.refresh(study)
    assert study.patient_id is None and study.review_revision == 0

    assert link(study, f"S3-PID-{prefix}").status_code == 201  # legitimate initial link, no headers needed
    db.refresh(study)
    linked_patient, linked_revision = study.patient_id, study.review_revision
    assert linked_patient is not None and linked_revision == 1
    assert link(study, f"S3-PID-{prefix}").status_code == 201  # duplicate request is idempotent
    assert link(study, f"OTHER-{prefix}").status_code == 422  # wrong patient is refused, never overwritten
    db.refresh(study)
    assert (study.patient_id, study.review_revision) == (linked_patient, linked_revision)
    audits = db.query(AuditLogModel).filter_by(entity_id=study.id, action_type="VISIT_PATIENT_LINKED").all()
    assert [a.details["review_revision"] for a in audits] == [1]

    leased = new_study("b")
    now = datetime.now(UTC)
    db.add(CaseLeaseModel(study_id=leased.id, owner_user_id=visit_sync_env["doc"].id, tab_id="tab-s3-0000000000001",
                          page_instance_id="page-s3-000000000001", token_hash="x" * 64,
                          acquired_at=now, expires_at=now + timedelta(minutes=5)))
    db.commit()
    assert link(leased, f"S3-LEASE-{prefix}").status_code == 423  # not while the case is open for editing
    db.refresh(leased)
    assert leased.patient_id is None and leased.review_revision == 0

    directory = PatientModel(id=f"dir-s3-{prefix}", facility_id=fac.id, display_name="Synthetic S3",
                                      is_active=True, version=1)
    db.add(directory)
    db.commit()
    with_directory = new_study("c", patient_id=directory.id)
    assert link(with_directory, f"S3-MIX-{prefix}").status_code == 422  # no cross-identity association
    db.refresh(with_directory)
    assert with_directory.patient_id == directory.id
