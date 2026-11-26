from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from hashlib import sha256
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
    PatientModel,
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
    doctor = UserModel(id="exam-doctor", full_name="Doctor", role="DOCTOR", facility_id="exam")
    other = UserModel(id="exam-other", full_name="Other", role="DOCTOR", facility_id="exam")
    admin = UserModel(
        id="exam-admin",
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
    assert client.get(url).json()["exam_status"] == "WAITING"
    invalid = change("complete", 1)
    assert invalid.status_code == 409
    assert client.get(url).json()["exam_status"] == "WAITING"

    with session.begin() as db:
        study = db.get(StudyModel, created.json()["study_id"])
        study.ovary_side = "LEFT"
        study.report_status = "REVIEWED"
        pat = PatientModel(id="exam-patient-1", facility_id="exam", display_name="Test Patient", patient_code="PID-TEST-1")
        db.add(pat)
        study.patient_id = pat.id
        study.assignee_id = users["doctor"].id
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

    assert "bổ sung nhận định lâm sàng" in change("complete", 1).json()["detail"]
    with session.begin() as db:
        db.get(ReviewModel, "exam-review").clinical_notes = "Đã rà soát ảnh buồng trứng trái."

    res = change("complete", 1)
    print("RES_COMPLETE:", res.status_code, res.text)
    assert res.json()["exam_status"] == "COMPLETED"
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
    assert any(item["action"] == "EXAM_WORKSPACE_OPENED" for item in timeline)
    assert any(item["action"] == "EXAM_REOPENED" and item["reason"] == "Bổ sung rà soát" for item in timeline)
    with session() as db:
        logs = db.query(AuditLogModel).filter(AuditLogModel.action_type.like("EXAM_%")).order_by(AuditLogModel.id).all()
        assert [(log.action_type, log.actor_id) for log in logs] == [
            ("EXAM_WORKSPACE_OPENED", users["doctor"].id),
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
                created_at=now.replace(hour=hour),
                visit_updated_at=now.replace(hour=hour),
            )
            for study_id, status, owner, hour in fixtures
        )

    with session.begin() as db:
        for study_id, status, _, _ in fixtures:
            if status == "IN_PROGRESS":
                db.add(ImageModel(id=study_id + "-image", study_id=study_id,
                                  filename="test.png", raw_path="test.png"))

    result = client.post("/api/workspace/cases/search", json={}).json()
    assert [study["study_id"] for study in result["items"]] == [
        "own-in-progress-new",
        "own-in-progress",
        "own-waiting",
        "other-in-progress",
        "other-waiting",
        "own-completed",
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


def test_intake_requires_confirmation_bound_to_uploaded_bytes(exam_api):
    import hashlib
    import json

    import cv2
    import numpy as np

    client, session, _ = exam_api
    pixels = np.arange(192 * 192, dtype=np.uint8).reshape((192, 192))
    left = cv2.imencode(".png", pixels)[1].tobytes()
    right = cv2.imencode(".png", np.rot90(pixels))[1].tobytes()
    data = {"case": json.dumps({"study_date": "2026-11-22", "active_ovary_side": "BOTH"}),
            "lateralities": ["L", "R"]}
    files = [("files", ("left.png", right, "image/png")), ("files", ("right.png", left, "image/png"))]
    headers = {"Idempotency-Key": str(uuid4())}
    assert client.post("/api/intake/cases", data=data, files=files, headers=headers).status_code == 422
    data["laterality_confirmations"] = [
        f"L:{hashlib.sha256(left).hexdigest()}", f"R:{hashlib.sha256(right).hexdigest()}"
    ]
    assert client.post("/api/intake/cases", data=data, files=files, headers=headers).status_code == 422
    with session() as db:
        assert db.query(ImageModel).count() == 0
    data["laterality_confirmations"] = [
        f"L:{hashlib.sha256(right).hexdigest()}", f"R:{hashlib.sha256(left).hexdigest()}"
    ]
    saved = client.post("/api/intake/cases", data=data, files=files, headers=headers)
    assert saved.status_code == 200, saved.text


def test_persisted_images_control_status_and_rollback(exam_api):
    import json

    import cv2
    import numpy as np

    client, session, users = exam_api
    created = client.post("/api/cases", headers={"Idempotency-Key": str(uuid4())},
                          json={"study_date": "2026-11-22"}).json()
    study_id = created["study_id"]
    url = "/api/cases/" + study_id
    data = {"case": json.dumps({"study_date": "2026-11-22", "active_ovary_side": "LEFT",
                               "contralateral_status": "NOT_VISUALIZED"}),
            "study_id": study_id, "expected_revision": 0, "lateralities": "L"}
    bad_image = b"invalid image"
    invalid = client.post("/api/intake/cases", data={**data, "laterality_confirmations": f"L:{sha256(bad_image).hexdigest()}"},
                          headers={"Idempotency-Key": str(uuid4())},
                          files=[("files", ("bad.png", bad_image, "image/png"))])
    assert invalid.status_code == 400, invalid.text
    assert client.get(url).json()["exam_status"] == "WAITING"
    pixels = np.arange(192 * 192, dtype=np.uint8).reshape((192, 192))
    image = cv2.imencode(".png", pixels)[1].tobytes()
    saved = client.post("/api/intake/cases", data={**data, "laterality_confirmations": f"L:{sha256(image).hexdigest()}"},
                        headers={"Idempotency-Key": str(uuid4())},
                        files=[("files", ("valid.png", image, "image/png"))])
    assert saved.status_code == 200, saved.text
    assert saved.json()["exam_status"] == "IN_PROGRESS"
    assert client.get(url).json()["exam_status"] == "IN_PROGRESS"
    image_id = saved.json()["images"][0]["image_id"]
    with session.begin() as db:
        db.add(ImageModel(id="second-image", study_id=study_id, filename="second.png", raw_path="second.png"))
    with session.begin() as db:
        db.delete(db.get(ImageModel, image_id))
    assert client.get(url).json()["exam_status"] == "IN_PROGRESS"
    with session() as db:
        db.delete(db.get(ImageModel, "second-image"))
        db.flush()
        assert db.get(StudyModel, study_id).exam_status == "WAITING"
        db.rollback()
    assert client.get(url).json()["exam_status"] == "IN_PROGRESS"
    with session.begin() as db:
        db.delete(db.get(ImageModel, "second-image"))
    assert client.get(url).json()["exam_status"] == "WAITING"
    with session.begin() as db:
        db.get(StudyModel, study_id).exam_status = "COMPLETED"
        db.add(ImageModel(id="completed-image", study_id=study_id, filename="done.png", raw_path="done.png"))
    with session.begin() as db:
        db.delete(db.get(ImageModel, "completed-image"))
    assert client.get(url).json()["exam_status"] == "COMPLETED"


def test_concurrent_image_writes_and_historical_reconciliation(exam_api):
    from sqlalchemy import text

    from backend.db.database import _reconcile_image_exam_status

    client, session, users = exam_api
    with session.begin() as db:
        db.add_all([StudyModel(id=key, study_date="2026-11-22", facility_id="exam",
                               assignee_id=users["doctor"].id) for key in ("concurrent", "independent")])
        db.flush()
        db.add(ImageModel(id="old-image", study_id="concurrent", filename="old.png", raw_path="old.png"))

    def upload():
        with session.begin() as db:
            db.add(ImageModel(id="new-image", study_id="concurrent", filename="new.png", raw_path="new.png"))

    def delete():
        with session.begin() as db:
            db.delete(db.get(ImageModel, "old-image"))

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(upload), pool.submit(delete)]
        for future in futures:
            future.result()
    assert client.get("/api/cases/concurrent").json()["exam_status"] == "IN_PROGRESS"
    assert client.get("/api/cases/independent").json()["exam_status"] == "WAITING"
    with session.begin() as db:
        db.execute(text("UPDATE ca_kham SET trang_thai_kham='WAITING' WHERE ca_kham_id='concurrent'"))
        db.execute(text("UPDATE ca_kham SET trang_thai_kham='IN_PROGRESS' WHERE ca_kham_id='independent'"))
        _reconcile_image_exam_status(db.connection())
    assert client.get("/api/cases/concurrent").json()["exam_status"] == "IN_PROGRESS"
    assert client.get("/api/cases/independent").json()["exam_status"] == "WAITING"


