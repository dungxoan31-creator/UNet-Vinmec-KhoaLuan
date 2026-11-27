import os

os.environ.setdefault("APP_JWT_SECRET", "test-secret-at-least-32-chars-long-12345")

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.security import create_access_token
from backend.db.database import (
    AuditLogModel,
    CaseLeaseModel,
    FacilityModel,
    ImageModel,
    NotificationModel,
    PatientModel,
    ReviewModel,
    SessionLocal,
    StudyModel,
    UserModel,
    UserRoleGrantModel,
)


@pytest.fixture
def assignment_env():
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

    doc_a1 = UserModel(
        id=f"doc-a1-{prefix}",
        full_name="Dr. Alpha One",
        role="DOCTOR",
        facility_id=fac_a.id,
        is_active=True,
    )
    doc_a2 = UserModel(
        id=f"doc-a2-{prefix}",
        full_name="Dr. Alpha Two",
        role="DOCTOR",
        facility_id=fac_a.id,
        is_active=True,
    )
    doc_b = UserModel(
        id=f"doc-b-{prefix}",
        full_name="Dr. Beta",
        role="DOCTOR",
        facility_id=fac_b.id,
        is_active=True,
    )
    admin_fac_a = UserModel(
        id=f"admin-a-{prefix}",
        full_name="Admin Alpha",
        role="ADMIN",
        facility_id=fac_a.id,
        is_active=True,
    )
    # The system has a single ADMIN grant and it is global; the administrator may still have a
    # workplace facility. Both fixture names refer to that one account.
    admin_global = admin_fac_a
    test_db.add_all([doc_a1, doc_a2, doc_b, admin_fac_a])
    test_db.commit()

    token_doc_a1 = create_access_token({"sub": doc_a1.id, "uid": doc_a1.id, "role": "DOCTOR", "facility_id": fac_a.id})
    token_doc_a2 = create_access_token({"sub": doc_a2.id, "uid": doc_a2.id, "role": "DOCTOR", "facility_id": fac_a.id})
    token_doc_b = create_access_token({"sub": doc_b.id, "uid": doc_b.id, "role": "DOCTOR", "facility_id": fac_b.id})
    token_admin_a = create_access_token({"sub": admin_fac_a.id, "uid": admin_fac_a.id, "role": "ADMIN", "facility_id": fac_a.id})
    token_admin_global = create_access_token({"sub": admin_global.id, "uid": admin_global.id, "role": "ADMIN", "facility_id": None})

    client = TestClient(app)
    try:
        yield {
            "client": client,
            "fac_a": fac_a,
            "fac_b": fac_b,
            "doc_a1": doc_a1,
            "doc_a2": doc_a2,
            "doc_b": doc_b,
            "admin_fac_a": admin_fac_a,
            "admin_global": admin_global,
            "token_doc_a1": token_doc_a1,
            "token_doc_a2": token_doc_a2,
            "token_doc_b": token_doc_b,
            "token_admin_a": token_admin_a,
            "token_admin_global": token_admin_global,
            "db": test_db,
            "prefix": prefix,
        }
    finally:
        test_db.close()


