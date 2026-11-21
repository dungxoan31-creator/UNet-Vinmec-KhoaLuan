"""Synthetic, disposable coverage for draft-only manual masks."""

import uuid
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.main import app
from backend.app.security import get_current_user
from backend.db.database import Base, ImageModel, PatientModel, StudyModel, UserModel, lay_db

pytestmark = pytest.mark.usefixtures("doctor_access")


@pytest.fixture
def draft_case(tmp_path, active_case_lease):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'manual-drafts.db'}", connect_args={"check_same_thread": False, "timeout": 10}
    )
    Base.metadata.create_all(engine)
    patient_id, study_id, image_id = [str(uuid.uuid4()) for _ in range(3)]
    with Session(engine) as db:
        db.add(UserModel(id="test-doctor", username="doctor", full_name="Synthetic Doctor", role="DOCTOR"))
        db.add(PatientModel(id=patient_id, anonymized_pid="SYNTHETIC-MANUAL-DRAFT"))
        db.add(StudyModel(id=study_id, patient_id=patient_id, study_date="2026-11-10", assignee_id="test-doctor"))
        db.add(
            ImageModel(
                id=image_id, study_id=study_id, filename="synthetic.png", raw_path="unused", width=512, height=512
            )
        )
        db.commit()
    with engine.connect() as connection:
        connection.exec_driver_sql("PRAGMA journal_mode=WAL")

    def override_db():
        with Session(engine) as db:
            yield db

    app.dependency_overrides[lay_db] = override_db
    try:
        with TestClient(app) as client:
            lease = active_case_lease(client, study_id)
            yield client, engine, study_id, image_id, lease
    finally:
        app.dependency_overrides.pop(lay_db, None)
        engine.dispose()


def path(study_id, image_id):
    return f"/api/cases/{study_id}/images/{image_id}/manual-mask-drafts"


def payload(lease, revision=0):
    return {
        "request_id": str(uuid.uuid4()),
        "expected_revision": revision,
        "provenance": "MANUAL_NO_AI",
        "mask_rle": {"shape": [512, 512], "counts": [262144], "first_val": 0},
        **lease,
    }


def test_draft_roundtrip_retry_cas_and_no_clinical_writes(draft_case):
    client, engine, study_id, image_id, lease = draft_case
    url = path(study_id, image_id)
    assert client.get(url).json() == {"latest": None, "revision": 0}
    with Session(engine) as db:
        study = db.get(StudyModel, study_id)
        baseline = study.status, study.review_revision
    body = payload(lease)
    saved = client.post(url, json=body)
    assert saved.status_code == 200, saved.text
    assert saved.json()["provenance"] == "MANUAL_NO_AI"
    assert saved.json()["revision"] == 1
    assert saved.json()["draft_only"] is True
    assert client.post(url, json=body).json()["request_id"] == body["request_id"]
    assert client.post(url, json={**body, "mask_rle": {**body["mask_rle"], "first_val": 1}}).status_code == 409
    assert client.post(url, json=payload(lease)).status_code == 409
    assert client.post(url, json=payload(lease, 1)).status_code == 200
    assert client.get(url).json()["revision"] == 2
    with Session(engine) as db:
        study = db.get(StudyModel, study_id)
        assert (study.status, study.review_revision) == baseline
        for table in ("reviews", "predictions", "active_learning_queue", "region_cdss_assessments"):
            assert db.execute(text(f"SELECT COUNT(*) FROM {table}")).scalar() == 0


@pytest.mark.parametrize(
    "patch",
    [
        {"provenance": "AI"},
        {"expected_revision": True},
        {"expected_revision": -1},
        {"mask_rle": {"shape": [256, 512], "counts": [262144], "first_val": 0}},
        {"mask_rle": {"shape": [512, 512], "counts": [262143], "first_val": 0}},
        {"mask_rle": {"shape": [512, 512], "counts": [262144], "first_val": 2}},
        {"mask_rle": {"shape": [512, 512], "counts": [True, 262143], "first_val": 0}},
        {"clinical_review": True},
    ],
)
def test_invalid_draft_payload_is_rejected(draft_case, patch):
    client, _engine, study_id, image_id, lease = draft_case
    response = client.post(path(study_id, image_id), json={**payload(lease), **patch})
    assert response.status_code == 422, response.text


def test_draft_requires_lease_and_matching_case_image(draft_case):
    client, _engine, study_id, image_id, lease = draft_case
    body = payload({})
    assert client.post(path(study_id, image_id), json=body).status_code == 423
    assert client.post(path(study_id, str(uuid.uuid4())), json=payload(lease)).status_code == 404
    assert client.get(path(str(uuid.uuid4()), image_id)).status_code == 404
    saved = client.post(path(study_id, image_id), json=payload(lease))
    assert saved.status_code == 200
    # Even an otherwise identical retry must hold the active lease.
    body = {**payload({}), "request_id": saved.json()["request_id"]}
    assert client.post(path(study_id, image_id), json=body).status_code == 423


@pytest.mark.parametrize("role,facility", [("ADMIN", "FAC-DEFAULT-TEST"), ("DOCTOR", "OTHER")])
def test_draft_access_is_role_and_facility_scoped(draft_case, role, facility):
    client, _engine, study_id, image_id, lease = draft_case
    original = app.dependency_overrides[get_current_user]
    app.dependency_overrides[get_current_user] = lambda: UserModel(
        id="test-doctor",
        username="doctor",
        full_name="Synthetic",
        role=role,
        facility_id=facility,
    )
    try:
        assert client.get(path(study_id, image_id)).status_code == (403 if role == "ADMIN" else 404)
        assert client.post(path(study_id, image_id), json=payload(lease)).status_code == (
            403 if role == "ADMIN" else 404
        )
    finally:
        app.dependency_overrides[get_current_user] = original


@pytest.mark.parametrize("operation", ["UPDATE", "DELETE", "REPLACE"])
def test_draft_storage_is_immutable_even_through_raw_sql(draft_case, operation):
    client, engine, study_id, image_id, lease = draft_case
    body = payload(lease)
    assert client.post(path(study_id, image_id), json=body).status_code == 200
    statements = {
        "UPDATE": "UPDATE manual_mask_drafts SET revision=2",
        "DELETE": "DELETE FROM manual_mask_drafts",
        "REPLACE": "INSERT OR REPLACE INTO manual_mask_drafts SELECT * FROM manual_mask_drafts",
    }
    with engine.connect() as connection:
        with pytest.raises(IntegrityError, match="append-only"):
            connection.execute(text(statements[operation]))
        connection.rollback()
    latest = client.get(path(study_id, image_id)).json()
    assert latest["revision"] == 1
    assert latest["latest"]["request_id"] == body["request_id"]


@pytest.mark.parametrize("identical", [True, False])
def test_concurrent_draft_writes_preserve_cas_and_retry(draft_case, identical):
    client, engine, study_id, image_id, lease = draft_case
    first = payload(lease)
    second = first if identical else payload(lease)
    barrier = Barrier(2)

    def save(body):
        barrier.wait(timeout=10)
        return client.post(path(study_id, image_id), json=body)

    with ThreadPoolExecutor(max_workers=2) as pool:
        pending = [pool.submit(save, body) for body in (first, second)]
        responses = [future.result(timeout=15) for future in pending]
    assert sorted(response.status_code for response in responses) == ([200, 200] if identical else [200, 409])
    with engine.connect() as connection:
        assert connection.execute(text("SELECT COUNT(*) FROM manual_mask_drafts")).scalar() == 1