def test_s1_first_persisted_image_starts_exam_and_open_preserves_status(exam_api, monkeypatch, tmp_path):
    """S1: no images -> WAITING; opening keeps it; persisting the first images -> IN_PROGRESS, audited once."""
    import json

    import cv2
    import numpy as np

    from backend.app.routers import inference

    client, session, _ = exam_api
    monkeypatch.setattr(inference, "UPLOAD_DIR", str(tmp_path / "s1-uploads"))
    created = client.post("/api/cases", headers={"Idempotency-Key": str(uuid4())}, json={"study_date": "2026-10-21"})
    study_id = created.json()["study_id"]
    url = "/api/cases/" + study_id
    assert created.json()["exam_status"] == "WAITING"

    opened = client.post(url + "/exam-status", json={"action": "start", "expected_revision": 0})
    assert opened.status_code == 200, opened.text
    assert opened.json()["exam_status"] == "WAITING"
    revision = opened.json()["review_revision"]

    pixels = np.full((192, 192), 90, dtype=np.uint8)
    pixels[16:176:2, 32:160] = 190
    good = cv2.imencode(".png", pixels)[1].tobytes()
    data = {
        "case": json.dumps({"study_date": "2026-10-21", "active_ovary_side": "LEFT",
                            "contralateral_status": "NOT_VISUALIZED"}),
        "lateralities": ["L"],
        "study_id": study_id,
        "expected_revision": str(revision),
    }
    bad_image = b"invalid image" * 20
    failed = client.post("/api/intake/cases", data={**data, "laterality_confirmations": f"L:{sha256(bad_image).hexdigest()}"},
                         headers={"Idempotency-Key": str(uuid4())},
                         files=[("files", ("bad.png", bad_image, "image/png"))])
    assert failed.status_code == 400, failed.text
    assert client.get(url).json()["exam_status"] == "WAITING"  # never before persistence

    saved = client.post("/api/intake/cases", data={**data, "laterality_confirmations": f"L:{sha256(good).hexdigest()}"},
                        headers={"Idempotency-Key": str(uuid4())},
                        files=[("files", ("left.png", good, "image/png"))])
    assert saved.status_code == 200, saved.text
    assert saved.json()["exam_status"] == "IN_PROGRESS"
    assert client.get(url).json()["exam_status"] == "IN_PROGRESS"
    with session() as db:
        started = db.query(AuditLogModel).filter_by(entity_id=study_id, action_type="EXAM_STARTED").all()
        assert [(a.details["from_status"], a.details["to_status"]) for a in started] == [("WAITING", "IN_PROGRESS")]
        assert db.query(AuditLogModel).filter_by(entity_id=study_id, action_type="EXAM_WORKSPACE_OPENED").count() == 1
