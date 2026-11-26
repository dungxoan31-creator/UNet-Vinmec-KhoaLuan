"""Real authenticated API coverage for encounter ownership (disposable DB only)."""

from hashlib import sha256
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier

import pytest
from test_case_assignment import assignment_env as assignment_env

from backend.db.database import AuditLogModel, CaseLeaseModel, ImageModel, NotificationModel, PatientModel, ReviewModel, StudyModel


def _prepare_completed_case(env, study, state, seed_historical_prelim):
    db = env["db"]
    if not study.patient_id:
        patient = PatientModel(
            id=f"pat-{study.id}",
            facility_id=study.facility_id,
            display_name="Synthetic Reassign Patient",
            patient_code=f"PC-{study.id[:12]}",
        )
        db.add(patient)
        db.flush()
        study.patient_id = patient.id
    if not env["doc_a1"].title:
        env["doc_a1"].title = "BS"
    image = ImageModel(
        id=f"img-{study.id}",
        visit_id=study.id,
        filename="synthetic.png",
        raw_path="synthetic.png",
        laterality="L",
        quality_status="ACCEPTED",
    )
    db.add(image)
    db.flush()
    db.add(
        ReviewModel(
            id=f"rev-{study.id}",
            image_id=image.id,
            doctor_user_id=study.assignee_id,
            doctor_action="ACCEPTED_RAW",
            clinical_notes="Đã rà soát ảnh tổng hợp bên trái.",
            verified_mask_rle={"shape": [1, 1], "counts": [1], "first_val": 0},
        )
    )
    study.exam_status = "COMPLETED" if state in {"SIGNED_PRELIM", "APPROVED", "LOCKED"} else "IN_PROGRESS"
    study.report_status = "REVIEWED"
    db.commit()
    if state == "SIGNED_PRELIM":
        seed_historical_prelim(db, study)
    elif state in {"APPROVED", "LOCKED"}:
        signoff_res = env["client"].post(
            f"/api/cases/{study.id}/sign-off",
            headers=headers(env, "doc_a1"),
            json={
                "conclusion": "Kết luận kiểm thử",
                "recommendations": "Theo dõi",
                "orads_category": "O-RADS 2",
                "final_status": "APPROVED",
                "expected_revision": study.review_revision,
            },
        )
        assert signoff_res.status_code == 200, signoff_res.text
        if state == "LOCKED":
            lock_res = env["client"].post(f"/api/cases/{study.id}/lock", headers=headers(env, "doc_a1"))
            assert lock_res.status_code == 200, lock_res.text
        db.refresh(study)


@pytest.mark.parametrize("state", ["REVIEWED", "SIGNED_PRELIM", "APPROVED", "LOCKED"])
def test_completed_encounters_readonly_but_admin_can_reassign(encounter, state, seed_historical_prelim):
    env, study = encounter
    _prepare_completed_case(env, study, state, seed_historical_prelim)
    assert env["client"].get(f"/api/cases/{study.id}", headers=headers(env, "doc_a2")).status_code == 404
    assert assign(env, study, who="doc_a2", revision=study.review_revision).status_code == 409
    response = assign(env, study, who="admin_a", target=env["doc_a2"].id, revision=study.review_revision)
    if state == "REVIEWED":
        assert response.status_code == 200, response.text
        env["db"].refresh(study)
        assert study.status == state
        lease_res = env["client"].post(
            f"/api/workspace/cases/{study.id}/lease",
            headers=headers(env, "doc_a2"),
            json={"tab_id": "completed-tab-00001", "page_instance_id": "completed-page-00001"},
        )
        assert lease_res.status_code == 200, lease_res.text
    else:
        assert response.status_code == 409, response.text
        lease_res = env["client"].post(
            f"/api/workspace/cases/{study.id}/lease",
            headers=headers(env, "doc_a1"),
            json={"tab_id": "completed-tab-00001", "page_instance_id": "completed-page-00001"},
        )
        assert lease_res.status_code == 409, lease_res.text


@pytest.fixture
def encounter(assignment_env):  # noqa: F811
    env = assignment_env
    study = StudyModel(
        id=f"ownership-{env['prefix']}",
        study_date="2026-11-15",
        facility_id=env["fac_a"].id,
        assignee_id=env["doc_a1"].id,
        status="PENDING",
    )
    env["db"].add(study)
    env["db"].commit()
    return env, study


