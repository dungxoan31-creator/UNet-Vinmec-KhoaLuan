from datetime import UTC, datetime
from uuid import uuid4

from fastapi.testclient import TestClient

from backend.app.main import app
from backend.db.database import AuditLogModel, ReviewBatchModel, SessionLocal, StudyModel


def test_case_detail_returns_persisted_history_for_visit_number(doctor_access):
    study_id = str(uuid4())
    created_at = datetime(2026, 11, 10, 9, tzinfo=UTC)
    with SessionLocal() as db:
        study = StudyModel(
            id=study_id,
            assignee_id="test-doctor",
            study_date="2026-11-10",
            status="PENDING",
            review_revision=5,
            created_at=created_at,
        )
        db.add(study)
        db.flush()
        db.add_all(
            [
                AuditLogModel(
                    entity_name="study",
                    entity_id=study_id,
                    action_type="CASE_REASSIGNED",
                    actor_id="coordinator",
                    timestamp=created_at.replace(hour=10),
                ),
                ReviewBatchModel(
                    id=str(uuid4()),
                    request_id=str(uuid4()),
                    actor_id="doctor",
                    study_id=study_id,
                    request_hash="a" * 64,
                    response_json={
                        "review_revision": 4,
                        "reviews": [{"image_id": "image-1"}, {"image_id": "image-2"}],
                    },
                    created_at=created_at.replace(hour=11),
                ),
                AuditLogModel(
                    entity_name="study",
                    entity_id=study_id,
                    action_type="CLINICAL_CASE_SIGNOFF",
                    actor_id="doctor",
                    timestamp=created_at.replace(hour=12),
                    details={"status": "SIGNED_PRELIM", "conclusion": "Omit details from timeline"},
                ),
            ]
        )
        db.commit()
        visit_no = study.visit_no

    with TestClient(app) as client:
        response = client.get(f"/api/cases/{visit_no}")

    assert response.status_code == 200, response.text
    detail = response.json()
    assert [entry["action"] for entry in detail["timeline"]] == [
        "CASE_CREATED",
        "CASE_REASSIGNED",
        "REVIEW_SAVED",
        "SIGNED_PRELIM",
    ]
    assert [entry["actor"] for entry in detail["timeline"]] == [None, "coordinator", "doctor", "doctor"]
    assert detail["versions"] == [{"version": 4, "at": "2026-11-10T11:00:00Z", "image_count": 2}]
    assert "Omit details from timeline" not in response.text


def test_case_timeline_shows_username_for_actors_recorded_by_user_id(doctor_access):
    # EXAM_* audit rows store user.id; sign-off and review rows store username. The timeline shows one form.
    study_id = str(uuid4())
    at = datetime(2026, 11, 11, 9, tzinfo=UTC)
    with SessionLocal() as db:
        db.add(StudyModel(id=study_id, assignee_id="test-doctor", study_date="2026-11-11", created_at=at))
        db.flush()
        db.add_all([
            AuditLogModel(entity_name="study", entity_id=study_id, action_type="EXAM_COMPLETED",
                          actor_id="test-doctor", timestamp=at.replace(hour=10)),
            AuditLogModel(entity_name="study", entity_id=study_id, action_type="CASE_REASSIGNED",
                          actor_id="deleted-user-id", timestamp=at.replace(hour=11)),
        ])
        db.commit()

    with TestClient(app) as client:
        timeline = client.get(f"/api/cases/{study_id}").json()["timeline"]

    assert [(e["action"], e["actor"]) for e in timeline] == [
        ("CASE_CREATED", None), ("EXAM_COMPLETED", "Bác sĩ Mặc định"), ("CASE_REASSIGNED", "deleted-user-id"),
    ]
    with SessionLocal() as db:
        stored = db.query(AuditLogModel).filter_by(entity_id=study_id, action_type="EXAM_COMPLETED").one()
        assert stored.actor_id == "test-doctor"  # history is resolved at read time, never rewritten