def test_admin_assign_doctor_in_same_facility(assignment_env):
    """Facility admin assigns a doctor within the same facility -> 200 OK & notification created."""
    client = assignment_env["client"]
    db = assignment_env["db"]
    token_admin_a = assignment_env["token_admin_a"]
    doc_a1 = assignment_env["doc_a1"]
    fac_a = assignment_env["fac_a"]
    prefix = assignment_env["prefix"]

    study = StudyModel(
        id=f"study-as-1-{prefix}",
        study_date="2026-11-01",
        facility_id=fac_a.id,
        status="PENDING",
    )
    db.add(study)
    db.commit()

    resp = client.post(
        f"/api/workspace/cases/{study.id}/assign",
        headers={"Authorization": f"Bearer {token_admin_a}"},
        json={"assignee_id": doc_a1.id, "expected_revision": 0},
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["assignee_id"] == doc_a1.id

    # Verify DB update
    db.refresh(study)
    assert study.assignee_id == doc_a1.id

    # Verify notification created
    notif = (
        db.query(NotificationModel)
        .filter(
            NotificationModel.recipient_id == doc_a1.id,
            NotificationModel.study_id == study.id,
            NotificationModel.event_type == "CASE_ASSIGNED",
        )
        .first()
    )
    assert notif is not None
    assert notif.facility_id == fac_a.id
    assert notif.is_read is False


def test_assignment_rejects_inactive_or_non_doctor_and_deduplicates_noop(assignment_env):
    client = assignment_env["client"]
    db = assignment_env["db"]
    token_admin = assignment_env["token_admin_a"]
    fac = assignment_env["fac_a"]
    bac_si = assignment_env["doc_a1"]
    prefix = assignment_env["prefix"]
    study = StudyModel(
        id=f"study-as-hardening-{prefix}",
        study_date="2026-11-01",
        facility_id=fac.id,
        status="PENDING",
    )
    inactive = UserModel(
        id=f"inactive-doctor-{prefix}",
        full_name="Inactive Doctor",
        role="DOCTOR",
        facility_id=fac.id,
        is_active=False,
    )
    technician = UserModel(
        id=f"technician-{prefix}",
        full_name="Technician",
        facility_id=fac.id,
        is_active=True,
    )
    db.add_all([study, inactive, technician])
    db.commit()

    for target in (inactive, technician):
        phan_hoi = client.post(
            f"/api/workspace/cases/{study.id}/assign",
            headers={"Authorization": f"Bearer {token_admin}"},
            json={"assignee_id": target.id, "expected_revision": 0},
        )
        assert phan_hoi.status_code == 422, phan_hoi.text

    for _ in range(2):
        phan_hoi = client.post(
            f"/api/workspace/cases/{study.id}/assign",
            headers={"Authorization": f"Bearer {token_admin}"},
            json={"assignee_id": bac_si.id, "expected_revision": _},
        )
        assert phan_hoi.status_code == 200, phan_hoi.text
    assert (
        db.query(NotificationModel)
        .filter(
            NotificationModel.study_id == study.id,
            NotificationModel.event_type == "CASE_ASSIGNED",
        )
        .count()
        == 1
    )


def test_admin_assign_doctor_different_facility_forbidden(assignment_env):
    """Facility admin A cannot assign a doctor from facility B."""
    client = assignment_env["client"]
    db = assignment_env["db"]
    token_admin_a = assignment_env["token_admin_a"]
    doc_b = assignment_env["doc_b"]
    fac_a = assignment_env["fac_a"]
    prefix = assignment_env["prefix"]

    study = StudyModel(
        id=f"study-as-2-{prefix}",
        study_date="2026-11-01",
        facility_id=fac_a.id,
        status="PENDING",
    )
    db.add(study)
    db.commit()

    resp = client.post(
        f"/api/workspace/cases/{study.id}/assign",
        headers={"Authorization": f"Bearer {token_admin_a}"},
        json={"assignee_id": doc_b.id, "expected_revision": 0},
    )
    assert resp.status_code == 403, resp.text


def test_admin_assign_active_lease_conflict_409(assignment_env):
    """Reassigning while an active lease is held returns 409 Conflict without revoking the lease."""
    client = assignment_env["client"]
    db = assignment_env["db"]
    token_admin_a = assignment_env["token_admin_a"]
    doc_a1 = assignment_env["doc_a1"]
    doc_a2 = assignment_env["doc_a2"]
    fac_a = assignment_env["fac_a"]
    prefix = assignment_env["prefix"]

    study = StudyModel(
        id=f"study-as-3-{prefix}",
        study_date="2026-11-01",
        facility_id=fac_a.id,
        status="PENDING",
        assignee_id=doc_a1.id,
    )
    db.add(study)
    db.commit()

    active_lease = CaseLeaseModel(
        study_id=study.id,
        owner_user_id=doc_a1.id,
        tab_id="tab-1",
        page_instance_id="page-inst-1",
        token_hash="token-hash-12345",
        acquired_at=datetime.now(UTC),
        expires_at=datetime.now(UTC) + timedelta(minutes=15),
    )
    db.add(active_lease)
    db.commit()

    resp = client.post(
        f"/api/workspace/cases/{study.id}/assign",
        headers={"Authorization": f"Bearer {token_admin_a}"},
        json={"assignee_id": doc_a2.id, "expected_revision": 0},
    )
    assert resp.status_code == 409, resp.text

    # Lease must still be intact
    lease_in_db = db.query(CaseLeaseModel).filter(CaseLeaseModel.study_id == study.id).first()
    assert lease_in_db is not None
    assert lease_in_db.token_hash == "token-hash-12345"


def test_assign_blocked_by_live_lease_names_holder(assignment_env):
    """Admin assign blocked by active lease includes holder name and expiry in 409 detail."""
    client = assignment_env["client"]
    db = assignment_env["db"]
    token_admin_a = assignment_env["token_admin_a"]
    doc_a1 = assignment_env["doc_a1"]
    doc_a2 = assignment_env["doc_a2"]
    fac_a = assignment_env["fac_a"]
    prefix = assignment_env["prefix"]

    study = StudyModel(
        id=f"study-as-holder-{prefix}",
        study_date="2026-11-01",
        facility_id=fac_a.id,
        status="PENDING",
        assignee_id=doc_a1.id,
    )
    db.add(study)
    db.commit()

    active_lease = CaseLeaseModel(
        study_id=study.id,
        owner_user_id=doc_a1.id,
        tab_id="tab-1",
        page_instance_id="page-inst-1",
        token_hash="token-hash-holder-12345",
        acquired_at=datetime.now(UTC),
        expires_at=datetime.now(UTC) + timedelta(minutes=15),
    )
    db.add(active_lease)
    db.commit()

    resp = client.post(
        f"/api/workspace/cases/{study.id}/assign",
        headers={"Authorization": f"Bearer {token_admin_a}"},
        json={"assignee_id": doc_a2.id, "expected_revision": 0},
    )
    assert resp.status_code == 409, resp.text
    detail = resp.json()["detail"]
    assert doc_a1.full_name in detail
    assert "hết hạn lúc" in detail


@pytest.mark.parametrize("claim_prefix", ["/api/workspace/cases", "/api/cases"])  # legacy alias shares the handler
def test_doctor_self_claim_unassigned_case(assignment_env, claim_prefix):
    """Doctor self-claims an unassigned case -> 200 OK, no notification to self."""
    client = assignment_env["client"]
    db = assignment_env["db"]
    token_doc_a1 = assignment_env["token_doc_a1"]
    doc_a1 = assignment_env["doc_a1"]
    fac_a = assignment_env["fac_a"]
    prefix = assignment_env["prefix"]

    study = StudyModel(
        id=f"study-cl-1-{prefix}-{len(claim_prefix)}",
        study_date="2026-11-01",
        facility_id=fac_a.id,
        status="PENDING",
        assignee_id=None,
    )
    db.add(study)
    db.commit()

    resp = client.post(
        f"{claim_prefix}/{study.id}/claim",
        headers={"Authorization": f"Bearer {token_doc_a1}"},
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["status"] == "CLAIMED"
    assert data["assignee_id"] == doc_a1.id

    db.refresh(study)
    assert study.assignee_id == doc_a1.id

    # Self-claim must NOT produce a notification for self
    notif = (
        db.query(NotificationModel)
        .filter(
            NotificationModel.recipient_id == doc_a1.id,
            NotificationModel.study_id == study.id,
        )
        .first()
    )
    assert notif is None, "Self-claim must not generate a notification to oneself"


def test_doctor_claim_already_assigned_case_conflict(assignment_env):
    """Doctor attempting to claim a case that already has an assignee gets 409 Conflict."""
    client = assignment_env["client"]
    db = assignment_env["db"]
    token_doc_a2 = assignment_env["token_doc_a2"]
    doc_a1 = assignment_env["doc_a1"]
    fac_a = assignment_env["fac_a"]
    prefix = assignment_env["prefix"]

    study = StudyModel(
        id=f"study-cl-2-{prefix}",
        study_date="2026-11-01",
        facility_id=fac_a.id,
        status="PENDING",
        assignee_id=doc_a1.id,
    )
    db.add(study)
    db.commit()

    resp = client.post(
        f"/api/workspace/cases/{study.id}/claim",
        headers={"Authorization": f"Bearer {token_doc_a2}"},
    )
    assert resp.status_code == 409, resp.text


def test_clinical_read_requires_assignment_or_clinical_supervisor(assignment_env):
    """Doctors in the same facility cannot view cases assigned to each other; only Clinical Admin can."""
    client = assignment_env["client"]
    db = assignment_env["db"]
    token_doc_a1 = assignment_env["token_doc_a1"]
    token_doc_a2 = assignment_env["token_doc_a2"]
    token_admin_a = assignment_env["token_admin_a"]
    doc_a1 = assignment_env["doc_a1"]
    fac_a = assignment_env["fac_a"]
    prefix = assignment_env["prefix"]

    study = StudyModel(
        id=f"study-isolation-{prefix}",
        study_date="2026-11-14",
        facility_id=fac_a.id,
        status="PENDING",
        assignee_id=doc_a1.id,
    )
    db.add(study)
    db.commit()

    # 1. Doctor A1 (owner/assignee) can view the case details
    resp_doc_a1 = client.get(
        f"/api/cases/{study.id}",
        headers={"Authorization": f"Bearer {token_doc_a1}"},
    )
    assert resp_doc_a1.status_code == 200, resp_doc_a1.text

    # 2. Doctor A2 (other doctor in same facility) CANNOT view Doctor A1's case (404 masked for privacy)
    resp_doc_a2 = client.get(
        f"/api/cases/{study.id}",
        headers={"Authorization": f"Bearer {token_doc_a2}"},
    )
    assert resp_doc_a2.status_code == 404, resp_doc_a2.text
    assert (
        db.query(AuditLogModel)
        .filter_by(
            entity_name="study",
            entity_id=study.id,
            action_type="CLINICAL_CASE_ACCESS_DENIED",
            actor_id=assignment_env["doc_a2"].username,
        )
        .one()
        .details["outcome"]
        == "DENIED"
    )

    # 3. Doctor A2 listing cases does not see Doctor A1's case
    list_doc_a2 = client.get(
        "/api/cases",
        headers={"Authorization": f"Bearer {token_doc_a2}"},
    )
    assert list_doc_a2.status_code == 200
    returned_ids_a2 = [c["id"] for c in list_doc_a2.json()]
    assert study.id not in returned_ids_a2

    # 4. IT Admin (role ADMIN without DOCTOR grant) cannot access clinical cases directly (403)
    resp_it_admin = client.get(
        f"/api/cases/{study.id}",
        headers={"Authorization": f"Bearer {token_admin_a}"},
    )
    assert resp_it_admin.status_code == 403, resp_it_admin.text

    # 5. Dual-role Clinical Admin (ADMIN + DOCTOR grant) CAN view all cases in facility for supervision
    clinical_admin = db.query(UserModel).join(UserRoleGrantModel).filter(UserRoleGrantModel.role == "ADMIN").first()
    old_fac = clinical_admin.facility_id
    old_ev = clinical_admin.email_verified
    clinical_admin.facility_id = fac_a.id
    clinical_admin.email_verified = True
    if not db.query(UserRoleGrantModel).filter_by(user_id=clinical_admin.id, role="DOCTOR").first():
        db.add(UserRoleGrantModel(user_id=clinical_admin.id, role="DOCTOR"))
    db.commit()

    try:
        token_clinical_admin = create_access_token(
            {
                "sub": clinical_admin.id,
                "uid": clinical_admin.id,
                "role": "ADMIN",
                "facility_id": fac_a.id,
            }
        )

        resp_clinical_admin = client.get(
            f"/api/cases/{study.id}",
            headers={"Authorization": f"Bearer {token_clinical_admin}"},
        )
        assert resp_clinical_admin.status_code == 200, resp_clinical_admin.text
        assert resp_clinical_admin.json()["study_id"] == study.id

        # Clinical Admin also sees Doctor A1's case in the clinical cases list
        list_clinical_admin = client.get(
            "/api/cases",
            headers={"Authorization": f"Bearer {token_clinical_admin}"},
        )
        assert list_clinical_admin.status_code == 200
        returned_ids_admin = [c["id"] for c in list_clinical_admin.json()]
        assert study.id in returned_ids_admin
    finally:
        clinical_admin.facility_id = old_fac
        clinical_admin.email_verified = old_ev
        db.commit()


@pytest.fixture
def worklist_env(assignment_env):
    from backend.db.database import PatientModel

    env = assignment_env
    db = env["db"]
    patient = PatientModel(
        id=f"worklist-patient-{env['prefix']}",
        facility_id=env["fac_a"].id,
        display_name="Nguyễn Thị Minh Ngọc",
    )
    db.add(patient)
    for index in range(12):
        db.add(
            StudyModel(
                id=f"worklist-{env['prefix']}-{index:02}",
                facility_id=env["fac_a"].id,
                patient_id=patient.id if index else None,
                assignee_id=env["doc_a2"].id if index else None,
                study_date=f"2026-11-{index + 1:02} 09:15",
                status="ANALYZED" if index % 2 else "PENDING",
                exam_status="IN_PROGRESS" if index % 2 else "WAITING",
                images=[ImageModel(id=f"worklist-image-{env['prefix']}-{index}", filename="test.png", raw_path="test.png")] if index % 2 else [],
                clinical_indication=f"worklist-{env['prefix']}",
            )
        )
    db.add(
        StudyModel(
            id=f"foreign-worklist-{env['prefix']}",
            facility_id=env["fac_b"].id,
            study_date="2026-11-15",
            status="PENDING",
            clinical_indication=f"worklist-{env['prefix']}",
            assignee_id=env["doc_b"].id,
        )
    )
    db.commit()
    return env


@pytest.fixture
def clinical_admin_access(assignment_env):
    db = assignment_env["db"]
    admin = db.query(UserModel).join(UserRoleGrantModel).filter(UserRoleGrantModel.role == "ADMIN").one()
    old_facility, old_verified = admin.facility_id, admin.email_verified
    admin.facility_id = assignment_env["fac_a"].id
    admin.email_verified = True
    # A clinical supervisor is the administrator who also holds the DOCTOR grant.
    added = db.query(UserRoleGrantModel).filter_by(user_id=admin.id, role="DOCTOR").first() is None
    if added:
        db.add(UserRoleGrantModel(user_id=admin.id, role="DOCTOR"))
    db.commit()
    db.expire(admin, ["role_grants"])
    try:
        yield admin, {"Authorization": f"Bearer {create_access_token({'sub': admin.id, 'uid': admin.id})}"}
    finally:
        admin.facility_id, admin.email_verified = old_facility, old_verified
        if added:
            db.query(UserRoleGrantModel).filter_by(user_id=admin.id, role="DOCTOR").delete()
        db.commit()


@pytest.mark.parametrize("dual_role", [False, True])
def test_worklist_and_dashboard_scope_excludes_unassigned_for_doctor(assignment_env, clinical_admin_access, dual_role):
    env = assignment_env
    db = env["db"]
    cases = [
        ("own", env["fac_a"].id, env["doc_a1"].id),
        ("other", env["fac_a"].id, env["doc_a2"].id),
        ("unassigned", env["fac_a"].id, None),
        ("foreign", env["fac_b"].id, env["doc_b"].id),
    ]
    for name, facility_id, assignee_id in cases:
        db.add(
            StudyModel(
                id=f"scope-{env['prefix']}-{name}",
                facility_id=facility_id,
                assignee_id=assignee_id,
                study_date="2026-11-15 09:15",
                status="PENDING",
            )
        )
    db.commit()
    headers = {"Authorization": f"Bearer {env['token_doc_a1']}"}
    if dual_role:
        _, headers = clinical_admin_access
    visible = ("own", "other", "unassigned") if dual_role else ("own",)
    expected = {f"scope-{env['prefix']}-{name}" for name in visible}
    for path in ("/api/cases", "/api/workspace/cases"):
        response = env["client"].get(path, headers=headers)
        assert response.status_code == 200, response.text
        assert {row["id"] for row in response.json()} == expected
    response = env["client"].post("/api/workspace/cases/search", headers=headers, json={})
    assert response.status_code == 200, response.text
    assert response.json()["total"] == len(expected)
    assert {row["study_id"] for row in response.json()["items"]} == expected
    response = env["client"].get(
        "/api/workspace/dashboard/summary?date=2026-11-15",
        headers=headers,
    )
    assert response.status_code == 200, response.text
    assert response.json()["counts"] == {
        "today": len(expected),
        "pending": len(expected),
        "waiting": len(expected),
        "in_progress": 0,
        "completed": 0,
    }
    assert {row["study_id"] for row in response.json()["items"]} == expected


def test_dashboard_counts_exam_status_independently_of_selected_date(assignment_env):
    env = assignment_env
    headers = {"Authorization": f"Bearer {env['token_doc_a1']}"}
    db = env["db"]
    route = "/api/workspace/dashboard/summary?date=2026-11-15"
    assert env["client"].get(route, headers=headers).json()["counts"] == dict.fromkeys(
        ("today", "pending", "waiting", "in_progress", "completed"), 0
    )
    dash_pat = PatientModel(
        id=f"pat-dash-{env['prefix']}",
        facility_id=env["fac_a"].id,
        patient_code=f"PID-DASH-{env['prefix']}",
        display_name="Dashboard Patient",
    )
    db.add(dash_pat)
    db.flush()

    # 1. WAITING
    db.add(StudyModel(
        id=f"dashboard-{env['prefix']}-WAITING",
        facility_id=env["fac_a"].id,
        assignee_id=env["doc_a1"].id,
        study_date="2026-11-15",
        exam_status="WAITING",
    ))
    # 2. IN_PROGRESS
    db.add(StudyModel(
        id=f"dashboard-{env['prefix']}-IN_PROGRESS",
        facility_id=env["fac_a"].id,
        assignee_id=env["doc_a1"].id,
        study_date="2026-11-14 09:15",
        exam_status="IN_PROGRESS",
        images=[ImageModel(id=f"dashboard-image-{env['prefix']}", filename="test.png", raw_path="test.png")],
    ))
    # 3. COMPLETED (created compliant with clinical integrity trigger)
    comp_img = ImageModel(
        id=f"dashboard-comp-img-{env['prefix']}",
        filename="comp.png",
        raw_path="comp.png",
        laterality="L",
        quality_status="ACCEPTED",
    )
    comp_study = StudyModel(
        id=f"dashboard-{env['prefix']}-COMPLETED",
        facility_id=env["fac_a"].id,
        assignee_id=env["doc_a1"].id,
        patient_id=dash_pat.id,
        ovary_side="LEFT",
        study_date="2026-11-15 12:00",
        exam_status="IN_PROGRESS",
        images=[comp_img],
    )
    db.add(comp_study)
    db.flush()
    db.add(ReviewModel(
        id=f"dashboard-comp-rev-{env['prefix']}",
        image_id=comp_img.id,
        doctor_id=env["doc_a1"].id,
        verified_mask_rle={"counts": [1], "size": [1, 1]},
    ))
    comp_study.report_status = "REVIEWED"
    comp_study.exam_status = "COMPLETED"
    db.commit()
    response = env["client"].get(route, headers=headers)
    assert response.status_code == 200, response.text
    assert response.json()["counts"] == {
        "today": 2,
        "pending": 2,
        "waiting": 1,
        "in_progress": 1,
        "completed": 1,
    }
    assert len(response.json()["items"]) == 2


def test_worklist_names_follow_patient_and_assignment_with_server_pagination(worklist_env, clinical_admin_access):
    env = worklist_env
    db = env["db"]
    client = env["client"]
    _, headers = clinical_admin_access
    payload = {"search": f"worklist-{env['prefix']}", "limit": 10, "sort": "visit_no", "direction": "asc"}
    response = client.post("/api/workspace/cases/search", headers=headers, json=payload)
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["total"] == 12
    assert len(data["items"]) == 10
    assert data["items"][0]["patient_name"] is None
    assert data["items"][0]["assigned_physician_name"] is None
    assert data["items"][1]["patient_name"] == "Nguyễn Thị Minh Ngọc"
    assert data["items"][1]["assigned_physician_name"] == env["doc_a2"].full_name
    assert data["items"][1]["assigned_physician_name"] != env["admin_fac_a"].full_name
    second = client.post("/api/workspace/cases/search", headers=headers, json={**payload, "offset": 10}).json()
    expected_visits = [
        row.visit_no
        for row in db.query(StudyModel)
        .filter(
            StudyModel.clinical_indication == payload["search"],
            StudyModel.facility_id == env["fac_a"].id,
        )
        .order_by(StudyModel.visit_no)
        .all()
    ]
    assert [row["visit_no"] for row in second["items"]] == expected_visits[10:]
    for sort in ("visit_no", "study_date"):
        result = client.post(
            "/api/workspace/cases/search", headers=headers, json={**payload, "sort": sort, "direction": "desc"}
        ).json()
        assert result["items"][0][sort] == max(row[sort] for row in data["items"] + second["items"])
    result = client.post(
        "/api/workspace/cases/search", headers=headers, json={**payload, "sort": "status", "direction": "asc"}
    ).json()
    assert [row["exam_status"] for row in result["items"]] == ["IN_PROGRESS"] * 6 + ["WAITING"] * 4
    doctor = client.post(
        "/api/workspace/cases/search", headers={"Authorization": f"Bearer {env['token_doc_a1']}"}, json=payload
    ).json()
    assert doctor == {"total": 0, "items": []}


def test_patient_history_filters_by_directory_identity_and_facility(worklist_env):
    env = worklist_env
    directory_id = f"worklist-patient-{env['prefix']}"
    url = "/api/workspace/cases/search"
    payload = {"patient_directory_id": directory_id, "limit": 2}
    response = env["client"].post(
        url,
        json=payload,
        headers={
            "Authorization": f"Bearer {env['token_doc_a2']}",
        },
    )
    assert response.status_code == 200, response.text
    assert response.json()["total"] == 11
    assert [row["patient_directory_id"] for row in response.json()["items"]] == [directory_id] * 2

    foreign = env["client"].post(
        url,
        json=payload,
        headers={
            "Authorization": f"Bearer {env['token_doc_b']}",
        },
    )
    assert foreign.status_code == 200, foreign.text
    assert foreign.json() == {"items": [], "total": 0}


def test_worklist_physician_matches_intake_responsible_doctor(worklist_env, clinical_admin_access):
    from backend.db.database import PatientModel

    env = worklist_env
    db = env["db"]
    patient = db.get(PatientModel, f"worklist-patient-{env['prefix']}")
    patient.received_by_id = env["doc_a1"].id
    study = db.get(StudyModel, f"worklist-{env['prefix']}-01")
    study.assignee_id = None
    db.commit()
    # Clinical admins can inspect unassigned cases as well as assigned cases.
    _, headers = clinical_admin_access
    response = env["client"].post(
        "/api/workspace/cases/search",
        headers=headers,
        json={
            "search": f"worklist-{env['prefix']}",
            "limit": 100,
        },
    )
    assert response.status_code == 200, response.text
    items = {row["study_id"]: row for row in response.json()["items"]}
    # The encounter remains authoritative despite conflicting patient defaults.
    assert items[study.id]["assigned_physician_name"] is None
    assert items[f"worklist-{env['prefix']}-02"]["assigned_physician_name"] == env["doc_a2"].full_name
    intake = env["client"].get("/api/patient-directory", headers=headers)
    assert intake.status_code == 200, intake.text
    intake_patient = next(row for row in intake.json()["items"] if row["id"] == patient.id)
    assert intake_patient["responsible_doctor_id"] == env["doc_a2"].id
    assert items[f"worklist-{env['prefix']}-00"]["assigned_physician_name"] is None


def test_worklist_browser_with_real_api_and_database(worklist_env, clinical_admin_access, tmp_path):
    """Render the production module/CSS against real API routes in the isolated test DB."""
    import json
    from collections import Counter
    from urllib.parse import urlsplit

    import cv2
    import numpy as np

    playwright = pytest.importorskip("playwright.sync_api")
    expect, sync_playwright = playwright.expect, playwright.sync_playwright

    from backend.db.database import ImageModel, PatientModel

    env = worklist_env
    db = env["db"]
    patient = db.get(PatientModel, f"worklist-patient-{env['prefix']}")
    patient.display_name = "Nguyễn Thị Minh Ngọc Phương Anh Hoàng Bảo Châu"
    patient.received_by_id = env["doc_a1"].id
    env["doc_a1"].full_name = "Trần Nguyễn Hoàng Minh Phương Thanh Bảo Ngọc"
    db.get(StudyModel, f"worklist-{env['prefix']}-01").assignee_id = None
    image_path = tmp_path / "ultrasound.png"
    cv2.imwrite(str(image_path), np.full((64, 64), 128, dtype=np.uint8))
    db.delete(db.get(ImageModel, f"worklist-image-{env['prefix']}-1"))
    db.flush()  # the database allows at most two active images per study at every statement
    for side in ("L", "R"):
        db.add(
            ImageModel(
                id=f"wl-{env['prefix']}-{side}",
                study_id=f"worklist-{env['prefix']}-01",
                filename=f"{side}.png",
                raw_path=str(image_path),
                laterality=side,
            )
        )
    db.commit()
    client = env["client"]
    clinical_admin, headers = clinical_admin_access
    db.get(StudyModel, f"worklist-{env['prefix']}-02").assignee_id = clinical_admin.id
    db.commit()
    api_calls = Counter()
    payloads = []
    html = """<!doctype html><html lang="vi"><head><meta charset="utf-8">
      <link rel="stylesheet" href="/static/css/workspace.css">
      <link rel="stylesheet" href="/static/css/workstation-premium.css">
      </head><body><main id="main" style="margin:24px;max-width:1200px"></main>
      <dialog id="modal"></dialog><div id="toasts"></div>
      <script type="module">
        import {state} from '/static/app/state.js';
        import {renderWorklist} from '/static/app/worklist.js';
        state.user = {id: USER_ID, roles: ['ADMIN', 'DOCTOR']};
        window.cleanupWorklist = await renderWorklist(document.querySelector('#main'));
      </script></body></html>""".replace("USER_ID", json.dumps(clinical_admin.id))

    def route_request(route):
        request = route.request
        path = urlsplit(request.url).path
        if path == "/__worklist_test":
            route.fulfill(status=200, content_type="text/html", body=html)
            return
        api_calls[path] += 1
        if path == "/api/workspace/cases/search":
            payloads.append(request.post_data_json)
        response = client.request(
            request.method,
            path,
            content=request.post_data,
            headers={**headers, "Content-Type": request.headers.get("content-type", "")},
        )
        route.fulfill(
            status=response.status_code,
            headers={"content-type": response.headers.get("content-type", "")},
            body=response.content,
        )

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, channel="msedge" if os.name == "nt" else None)
        context = browser.new_context(viewport={"width": 1440, "height": 1000}, timezone_id="Asia/Ho_Chi_Minh")
        page = context.new_page()
        errors = []
        failed_responses = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("console", lambda message: errors.append(message.text) if message.type == "error" else None)
        page.on(
            "response",
            lambda response: failed_responses.append((response.status, urlsplit(response.url).path))
            if response.status >= 400
            else None,
        )
        page.route("**/*", route_request)
        try:
            page.goto("http://testserver/__worklist_test")
            expect(page.locator("#caseResults tbody tr")).to_have_count(10)
            page.locator("[data-sort=visit_no]").click()
            expect(page.locator("th[aria-sort=ascending]")).to_have_count(1)
            expect(page.locator("#caseResults th")).to_have_text(
                [
                    "Mã ca khám ↑",
                    "Tên bệnh nhân",
                    "Bác sĩ phụ trách",
                    "Ảnh siêu âm",
                    "Trạng thái",
                    "Ngày khám",
                    "Thao tác",
                ]
            )
            rows = page.locator("#caseResults tbody tr")
            expect(rows.nth(0).locator("td").nth(1)).to_have_text("—")
            expect(rows.nth(0).locator("td").nth(2)).to_have_text("Chưa phân công")
            expect(rows.nth(1).locator("td").nth(1)).to_have_text(patient.display_name)
            assert rows.nth(1).locator(".case-name").first.get_attribute("title") == patient.display_name
            expect(rows.nth(1).locator("td").nth(2)).to_have_text("Chưa phân công")
            expect(rows.nth(1).locator("td").nth(5)).to_have_text("02/11/2026 09:15")
            expect(rows.nth(1).locator("img")).to_have_count(2)
            assert (
                rows.nth(1)
                .locator("img")
                .evaluate_all('(imgs) => imgs.every(i => i.complete && i.naturalWidth > 0 && i.loading === "lazy")')
            )
            assert rows.nth(1).locator("td a").first.get_attribute("href") == f"#case/worklist-{env['prefix']}-01"
            expect(rows.nth(1).locator("td").nth(4)).to_have_text("Đang khám")
            open_link = rows.nth(1).get_by_role("link", name="Xem ca", exact=True)
            assert open_link.get_attribute("href") == f"#viewer/worklist-{env['prefix']}-01"
            open_link.focus()
            page.keyboard.press("Enter")
            assert page.url.endswith(f"#viewer/worklist-{env['prefix']}-01")
            for width in (1440, 1024, 768):
                page.set_viewport_size({"width": width, "height": 1000})
                assert rows.nth(1).bounding_box()["height"] <= 60
                assert page.locator(".case-name").nth(2).evaluate("(e) => e.scrollWidth > e.clientWidth")
                if width >= 1024:
                    assert page.locator("#caseResults .table-wrap").evaluate(
                        "(e) => e.scrollWidth <= e.clientWidth + 1"
                    )
                page.screenshot(path=str(tmp_path / f"worklist-{width}.png"), full_page=True)
            page.locator("#pageNext").click()
            expect(rows).to_have_count(2)
            expect(page.locator(".pagination")).to_contain_text("12 ca · Trang 2/2")
            expect(page.locator("#pageNext")).to_be_disabled()
            for sort in ("status", "study_date"):
                page.locator(f"[data-sort={sort}]").click()
                expect(page.locator(f"[data-sort={sort}]")).to_contain_text("↑")
                assert payloads[-1]["sort"] == sort and payloads[-1]["offset"] == 0
                page.locator(f"[data-sort={sort}]").click()
                expect(page.locator(f"[data-sort={sort}]")).to_contain_text("↓")
                assert payloads[-1]["direction"] == "desc"
            page.locator("[data-sort=visit_no]").click()
            expect(page.locator("[data-sort=visit_no]")).to_contain_text("↑")
            page.locator("#pageNext").click()
            expect(rows).to_have_count(2)
            page.locator("#caseGridView").click()
            expect(page.locator(".worklist-grid-card")).to_have_count(2)
            expect(page.locator(".pagination")).to_contain_text("Trang 2/2")
            page.locator("#caseTableView").click()
            expect(rows).to_have_count(2)
            page.locator("#pagePrev").click()
            expect(rows).to_have_count(10)
            page.set_viewport_size({"width": 390, "height": 900})
            page.locator("#caseGridView").click()
            expect(page.locator(".worklist-grid-card")).to_have_count(10)
            expect(page.locator(".worklist-grid-card").nth(1)).to_contain_text(patient.display_name)
            expect(page.locator(".worklist-grid-card").nth(1)).to_contain_text("Chưa phân công")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            page.screenshot(path=str(tmp_path / "worklist-390.png"), full_page=True)
            for side in ("L", "R"):
                assert api_calls[f"/api/images/wl-{env['prefix']}-{side}/source.png"] == 1
            expect(page.locator("#caseStatus option")).to_have_text(["Tất cả", "Chưa khám xong", "Khám xong"])
            with page.expect_response(lambda response: response.url.endswith("/api/workspace/cases/search")):
                page.locator("#caseStatus").select_option("OPEN")
            expect(page.locator(".worklist-grid-card")).to_have_count(10)
            assert payloads[-1]["exam_statuses"] == ["WAITING", "IN_PROGRESS"] and payloads[-1]["offset"] == 0
            page.locator("#caseDate").fill("2026-11-02")
            expect(page.locator(".worklist-grid-card")).to_have_count(1)
            page.locator("#caseSearch").fill("no-matching-case")
            expect(page.locator("#caseResults")).to_contain_text("Không có ca phù hợp")
            page.locator("#caseSearch").fill("")
            page.locator("#caseDate").fill("")
            page.locator("#caseStatus").select_option("OPEN")
            waiting_cards = page.locator(".worklist-grid-card")
            expect(waiting_cards).to_have_count(10)
            select_images = waiting_cards.get_by_role("link", name="Mở ca khám").first
            target = select_images.get_attribute("href")
            assert target and target.startswith("#viewer/")
            await_start_count = sum(count for url, count in api_calls.items() if url.endswith("/exam-status"))
            select_images.click()
            assert page.evaluate("location.hash") == target
            assert sum(count for url, count in api_calls.items() if url.endswith("/exam-status")) == await_start_count
            page.locator("#caseStatus").select_option("OPEN")
            expect(waiting_cards).to_have_count(10)
            # The same real UI/API must show a personal empty state for an unassigned doctor.
            headers = {"Authorization": f"Bearer {env['token_doc_a1']}"}
            html = html.replace(json.dumps(clinical_admin.id), json.dumps(env["doc_a1"].id)).replace(
                "roles: ['ADMIN', 'DOCTOR']",
                "roles: ['DOCTOR']",
            )
            page.reload()
            expect(page.locator("#main")).to_contain_text("Các ca khám được phân công cho bạn.")
            expect(page.locator(".worklist-grid-card")).to_have_count(0)
            expect(page.locator(".pagination")).to_contain_text("0 ca")
            with page.expect_response(
                lambda response: response.url.endswith("/api/workspace/cases/search")
            ) as filtered_after_switch:
                page.locator("#caseSearch").fill("no-matching-case")
            assert filtered_after_switch.value.ok
            expect(page.locator("#caseResults")).to_contain_text("Thử bỏ bớt bộ lọc hoặc tải ảnh cho ca mới.")

            # Transfer an in-progress exam using the actual admin dialog and API.
            transfer_id = f"worklist-{env['prefix']}-03"
            headers = {"Authorization": f"Bearer {env['token_admin_a']}"}
            page.evaluate(
                "async id => { const module = await import('/static/app/case-assignment.js');"
                " await module.openCaseAssignment(id); }",
                transfer_id,
            )
            dialog = page.locator("#modal[open]")
            expect(dialog.get_by_role("heading", name="Đổi bác sĩ phụ trách")).to_be_visible()
            dialog.locator("select").select_option(env["doc_a1"].id)
            with page.expect_response(lambda response: response.url.endswith(f"/{transfer_id}/assign")) as transfer:
                dialog.get_by_role("button", name="Lưu thay đổi").click()
            assert transfer.value.ok
            transferred_revision = transfer.value.json()["review_revision"]
            expect(dialog).to_have_count(0)

            headers = {"Authorization": f"Bearer {env['token_doc_a1']}"}
            page.reload()
            transferred_row = page.locator(f'[data-exam-row="{transfer_id}"]')
            expect(transferred_row).to_contain_text("Đang khám")
            expect(transferred_row.get_by_role("link", name="Tiếp tục khám")).to_be_visible()

            headers = {"Authorization": f"Bearer {env['token_doc_a2']}"}
            html = html.replace(json.dumps(env["doc_a1"].id), json.dumps(env["doc_a2"].id))
            page.reload()
            expect(page.locator("[data-exam-row]").first).to_be_visible()
            expect(transferred_row).to_have_count(0)
            blocked = client.post(
                f"/api/cases/{transfer_id}/exam-status",
                headers=headers,
                json={"action": "complete", "expected_revision": transferred_revision},
            )
            assert blocked.status_code == 404
            event = db.query(AuditLogModel).filter_by(entity_id=transfer_id, action_type="CASE_REASSIGNED").one()
            assert event.actor_id == env["admin_fac_a"].id
            assert event.details["previous_assignee_id"] == env["doc_a2"].id
            assert event.details["assignee_id"] == env["doc_a1"].id
            assert not errors, failed_responses
            print(f"Worklist screenshots: {tmp_path}")
        finally:
            page.evaluate("window.cleanupWorklist?.()")
            context.close()
            browser.close()
