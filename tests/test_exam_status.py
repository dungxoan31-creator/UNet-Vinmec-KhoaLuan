from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.app import security
from backend.app.main import app
from backend.db.database import (
    AuditLogModel,
    Base,
    FacilityModel,
    ImageModel,
    ReviewModel,
    StudyModel,
    UserModel,
    UserRoleGrantModel,
    lay_db,
)


@pytest.fixture
def exam_api(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'exam.sqlite3'}")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)
    doctor = UserModel(id="exam-doctor", username="exam-doctor", full_name="Doctor", role="DOCTOR", facility_id="exam")
    other = UserModel(id="exam-other", username="exam-other", full_name="Other", role="DOCTOR", facility_id="exam")
    admin = UserModel(
        id="exam-admin",
        username="exam-admin",
        full_name="Admin",
        role="ADMIN",
        facility_id="exam",
        role_grants=[UserRoleGrantModel(role="DOCTOR"), UserRoleGrantModel(role="ADMIN")],
    )
    users = {"doctor": doctor, "other": other, "admin": admin, "active": doctor}
    with session.begin() as db:
        db.add(FacilityModel(id="exam", facility_code="EXAM", name="Exam Test Facility"))
        db.flush()
        db.add_all(
            [
                UserModel(
                    id=user.id,
                    username=user.username,
                    full_name=user.full_name,
                    role=user.role,
                    facility_id=user.facility_id,
                )
                for user in (doctor, other, admin)
            ]
        )

    def get_test_db():
        with session() as db:
            yield db

    app.dependency_overrides[lay_db] = get_test_db
    app.dependency_overrides[security.get_current_user] = lambda: users["active"]
    try:
        with TestClient(app) as client:
            yield client, session, users
    finally:
        app.dependency_overrides.pop(lay_db)
        app.dependency_overrides.pop(security.get_current_user)
        engine.dispose()


def test_exam_status_lifecycle(exam_api):
    client, session, users = exam_api
    created = client.post("/api/cases", headers={"Idempotency-Key": str(uuid4())}, json={"study_date": "2026-10-21"})
    assert created.status_code == 200, created.text
    assert created.json()["exam_status"] == "WAITING"
    url = "/api/cases/" + created.json()["study_id"]
    assert client.get(url).json()["exam_status"] == "WAITING"

    def change(action, revision, **fields):
        return client.post(url + "/exam-status", json={"action": action, "expected_revision": revision, **fields})

    users["active"] = users["other"]
    assert change("start", 0).status_code == 404
    users["active"] = users["admin"]
    assert change("start", 0).status_code == 403
    users["active"] = users["doctor"]

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda _: change("start", 0), range(2)))
    assert sorted(response.status_code for response in responses) == [200, 409]
    assert client.get(url).json()["exam_status"] == "IN_PROGRESS"
    invalid = change("complete", 1)
    assert invalid.status_code == 422
    assert "ảnh" in invalid.json()["detail"]
    assert client.get(url).json()["exam_status"] == "IN_PROGRESS"

    with session.begin() as db:
        study = db.get(StudyModel, created.json()["study_id"])
        study.ovary_side = "LEFT"
        study.report_status = "REVIEWED"
        db.add(ImageModel(id="exam-image", study_id=study.id, filename="exam.png", raw_path="exam.png", laterality="L"))
        db.flush()
        db.add(
            ReviewModel(
                id="exam-draft",
                image_id="exam-image",
                doctor_id=users["doctor"].id,
                verified_mask_rle={},
                hitl_feedback={"review_status": "DRAFT"},
            )
        )

    invalid = change("complete", 1)
    assert invalid.status_code == 422
    assert "rà soát hoàn chỉnh" in invalid.json()["detail"]
    assert client.get(url).json()["exam_status"] == "IN_PROGRESS"
    with session.begin() as db:
        db.add(ReviewModel(id="exam-review", image_id="exam-image", doctor_id=users["doctor"].id, verified_mask_rle={}))
        db.get(ImageModel, "exam-image").quality_status = "REJECTED"

    invalid = change("complete", 1)
    assert invalid.status_code == 422
    assert "tải lại ảnh" in invalid.json()["detail"]
    with session.begin() as db:
        db.get(ImageModel, "exam-image").quality_status = "ACCEPTED"

    assert change("complete", 1).json()["exam_status"] == "COMPLETED"
    assert client.get(url).json()["exam_status"] == "COMPLETED"
    assert change("reopen", 2, reason="Bổ sung rà soát").status_code == 403
    users["active"] = users["admin"]
    assert change("reopen", 2, reason="  ").status_code == 422
    with session.begin() as db:
        db.get(StudyModel, created.json()["study_id"]).report_status = "SIGNED_PRELIM"
    assert change("reopen", 2, reason="Bổ sung rà soát").status_code == 409
    assert client.get(url).json()["exam_status"] == "COMPLETED"
    with session.begin() as db:
        db.get(StudyModel, created.json()["study_id"]).report_status = "REVIEWED"
    assert change("reopen", 2, reason="Bổ sung rà soát").json()["exam_status"] == "IN_PROGRESS"
    assert change("complete", 3).status_code == 422
    timeline = client.get(url).json()["timeline"]
    assert any(item["action"] == "EXAM_REOPENED" and item["reason"] == "Bổ sung rà soát" for item in timeline)
    with session() as db:
        logs = db.query(AuditLogModel).filter(AuditLogModel.action_type.like("EXAM_%")).order_by(AuditLogModel.id).all()
        assert [(log.action_type, log.actor_id) for log in logs] == [
            ("EXAM_STARTED", users["doctor"].id),
            ("EXAM_COMPLETED", users["doctor"].id),
            ("EXAM_REOPENED", users["admin"].id),
        ]
        assert all(log.timestamp for log in logs)
        assert db.query(ReviewModel).count() == 2