def headers(env, who):
    return {"Authorization": f"Bearer {env['token_' + who]}"}


def assign(env, study, who="admin_a", target=None, revision=0):
    return env["client"].post(
        f"/api/cases/{study.id}/assign",
        headers=headers(env, who),
        json={"assignee_id": target or env["doc_a2"].id, "expected_revision": revision},
    )


def test_admin_reassignment_revokes_old_owner_and_audits(encounter):
    env, study = encounter
    client = env["client"]
    for who, status in (("doc_a1", 200), ("doc_a2", 404), ("admin_a", 403)):
        assert client.get(f"/api/cases/{study.id}", headers=headers(env, who)).status_code == status
    assert assign(env, study, who="doc_a2").status_code == 409
    response = assign(env, study)
    assert response.status_code == 200, response.text
    assert response.json()["review_revision"] == 1
    env["db"].refresh(study)
    assert study.assignee_id == env["doc_a2"].id
    for who, status in [("doc_a1", 404), ("doc_a2", 200)]:
        result = client.post(
            f"/api/workspace/cases/{study.id}/lease",
            headers=headers(env, who),
            json={"tab_id": "ownership-tab-00001", "page_instance_id": "ownership-page-00001"},
        )
        assert result.status_code == status, result.text
    assert client.get(f"/api/cases/{study.id}", headers=headers(env, "doc_a1")).status_code == 404
    audit = env["db"].query(AuditLogModel).filter_by(entity_id=study.id, action_type="CASE_REASSIGNED").one()
    assert audit.actor_id == env["admin_fac_a"].id
    assert audit.details["previous_assignee_id"] == env["doc_a1"].id
    assert audit.details["assignee_id"] == env["doc_a2"].id
    assert audit.details["facility_id"] == study.facility_id


def test_stale_reassignment_cannot_overwrite_new_assignment(encounter):
    env, study = encounter
    assert assign(env, study).status_code == 200
    response = assign(env, study, target=env["doc_a1"].id, revision=0)
    assert response.status_code == 409, response.text
    env["db"].refresh(study)
    assert study.assignee_id == env["doc_a2"].id
    assert env["db"].query(AuditLogModel).filter_by(entity_id=study.id, action_type="CASE_REASSIGNED").count() == 1


def test_reassignment_rejects_arbitrary_target_scope_and_anonymous(encounter):
    env, study = encounter
    assert assign(env, study, who="doc_a2", target=env["doc_a1"].id).status_code == 403
    assert assign(env, study, who="doc_b", target=env["doc_b"].id).status_code in (403, 404)
    assert (
        env["client"].post(f"/api/cases/{study.id}/assign", json={"assignee_id": env["doc_a2"].id}).status_code == 401
    )
    assert (
        env["client"]
        .post(f"/api/cases/{study.id}/assign", headers=headers(env, "doc_a2"), json={"assignee_id": env["doc_a2"].id})
        .status_code
        == 422
    )


def test_active_lock_prevents_takeover(encounter):
    env, study = encounter
    env["db"].add(
        CaseLeaseModel(
            study_id=study.id,
            owner_user_id=env["doc_a1"].id,
            tab_id="owner-tab-00000001",
            page_instance_id="owner-page-00000001",
            token_hash="a" * 64,
            acquired_at=datetime.now(UTC),
            expires_at=datetime.now(UTC) + timedelta(minutes=1),
        )
    )
    env["db"].commit()
    assert assign(env, study).status_code == 409
    env["db"].refresh(study)
    assert study.assignee_id == env["doc_a1"].id


def test_unassigned_is_readonly_until_explicit_assignment(encounter):
    env, study = encounter
    study.assignee_id = None
    env["db"].commit()
    result = env["client"].post(
        f"/api/workspace/cases/{study.id}/lease",
        headers=headers(env, "doc_a2"),
        json={"tab_id": "unassigned-tab-00001", "page_instance_id": "unassigned-page-00001"},
    )
    assert result.status_code == 404, result.text
    assert assign(env, study, who="doc_a2").status_code == 200


