import os

os.environ.setdefault("APP_JWT_SECRET", "test-secret-at-least-32-chars-long-12345")

import uuid

import pytest
from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.security import create_access_token
from backend.db.database import (
    AuditLogModel,
    CorrectionRequestModel,
    FacilityModel,
    NotificationModel,
    SessionLocal,
    StudyModel,
    UserModel,
    UserRoleGrantModel,
)
from tests.helpers.fixture_factory import create_test_image


@pytest.fixture
def correction_env():
    prefix = uuid.uuid4().hex[:8]
    test_db = SessionLocal()

    fac_a = FacilityModel(
        id=f"FAC-A-{prefix}",
        name=f"Facility Alpha {prefix}",
        facility_code=f"FA-{prefix}",
        is_active=True,
    )
    fac_b = FacilityModel(
        id=f"FAC-B-{prefix}",
        name=f"Facility Beta {prefix}",
        facility_code=f"FB-{prefix}",
        is_active=True,
    )
    test_db.add_all([fac_a, fac_b])
    test_db.commit()

    pwd_hash = None

    doc_a = UserModel(
        id=f"doc-a-{prefix}",
        username=f"doctor_a_{prefix}",
        full_name="Dr. Alpha",
        role="DOCTOR",
        role_grants=[UserRoleGrantModel(role="DOCTOR")],
        facility_id=fac_a.id,
        password_hash=pwd_hash,
        is_active=True,
    )
    tech_a = UserModel(
        id=f"tech-a-{prefix}",
        username=f"tech_a_{prefix}",
        full_name="Technician Alpha",
        role="SENIOR",
        facility_id=fac_a.id,
        password_hash=pwd_hash,
        is_active=True,
    )
    tech_b = UserModel(
        id=f"tech-b-{prefix}",
        username=f"tech_b_{prefix}",
        full_name="Technician Beta",
        role="SENIOR",
        facility_id=fac_b.id,
        password_hash=pwd_hash,
        is_active=True,
    )
    other_tech_a = UserModel(
        id=f"other-tech-a-{prefix}",
        username=f"other_tech_a_{prefix}",
        full_name="Other Technician Alpha",
        role="SENIOR",
        facility_id=fac_a.id,
        password_hash=pwd_hash,
        is_active=True,
    )
    tech_tk_a = UserModel(
        id=f"tech-tk-a-{prefix}",
        username=f"tech_tk_a_{prefix}",
        full_name="Legacy Technician Alpha",
        role="TK",
        facility_id=fac_a.id,
        password_hash=pwd_hash,
        is_active=True,
    )
    test_db.add_all([doc_a, tech_a, tech_b, other_tech_a, tech_tk_a])
    test_db.commit()

    token_doc_a = create_access_token({"sub": doc_a.username, "role": "DOCTOR", "facility_id": fac_a.id})
    token_tech_a = create_access_token({"sub": tech_a.username, "role": "TECHNICIAN", "facility_id": fac_a.id})
    token_tech_b = create_access_token({"sub": tech_b.username, "role": "TECHNICIAN", "facility_id": fac_b.id})
    token_other_tech_a = create_access_token(
        {"sub": other_tech_a.username, "role": "TECHNICIAN", "facility_id": fac_a.id}
    )
    token_tk_a = create_access_token({"sub": tech_tk_a.username, "role": "TK", "facility_id": fac_a.id})

    client = TestClient(app)
    try:
        yield {
            "client": client,
            "fac_a": fac_a,
            "fac_b": fac_b,
            "doc_a": doc_a,
            "tech_a": tech_a,
            "tech_b": tech_b,
            "other_tech_a": other_tech_a,
            "tech_tk_a": tech_tk_a,
            "token_doc_a": token_doc_a,
            "token_tech_a": token_tech_a,
            "token_tech_b": token_tech_b,
            "token_other_tech_a": token_other_tech_a,
            "token_tk_a": token_tk_a,
            "db": test_db,
            "prefix": prefix,
        }
    finally:
        test_db.close()


