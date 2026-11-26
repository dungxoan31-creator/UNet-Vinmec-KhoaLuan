import os

os.environ.setdefault("APP_JWT_SECRET", "test-secret-at-least-32-chars-long-12345")

import uuid
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.security import create_access_token
from backend.db.database import (
    AuditLogModel,
    FacilityModel,
    HITLSessionModel,
    ImageModel,
    ReviewModel,
    SessionLocal,
    StudyModel,
    UserModel,
)
from backend.services.ground_truth_service import dieu_kien_ground_truth_chinh_thuc


@pytest.fixture
def tenant_hardening_env(tmp_path):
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

    doc_a = UserModel(
        id=f"doc-a-{prefix}",
        full_name="Dr. Alpha",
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
    # The single ADMIN grant is global; a facility-bound account is at most a DOCTOR.
    admin_fac_a = UserModel(
        id=f"admin-a-{prefix}",
        full_name="Admin Alpha",
        role="DOCTOR",
        facility_id=fac_a.id,
        is_active=True,
    )
    admin_global = UserModel(
        id=f"admin-global-{prefix}",
        full_name="Global Administrator",
        role="ADMIN",
        facility_id=None,
        is_global_admin=True,
        is_active=True,
    )
    test_db.add_all([doc_a, doc_b, admin_fac_a, admin_global])
    test_db.commit()

    token_doc_a = create_access_token({"sub": doc_a.id, "uid": doc_a.id, "role": "DOCTOR", "facility_id": fac_a.id})
    token_doc_b = create_access_token({"sub": doc_b.id, "uid": doc_b.id, "role": "DOCTOR", "facility_id": fac_b.id})
    token_admin_a = create_access_token({"sub": admin_fac_a.id, "uid": admin_fac_a.id, "role": "ADMIN", "facility_id": fac_a.id})
    token_admin_global = create_access_token({"sub": admin_global.id, "uid": admin_global.id, "role": "ADMIN", "facility_id": None})

    client = TestClient(app)
    try:
        yield {
            "client": client,
            "fac_a": fac_a,
            "fac_b": fac_b,
            "doc_a": doc_a,
            "doc_b": doc_b,
            "admin_fac_a": admin_fac_a,
            "admin_global": admin_global,
            "token_doc_a": token_doc_a,
            "token_doc_b": token_doc_b,
            "token_admin_a": token_admin_a,
            "token_admin_global": token_admin_global,
            "db": test_db,
            "prefix": prefix,
        }
    finally:
        test_db.close()


def test_hitl_session_detail_tenant_forbidden(tenant_hardening_env):
    """Doctor or facility admin from Facility B cannot view HITL session of Study in Facility A."""
    client = tenant_hardening_env["client"]
    db = tenant_hardening_env["db"]
    fac_a = tenant_hardening_env["fac_a"]
    doc_a = tenant_hardening_env["doc_a"]
    token_doc_b = tenant_hardening_env["token_doc_b"]

    study_a = StudyModel(
        id=f"study-a-{tenant_hardening_env['prefix']}",
        study_date="2026-11-01",
        facility_id=fac_a.id,
        status="PENDING",
    )
    session_a = HITLSessionModel(
        id=f"sess-a-{tenant_hardening_env['prefix']}",
        study_id=study_a.id,
        actor_id=doc_a.id,
        participant_role="clinician",
        data_origin="live",
        status="IN_PROGRESS",
        created_at=datetime.now(UTC),
    )
    db.add_all([study_a, session_a])
    db.commit()

    resp = client.get(
        f"/api/hitl/sessions/{session_a.id}",
        headers={"Authorization": f"Bearer {token_doc_b}"},
    )
    assert resp.status_code == 404, resp.text


def test_admin_audit_logs_facility_filtering(tenant_hardening_env):
    """A facility-bound account cannot read the audit log at all; the global admin sees all."""
    client = tenant_hardening_env["client"]
    db = tenant_hardening_env["db"]
    fac_a = tenant_hardening_env["fac_a"]
    fac_b = tenant_hardening_env["fac_b"]
    token_admin_a = tenant_hardening_env["token_admin_a"]
    token_admin_global = tenant_hardening_env["token_admin_global"]
    prefix = tenant_hardening_env["prefix"]

    study_a = StudyModel(id=f"study-log-a-{prefix}", study_date="2026-11-01", facility_id=fac_a.id, status="PENDING")
    study_b = StudyModel(id=f"study-log-b-{prefix}", study_date="2026-11-01", facility_id=fac_b.id, status="PENDING")
    db.add_all([study_a, study_b])
    db.commit()

    log_a = AuditLogModel(
        entity_name="study",
        entity_id=study_a.id,
        action_type="REVIEW_CONFIRMED",
        actor_id="doctor_a",
        timestamp=datetime.now(UTC),
    )
    log_b = AuditLogModel(
        entity_name="study",
        entity_id=study_b.id,
        action_type="REVIEW_CONFIRMED",
        actor_id="doctor_b",
        timestamp=datetime.now(UTC),
    )
    log_system = AuditLogModel(
        entity_name="system",
        entity_id=str(uuid.uuid4()),
        action_type="CONFIG_CHANGED",
        actor_id="system_admin",
        timestamp=datetime.now(UTC),
    )
    db.add_all([log_a, log_b, log_system])
    db.commit()

    for duong_dan in ("/api/admin/audit-events", "/api/admin/audit-events/export"):
        phan_hoi_co_so = client.get(
            duong_dan,
            headers={"Authorization": f"Bearer {token_admin_a}"},
        )
        assert phan_hoi_co_so.status_code == 403, phan_hoi_co_so.text

        global_response = client.get(
            duong_dan,
            headers={"Authorization": f"Bearer {token_admin_global}"},
        )
        assert global_response.status_code == 200, global_response.text
        global_ids = [item["id"] for item in global_response.json()["items"]]
        assert {log_a.id, log_b.id, log_system.id}.issubset(global_ids)


def test_admin_cases_offset_limit_consistency(tenant_hardening_env):
    """GET /api/admin/cases handles limit & offset consistently."""
    client = tenant_hardening_env["client"]
    db = tenant_hardening_env["db"]
    token_admin_global = tenant_hardening_env["token_admin_global"]
    prefix = tenant_hardening_env["prefix"]

    created_cases = []
    for i in range(15):
        st = StudyModel(
            id=f"study-pg-{prefix}-{i:02d}",
            study_date="2026-12-31",
            facility_id=tenant_hardening_env["fac_a"].id,
            status="PENDING",
            created_at=datetime.now(UTC),
        )
        created_cases.append(st)
    db.add_all(created_cases)
    db.commit()

    # 1. offset=5 & limit=5
    resp = client.get(
        "/api/admin/cases?date=2026-12-31&offset=5&limit=5",
        headers={"Authorization": f"Bearer {token_admin_global}"},
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["total"] == 15
    assert len(data["items"]) == 5

    # 2. offset=10 without limit should use default limit/page_size and skip 10
    resp_offset_only = client.get(
        "/api/admin/cases?date=2026-12-31&offset=10",
        headers={"Authorization": f"Bearer {token_admin_global}"},
    )
    assert resp_offset_only.status_code == 200, resp_offset_only.text
    data_offset = resp_offset_only.json()
    assert data_offset["total"] == 15
    assert len(data_offset["items"]) == 5

    # 3. page=2, page_size=6 without offset/limit
    resp_page = client.get(
        "/api/admin/cases?date=2026-12-31&page=2&page_size=6",
        headers={"Authorization": f"Bearer {token_admin_global}"},
    )
    assert resp_page.status_code == 200, resp_page.text
    data_page = resp_page.json()
    assert data_page["total"] == 15
    assert len(data_page["items"]) == 6


def test_unassigned_non_global_admin_cannot_access_admin_data(tenant_hardening_env):
    env = tenant_hardening_env
    # No ADMIN grant (the only source of administrative authority) and no facility.
    nguoi_dung = UserModel(
        id=f"admin-unassigned-{env['prefix']}",
        full_name="Unassigned Administrator",
        facility_id=None,
        is_active=True,
    )
    env["db"].add(nguoi_dung)
    env["db"].commit()
    token = create_access_token({"sub": nguoi_dung.id, "uid": nguoi_dung.id, "role": "ADMIN", "facility_id": None})
    headers = {"Authorization": f"Bearer {token}"}

    for duong_dan in (
        "/api/admin/cases",
        "/api/admin/analytics/summary",
        "/api/admin/audit-events",
        "/api/admin/doctor-stats",
        "/api/admin/export-dataset",
    ):
        phan_hoi = env["client"].get(duong_dan, headers=headers)
        assert phan_hoi.status_code == 403, f"{duong_dan}: {phan_hoi.status_code} {phan_hoi.text}"


def test_global_admin_cannot_create_an_unscoped_admin_account(tenant_hardening_env):
    env = tenant_hardening_env
    phan_hoi = env["client"].post(
        "/api/admin/users",
        headers={"Authorization": f"Bearer {env['token_admin_global']}"},
        json={
            "username": f"unscoped_created_admin_{env['prefix']}",
            "full_name": "Unscoped Administrator",
            "role": "ADMIN",
            "password": "SecurePass12345!",
        },
    )

    assert phan_hoi.status_code == 422, phan_hoi.text


def test_facility_admin_productivity_excludes_other_facilities(tenant_hardening_env):
    env = tenant_hardening_env
    prefix = env["prefix"]
    unassigned_doctor = UserModel(
        id=f"doctor-unassigned-{prefix}",
        full_name="Unassigned Doctor",
        role="DOCTOR",
        facility_id=None,
        is_active=True,
    )
    env["db"].add(unassigned_doctor)
    study = StudyModel(
        id=f"study-review-b-{prefix}",
        study_date="2026-11-01",
        facility_id=env["fac_b"].id,
        status="REVIEWED",
    )
    env["db"].add(study)
    env["db"].flush()
    anh = ImageModel(
        id=f"image-review-b-{prefix}",
        study_id=study.id,
        filename="synthetic.png",
        raw_path="synthetic.png",
    )
    env["db"].add(anh)
    env["db"].flush()
    env["db"].add(
        ReviewModel(
            id=f"review-b-{prefix}",
            image_id=anh.id,
            doctor_id=env["doc_b"].username,
            doctor_action="ACCEPTED_RAW",
            verified_mask_rle={"shape": [1, 1], "first_val": 0, "counts": [1]},
            time_spent_seconds=90,
        )
    )
    env["db"].commit()

    phan_hoi = env["client"].get(
        "/api/admin/doctor-stats",
        headers={"Authorization": f"Bearer {env['token_admin_a']}"},
    )
    assert phan_hoi.status_code == 403, phan_hoi.text

    global_response = env["client"].get(
        "/api/admin/doctor-stats",
        headers={"Authorization": f"Bearer {env['token_admin_global']}"},
    )
    assert global_response.status_code == 200, global_response.text
    assert any(item["doctor_id"] in {env["doc_b"].id, env["doc_b"].username} for item in global_response.json())


def test_admin_dataset_export_scopes_aggregate_counts_by_facility(tenant_hardening_env):
    env = tenant_hardening_env
    prefix = env["prefix"]
    db = env["db"]
    study_a = StudyModel(
        id=f"dataset-study-a-{prefix}",
        study_date="2026-11-10",
        status="REVIEWED",
        facility_id=env["fac_a"].id,
        assignee_id=env["doc_a"].id,
    )
    study_b = StudyModel(
        id=f"dataset-study-b-{prefix}",
        study_date="2026-11-10",
        status="REVIEWED",
        facility_id=env["fac_b"].id,
        assignee_id=env["doc_b"].id,
    )
    db.add_all([study_a, study_b])
    db.flush()

    image_a = ImageModel(
        id=f"dataset-image-a-{prefix}",
        study_id=study_a.id,
        filename="synthetic-a.png",
        raw_path="synthetic-a.png",
    )
    image_b = ImageModel(
        id=f"dataset-image-b-{prefix}",
        study_id=study_b.id,
        filename="synthetic-b.png",
        raw_path="synthetic-b.png",
    )
    db.add_all([image_a, image_b])
    db.flush()
    rev_a = ReviewModel(
        id=f"dataset-review-a-{prefix}",
        image_id=image_a.id,
        doctor_id=env["doc_a"].id,
        doctor_action="ACCEPTED_RAW",
        verified_mask_rle={"counts": [1, 1]},
    )
    rev_b = ReviewModel(
        id=f"dataset-review-b-{prefix}",
        image_id=image_b.id,
        doctor_id=env["doc_b"].id,
        doctor_action="ACCEPTED_RAW",
        verified_mask_rle={"counts": [1, 1]},
    )
    db.add_all([rev_a, rev_b])
    db.flush()
    rev_a.ground_truth_confirmed_by = env["doc_a"].id
    rev_a.ground_truth_confirmed_at = datetime.now(UTC)
    rev_a.ground_truth_mask_sha256 = "0" * 64
    rev_b.ground_truth_confirmed_by = env["doc_b"].id
    rev_b.ground_truth_confirmed_at = datetime.now(UTC)
    rev_b.ground_truth_mask_sha256 = "0" * 64
    db.commit()

    facility_a_studies = db.query(StudyModel).filter_by(facility_id=env["fac_a"].id).count()
    facility_a_official_reviews = (
        db.query(ReviewModel)
        .join(ImageModel, ReviewModel.image_id == ImageModel.id)
        .join(StudyModel, ImageModel.study_id == StudyModel.id)
        .filter(
            StudyModel.facility_id == env["fac_a"].id,
            dieu_kien_ground_truth_chinh_thuc(),
        )
        .count()
    )
    all_studies = db.query(StudyModel).count()
    all_official_reviews = db.query(ReviewModel).filter(dieu_kien_ground_truth_chinh_thuc()).count()
    aggregate_keys = {
        "dataset_name",
        "export_date",
        "historical_m1_claims_status",
        "total_cases_cataloged",
        "total_verified_ground_truth",
    }

    phan_hoi_co_so = env["client"].get(
        "/api/admin/export-dataset",
        headers={"Authorization": f"Bearer {env['token_admin_a']}"},
    )
    assert phan_hoi_co_so.status_code == 403, phan_hoi_co_so.text
    assert facility_a_studies <= all_studies and facility_a_official_reviews <= all_official_reviews

    global_response = env["client"].get(
        "/api/admin/export-dataset",
        headers={"Authorization": f"Bearer {env['token_admin_global']}"},
    )
    assert global_response.status_code == 200, global_response.text
    global_body = global_response.json()
    assert set(global_body) == aggregate_keys
    assert global_body["total_cases_cataloged"] == all_studies
    assert global_body["total_verified_ground_truth"] == all_official_reviews


def test_delete_referenced_doctor_returns_conflict_and_preserves_assignment(tenant_hardening_env):
    env = tenant_hardening_env
    doctor_id = env["doc_a"].id
    study_id = f'delete-conflict-{env["prefix"]}'
    with SessionLocal.begin() as db:
        db.add(StudyModel(
            id=study_id, facility_id=env["fac_a"].id, study_date="2026-11-23", assignee_id=doctor_id,
        ))
    result = env["client"].delete(
        f"/api/admin/users/{doctor_id}",
        headers={"Authorization": f'Bearer {env["token_admin_global"]}'},
    )
    assert result.status_code == 409, result.text
    with SessionLocal() as db:
        assert db.get(UserModel, doctor_id) is not None
        assert db.get(StudyModel, study_id).assignee_id == doctor_id