def test_simultaneous_takeovers_commit_exactly_once(encounter):
    from backend.app.security import create_access_token
    from backend.db.database import UserModel

    env, study = encounter
    third = UserModel(
        id=f"doc-a3-{env['prefix']}",
        full_name="Synthetic Third Physician",
        facility_id=study.facility_id,
        role="DOCTOR",
        is_active=True,
    )
    env["db"].add(third)
    env["db"].commit()
    env["doc_a3"] = third
    env["token_doc_a3"] = create_access_token({"sub": third.id, "uid": third.id})

    # Capture scalar data on the fixture Session's thread before launching HTTP calls.
    url = f"/api/cases/{study.id}/assign"
    headers = {"Authorization": f"Bearer {env['token_admin_a']}"}
    targets = [env["doc_a2"].id, third.id]
    ready = Barrier(2)

    def attempt(target_id):
        ready.wait(timeout=10)
        return env["client"].post(
            url, headers=headers, json={"assignee_id": target_id, "expected_revision": 0}
        ).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = list(pool.map(attempt, targets))
    assert sorted(statuses) == [200, 409]
    env["db"].refresh(study)
    assert study.assignee_id in (env["doc_a2"].id, third.id)
    assert study.review_revision == 1
    assert assign(env, study, target=study.assignee_id, revision=0).status_code == 409
    replay = assign(env, study, target=study.assignee_id, revision=1)
    assert replay.status_code == 200
    assert replay.json()["review_revision"] == 1
    assert env["db"].query(AuditLogModel).filter_by(entity_id=study.id, action_type="CASE_REASSIGNED").count() == 1
    notification = env["db"].query(NotificationModel).filter_by(study_id=study.id, event_type="CASE_ASSIGNED").one()
    assert notification.recipient_id == study.assignee_id


@pytest.mark.parametrize("target", ["missing", "admin", "inactive", "foreign"])
def test_admin_rejects_ineligible_target_without_audit(encounter, target):
    env, study = encounter
    target_id = {
        "missing": "nonexistent",
        "admin": env["admin_fac_a"].id,
        "inactive": env["doc_a2"].id,
        "foreign": env["doc_b"].id,
    }[target]
    if target == "inactive":
        env["doc_a2"].is_active = False
        env["db"].commit()
    response = assign(env, study, who="admin_a", target=target_id)
    assert response.status_code in (403, 404, 422), response.text
    env["db"].refresh(study)
    assert study.assignee_id == env["doc_a1"].id
    assert env["db"].query(AuditLogModel).filter_by(entity_id=study.id, action_type="CASE_REASSIGNED").count() == 0


def test_previous_owner_cannot_use_expired_token_or_upload(encounter):
    env, study = encounter
    old = (
        env["client"]
        .post(
            f"/api/workspace/cases/{study.id}/lease",
            headers=headers(env, "doc_a1"),
            json={"tab_id": "old-owner-tab-0001", "page_instance_id": "old-owner-page-0001"},
        )
        .json()
    )
    lease = env["db"].get(CaseLeaseModel, study.id)
    lease.acquired_at = datetime(1999, 12, 31)
    lease.expires_at = datetime(2000, 1, 1)
    env["db"].commit()
    assert assign(env, study).status_code == 200
    rejected = env["client"].post(
        "/api/reviews/batch",
        headers=headers(env, "doc_a1"),
        json={
            "study_id": study.id,
            "request_id": "stale-owner-review",
            "expected_revision": 0,
            "lease_token": old["lease_token"],
            "page_instance_id": "old-owner-page-0001",
            "reviews": [],
        },
    )
    assert rejected.status_code == 404, rejected.text
    rejected = env["client"].post(
        "/api/upload",
        headers=headers(env, "doc_a1"),
        data={"study_id": study.id, "laterality": "L"},
        files={"file": ("synthetic.png", b"not-decoded-because-forbidden", "image/png")},
    )
    assert rejected.status_code == 404, rejected.text