def test_legacy_correction_routes_fail_closed_without_side_effects(correction_env):
    client = correction_env["client"]
    db = correction_env["db"]
    doctor = correction_env["doc_a"]
    facility = correction_env["fac_a"]
    prefix = correction_env["prefix"]
    study = StudyModel(
        id=f"study-retired-correction-{prefix}",
        study_code=f"ST-RETIRED-{prefix}",
        study_date="2026-11-01",
        facility_id=facility.id,
        status="PENDING",
        assignee_id=doctor.id,
    )
    db.add(study)
    db.commit()
    image = create_test_image(db, study_id=study.id)
    existing_correction = CorrectionRequestModel(
        id=f"correction-preserved-{prefix}",
        study_id=study.id,
        doctor_id=doctor.id,
        status="PENDING",
        review_revision=0,
        reason="Existing synthetic correction record",
    )
    existing_notification = NotificationModel(
        id=f"notification-preserved-{prefix}",
        recipient_id=correction_env["tech_a"].id,
        facility_id=facility.id,
        study_id=study.id,
        event_type="CORRECTION_REQUESTED",
        title="Existing synthetic notification",
        message="Preserve this record while the legacy route is retired.",
        dedup_key=f"PRESERVE-CORRECTION:{prefix}",
    )
    existing_audit = AuditLogModel(
        entity_name="correction_request",
        entity_id=existing_correction.id,
        action_type="CORRECTION_REQUESTED",
        actor_id=doctor.id,
        details={"study_id": study.id, "preserve": True},
    )
    db.add_all([existing_correction, existing_notification, existing_audit])
    db.commit()

    headers = {"Authorization": f"Bearer {correction_env['token_doc_a']}"}
    post_body = {"technician_id": correction_env["tech_a"].id, "reason": "Legacy route"}
    put_body = {
        "correction_id": "legacy-correction-id",
        "base_revision": 0,
        "lease_token": "x" * 40,
        "page_instance_id": "legacy-correction-page-001",
        "draft_payload": {
            "images": [
                {
                    "image_id": "legacy-image-id",
                    "verified_mask_rle": {"shape": [512, 512], "first_val": 0, "counts": [262144]},
                    "notes": "",
                    "morphology": "",
                }
            ]
        },
    }
    study_snapshot = (study.status, study.review_revision, study.assignee_id)
    image_snapshot = (
        image.id,
        image.study_id,
        image.filename,
        image.raw_path,
        image.file_hash,
        image.source_content_sha256,
        image.laterality,
        image.quality_status,
    )
    correction_snapshot = (
        existing_correction.id,
        existing_correction.study_id,
        existing_correction.doctor_id,
        existing_correction.status,
        existing_correction.review_revision,
        existing_correction.reason,
        existing_correction.draft_payload,
    )
    notification_snapshot = (
        existing_notification.id,
        existing_notification.recipient_id,
        existing_notification.facility_id,
        existing_notification.study_id,
        existing_notification.event_type,
        existing_notification.title,
        existing_notification.message,
        existing_notification.is_read,
        existing_notification.dedup_key,
    )
    existing_audit_snapshot = (
        existing_audit.entity_name,
        existing_audit.entity_id,
        existing_audit.action_type,
        existing_audit.actor_id,
        existing_audit.details,
    )
    correction_audit_count = db.query(AuditLogModel).filter(AuditLogModel.entity_name == "correction_request").count()
    audit_count = db.query(AuditLogModel).count()

    unauthenticated_responses = [
        client.get(f"/api/workspace/cases/{study.id}/correction-technicians"),
        client.post(f"/api/cases/{study.id}/corrections", json=post_body),
        client.post(f"/api/workspace/cases/{study.id}/corrections", json=post_body),
        client.put(f"/api/cases/{study.id}/corrections", json=put_body),
        client.put(f"/api/workspace/cases/{study.id}/corrections", json=put_body),
    ]
    assert [response.status_code for response in unauthenticated_responses] == [401] * 5

    responses = [
        client.get(
            f"/api/workspace/cases/{study.id}/correction-technicians",
            headers=headers,
        ),
        client.post(f"/api/cases/{study.id}/corrections", headers=headers, json=post_body),
        client.post(f"/api/workspace/cases/{study.id}/corrections", headers=headers, json=post_body),
        client.put(f"/api/cases/{study.id}/corrections", headers=headers, json=put_body),
        client.put(f"/api/workspace/cases/{study.id}/corrections", headers=headers, json=put_body),
    ]

    assert [response.status_code for response in responses] == [410] * 5
    expected_detail = (
        "Luồng phân công hiệu chỉnh cho kỹ thuật viên đã ngừng hỗ trợ. "
        "Với ca còn cho phép chỉnh sửa, bác sĩ hãy mở ca trong Workstation "
        "để hiệu chỉnh mask và lưu rà soát."
    )
    assert [response.json()["detail"] for response in responses] == [expected_detail] * 5
    assert db.query(CorrectionRequestModel).filter(CorrectionRequestModel.study_id == study.id).count() == 1
    assert db.query(NotificationModel).filter(NotificationModel.study_id == study.id).count() == 1
    assert (
        db.query(AuditLogModel).filter(AuditLogModel.entity_name == "correction_request").count()
        == correction_audit_count
    )
    assert db.query(AuditLogModel).count() == audit_count
    db.refresh(study)
    db.refresh(image)
    db.refresh(existing_correction)
    db.refresh(existing_notification)
    db.refresh(existing_audit)
    assert (study.status, study.review_revision, study.assignee_id) == study_snapshot
    assert (
        image.id,
        image.study_id,
        image.filename,
        image.raw_path,
        image.file_hash,
        image.source_content_sha256,
        image.laterality,
        image.quality_status,
    ) == image_snapshot
    assert (
        existing_correction.id,
        existing_correction.study_id,
        existing_correction.doctor_id,
        existing_correction.status,
        existing_correction.review_revision,
        existing_correction.reason,
        existing_correction.draft_payload,
    ) == correction_snapshot
    assert (
        existing_notification.id,
        existing_notification.recipient_id,
        existing_notification.facility_id,
        existing_notification.study_id,
        existing_notification.event_type,
        existing_notification.title,
        existing_notification.message,
        existing_notification.is_read,
        existing_notification.dedup_key,
    ) == notification_snapshot
    assert (
        existing_audit.entity_name,
        existing_audit.entity_id,
        existing_audit.action_type,
        existing_audit.actor_id,
        existing_audit.details,
    ) == existing_audit_snapshot