def test_exam_filter_sort_and_statistics(exam_api):
    client, session, users = exam_api
    users["active"] = users["admin"]
    now = datetime.now(UTC)
    fixtures = [
        ("own-waiting", "WAITING", "admin", 1),
        ("own-completed", "COMPLETED", "admin", 2),
        ("own-in-progress", "IN_PROGRESS", "admin", 1),
        ("own-in-progress-new", "IN_PROGRESS", "admin", 3),
        ("other-in-progress", "IN_PROGRESS", "other", 3),
        ("other-waiting", "WAITING", "other", 4),
        ("other-completed", "COMPLETED", "other", 4),
    ]
    with session.begin() as db:
        db.add_all(
            StudyModel(
                id=study_id,
                study_date=now.date().isoformat(),
                facility_id="exam",
                assignee_id=users[owner].id,
                exam_status=status,
                created_at=now,
                visit_updated_at=now.replace(hour=hour),
            )
            for study_id, status, owner, hour in fixtures
        )

    result = client.post("/api/workspace/cases/search", json={}).json()
    assert [study["study_id"] for study in result["items"]] == [
        "own-in-progress-new",
        "own-in-progress",
        "own-waiting",
        "own-completed",
        "other-in-progress",
        "other-waiting",
        "other-completed",
    ]
    for status, expected in [("WAITING", 2), ("IN_PROGRESS", 3), ("COMPLETED", 2)]:
        result = client.post("/api/workspace/cases/search", json={"exam_status": status}).json()
        assert result["total"] == expected
        assert {study["exam_status"] for study in result["items"]} == {status}
    response = client.get("/api/admin/analytics/summary")
    assert response.status_code == 200, response.text
    summary = response.json()
    assert (summary["waiting_cases"], summary["in_progress_cases"], summary["completed_cases"]) == (2, 3, 2)
    unfinished = client.get("/api/admin/analytics/summary", params={"status": "NOT_COMPLETED"}).json()
    assert (unfinished["total_cases"], unfinished["completed_cases"]) == (5, 0)
    finished = client.get("/api/admin/analytics/summary", params={"status": "COMPLETED"}).json()
    assert (finished["total_cases"], finished["completed_cases"]) == (2, 2)
