"""Real authenticated API coverage for encounter ownership (disposable DB only)."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import pytest
from test_case_assignment import assignment_env as assignment_env

from backend.db.database import AuditLogModel, CaseLeaseModel, StudyModel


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


@pytest.mark.parametrize("state", ["REVIEWED", "SIGNED_PRELIM", "APPROVED", "LOCKED"])
def test_completed_encounters_readonly_but_admin_can_reassign(encounter, state):
    env, study = encounter
    study.status = state
    env["db"].commit()
    assert env["client"].get(f"/api/cases/{study.id}", headers=headers(env, "doc_a2")).status_code == 404
    assert assign(env, study, who="doc_a2").status_code == 409
    response = assign(env, study, who="admin_a", target=env["doc_a2"].id)
    assert response.status_code == 200, response.text
    env["db"].refresh(study)
    assert study.status == state
    response = env["client"].post(
        f"/api/workspace/cases/{study.id}/lease",
        headers=headers(env, "doc_a2"),
        json={"tab_id": "completed-tab-00001", "page_instance_id": "completed-page-00001"},
    )
    assert response.status_code == (200 if state == "REVIEWED" else 409), response.text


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
        username=f"doc_a3_{env['prefix']}",
        full_name="Synthetic Third Physician",
        facility_id=study.facility_id,
        role="DOCTOR",
        is_active=True,
    )
    env["db"].add(third)
    env["db"].commit()
    env["doc_a3"] = third
    env["token_doc_a3"] = create_access_token({"sub": third.username, "uid": third.id})

    # Both requests carry the same version; the second must not overwrite it.
    def attempt(who):
        return assign(env, study, target=env[who].id, revision=0).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = list(pool.map(attempt, ["doc_a2", "doc_a3"]))
    assert sorted(statuses) == [200, 409]
    env["db"].refresh(study)
    assert study.assignee_id in (env["doc_a2"].id, third.id)
    assert env["db"].query(AuditLogModel).filter_by(entity_id=study.id, action_type="CASE_REASSIGNED").count() == 1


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


def test_separate_visits_and_legacy_reception_are_preserved(encounter):
    from backend.db.database import PatientDirectoryModel

    env, study = encounter
    patient = PatientDirectoryModel(
        id=f"patient-{env['prefix']}",
        facility_id=study.facility_id,
        display_name="Synthetic ownership patient",
        received_by_id=env["doc_a1"].id,
    )
    env["db"].add(patient)
    env["db"].flush()
    study.patient_directory_id = patient.id
    other = StudyModel(
        id=f"history-{env['prefix']}",
        patient_directory_id=patient.id,
        facility_id=study.facility_id,
        study_date="2026-01-01",
        status="LOCKED",
        assignee_id=env["doc_a1"].id,
    )
    env["db"].add(other)
    env["db"].commit()
    assert assign(env, study).status_code == 200
    env["db"].refresh(patient)
    env["db"].refresh(other)
    assert patient.received_by_id == other.assignee_id == env["doc_a1"].id


def test_account_deactivation_and_scope_changes_revoke_next_request(encounter):
    env, study = encounter
    env["doc_a1"].is_active = False
    env["db"].commit()
    assert env["client"].get(f"/api/cases/{study.id}", headers=headers(env, "doc_a1")).status_code == 401
    env["doc_a1"].is_active = True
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
        data={"study_id": study.id, "laterality": "L"},
        files={"file": ("synthetic-aba.png", encoded.tobytes(), "image/png")},
    )
    assert response.status_code == 409, response.text
    env["db"].refresh(study)
    assert study.assignee_id == env["doc_a1"].id
    assert study.review_revision == 2
    assert env["db"].query(ImageModel).filter_by(study_id=study.id).count() == 0
    assert not list(tmp_path.glob("*.png"))