@pytest.mark.parametrize("token_key", ["token_tech_a", "token_tk_a"])
def test_retired_noncanonical_role_cannot_open_or_lease_case_or_access_queue(correction_env, token_key):
    client = correction_env["client"]
    doctor = correction_env["doc_a"]
    facility = correction_env["fac_a"]
    prefix = correction_env["prefix"]
    db = correction_env["db"]
    study = StudyModel(
        id=f"study-reviewer-denied-{prefix}",
        study_code=f"ST-REVIEWER-DENIED-{prefix}",
        study_date="2026-11-01",
        facility_id=facility.id,
        status="SIGNED_PRELIM",
        assignee_id=doctor.id,
    )
    db.add(study)
    db.commit()

    headers = {"Authorization": f"Bearer {correction_env[token_key]}"}
    responses = [
        client.get(f"/api/cases/{study.id}", headers=headers),
        client.post(
            f"/api/workspace/cases/{study.id}/lease",
            headers=headers,
            json={"tab_id": "legacy-reviewer-tab-0001", "page_instance_id": "legacy-reviewer-page-0001"},
        ),
        client.post(
            "/api/workspace/cases/search",
            headers=headers,
            json={"limit": 20, "offset": 0},
        ),
        client.get(
            "/api/workspace/dashboard/summary?date=2026-11-01&queue=reviewer",
            headers=headers,
        ),
    ]

    assert [response.status_code for response in responses] == [403, 403, 403, 403]


def test_technician_blocked_from_clinical_actions(correction_env):
    """Technician cannot access clinical-only endpoints (e.g. creating cases, leases)."""
    client = correction_env["client"]
    token_tech_a = correction_env["token_tech_a"]

    # Technician attempts to create a clinical case
    resp = client.post(
        "/api/cases",
        headers={"Authorization": f"Bearer {token_tech_a}", "Idempotency-Key": str(uuid.uuid4())},
        json={"study_date": "2026-11-01", "active_ovary_side": "RIGHT"},
    )
    assert resp.status_code == 403, "Technician must not be allowed to perform clinical case creation"