def test_separate_visits_and_legacy_reception_are_preserved(encounter, seed_historical_prelim):
    from backend.db.database import PatientModel

    env, study = encounter
    patient = PatientModel(
        id=f"patient-{env['prefix']}",
        facility_id=study.facility_id,
        display_name="Synthetic ownership patient",
        received_by_id=env["doc_a1"].id,
    )
    env["db"].add(patient)
    env["db"].flush()
    study.patient_id = patient.id
    other = StudyModel(
        id=f"history-{env['prefix']}",
        patient_id=patient.id,
        facility_id=study.facility_id,
        study_date="2026-01-01",
        status="PENDING",
        assignee_id=env["doc_a1"].id,
    )
    env["db"].add(other)
    env["db"].commit()
    _prepare_completed_case(env, other, "LOCKED", seed_historical_prelim)
    assert assign(env, study).status_code == 200
    env["db"].refresh(patient)
    env["db"].refresh(other)
    assert patient.received_by_id == other.assignee_id == env["doc_a1"].id


def test_account_deactivation_and_scope_changes_revoke_next_request(encounter):
    env, study = encounter
    env["doc_a1"].is_active = False
    env["db"].commit()
    assert env["client"].get(f"/api/cases/{study.id}", headers=headers(env, "doc_a1")).status_code == 401
    study.assignee_id = env["doc_a2"].id
    env["doc_a1"].is_active = True
    env["db"].flush()
    env["doc_a1"].facility_id = env["fac_b"].id
    env["db"].commit()
    assert env["client"].get(f"/api/cases/{study.id}", headers=headers(env, "doc_a1")).status_code == 404


def test_assignment_options_are_scoped_to_self_or_admin(encounter):
    env, study = encounter
    for who, expected in [("doc_a1", {env["doc_a1"].id}), ("admin_a", {env["doc_a1"].id, env["doc_a2"].id})]:
        response = env["client"].get(f"/api/cases/{study.id}/assignment-options", headers=headers(env, who))
        assert response.status_code == 200, response.text
        assert {doctor["id"] for doctor in response.json()["doctors"]} == expected
        assert response.json()["assignee_id"] == env["doc_a1"].id
    for who in ("doc_a2", "doc_b"):
        assert (
            env["client"].get(f"/api/cases/{study.id}/assignment-options", headers=headers(env, who)).status_code == 404
        )


def test_assignment_and_audit_rollback_together(encounter):
    from sqlalchemy import event

    env, study = encounter

    def fail_audit(_mapper, _connection, record):
        if record.action_type == "CASE_REASSIGNED":
            raise RuntimeError("Synthetic audit storage failure")

    event.listen(AuditLogModel, "before_insert", fail_audit)
    try:
        with pytest.raises(RuntimeError, match="Synthetic audit storage failure"):
            assign(env, study)
    finally:
        event.remove(AuditLogModel, "before_insert", fail_audit)
    env["db"].refresh(study)
    assert study.assignee_id == env["doc_a1"].id
    assert study.review_revision == 0
    assert env["db"].query(AuditLogModel).filter_by(entity_id=study.id, action_type="CASE_REASSIGNED").count() == 0


def test_initial_upload_rejects_assignment_change_away_and_back(encounter, monkeypatch, tmp_path):
    import cv2
    import numpy as np

    from backend.app.routers import inference
    from backend.db.database import ImageModel

    env, study = encounter
    original_decode = inference.decode_ultrasound_image
    monkeypatch.setattr(inference, "UPLOAD_DIR", str(tmp_path))

    def decode_then_reassign(*args, **kwargs):
        decoded = original_decode(*args, **kwargs)
        assert assign(env, study).status_code == 200
        assert assign(env, study, target=env["doc_a1"].id, revision=1).status_code == 200
        return decoded

    monkeypatch.setattr(inference, "decode_ultrasound_image", decode_then_reassign)
    pixels = np.full((300, 500), 90, dtype=np.uint8)
    pixels[60:240, 100:400] = 140
    _, encoded = cv2.imencode(".png", pixels)
    response = env["client"].post(
        "/api/upload",
        headers=headers(env, "doc_a1"),
        data={"study_id": study.id, "laterality": "L", "laterality_confirmation": f"L:{sha256(encoded.tobytes()).hexdigest()}"},
        files={"file": ("synthetic-aba.png", encoded.tobytes(), "image/png")},
    )
    assert response.status_code == 409, response.text
    env["db"].refresh(study)
    assert study.assignee_id == env["doc_a1"].id
    assert study.review_revision == 2
    assert env["db"].query(ImageModel).filter_by(study_id=study.id).count() == 0
    assert not list(tmp_path.glob("*.png"))
