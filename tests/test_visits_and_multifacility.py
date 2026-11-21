"""Test suite for Visit Management (Block 7) & Multi-Facility Isolation (Block 9)."""

import os

os.environ.setdefault("APP_JWT_SECRET", "test-secret-at-least-32-chars-long-12345")

import uuid

import pytest
from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.security import create_access_token
from backend.db.database import (
    FacilityModel,
    PatientModel,
    SessionLocal,
    StudyModel,
    UserModel,
)
from backend.services.patient_identity import get_or_create_patient


@pytest.fixture
def auth_client():
    test_db = SessionLocal()
    prefix = uuid.uuid4().hex[:6]
    fac_a_code = f"FA-{prefix}".upper()
    fac_b_code = f"FB-{prefix}".upper()
    doc_a_user = f"doc_a_{prefix}"
    doc_b_user = f"doc_b_{prefix}"
    admin_user_name = f"admin_{prefix}"

    fac1 = FacilityModel(
        id=str(uuid.uuid4()),
        facility_code=fac_a_code,
        name=f"Facility Alpha {prefix}",
        is_active=True,
    )
    fac2 = FacilityModel(
        id=str(uuid.uuid4()),
        facility_code=fac_b_code,
        name=f"Facility Beta {prefix}",
        is_active=True,
    )
    test_db.add_all([fac1, fac2])

    # Setup doctor in Facility A
    doc_a = UserModel(
        id=str(uuid.uuid4()),
        username=doc_a_user,
        full_name="Doctor Alpha",
        role="DOCTOR",
        facility_id=fac1.id,
        password_hash=None,
        is_active=True,
    )
    # Setup doctor in Facility B
    doc_b = UserModel(
        id=str(uuid.uuid4()),
        username=doc_b_user,
        full_name="Doctor Beta",
        role="DOCTOR",
        facility_id=fac2.id,
        password_hash=None,
        is_active=True,
    )
    # Setup global admin (facility_id = None)
    nguoi_dung_quan_tri = UserModel(
        id=str(uuid.uuid4()),
        username=admin_user_name,
        full_name="System Admin",
        role="ADMIN",
        facility_id=None,
        is_global_admin=True,
        password_hash=None,
        is_active=True,
    )
    test_db.add_all([doc_a, doc_b, nguoi_dung_quan_tri])
    test_db.commit()

    token_a = create_access_token({"sub": doc_a_user, "uid": doc_a.id})
    token_b = create_access_token({"sub": doc_b_user, "uid": doc_b.id})
    token_admin = create_access_token({"sub": admin_user_name, "uid": nguoi_dung_quan_tri.id})

    client = TestClient(app)
    try:
        yield {
            "client": client,
            "token_a": token_a,
            "token_b": token_b,
            "token_admin": token_admin,
            "fac_a": fac1,
            "fac_b": fac2,
            "doc_a": doc_a,
            "doc_b": doc_b,
            "db": test_db,
            "prefix": prefix,
        }
    finally:
        test_db.close()


def test_create_and_get_visit(auth_client):
    client = auth_client["client"]
    token = auth_client["token_a"]
    headers = {"Authorization": f"Bearer {token}", "Idempotency-Key": str(uuid.uuid4())}

    # 1. Create visit
    resp = client.post(
        "/api/v1/visits",
        json={"status": "ACTIVE"},
        headers=headers,
    )
    assert resp.status_code == 201
    data = resp.json()
    assert len(data["visit_code"]) == 6 and data["visit_code"].isdigit()
    assert len(data["studies"]) == 1
    assert data["studies"][0]["id"] == data["id"]
    assert data["studies"][0]["status"] == "PENDING"
    visit_code = data["visit_code"]
    assert data["status"] == "ACTIVE"
    assert data["is_locked"] is False
    assert data["facility_id"] == auth_client["fac_a"].id
    retried = client.post("/api/v1/visits", json={"status": "ACTIVE"}, headers=headers)
    assert retried.status_code == 201
    assert retried.json()["id"] == data["id"]

    # 2. Retrieve visit
    resp_get = client.get(
        f"/api/v1/visits/{visit_code}",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp_get.status_code == 200
    assert resp_get.json()["visit_code"] == visit_code

    # 3. Lock visit
    resp_lock = client.post(
        f"/api/v1/visits/{visit_code}/lock",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp_lock.status_code == 422


def test_tenant_isolation_between_facilities(auth_client):
    client = auth_client["client"]
    token_a = auth_client["token_a"]
    token_b = auth_client["token_b"]

    # Doctor A creates visit in Facility A
    resp_create = client.post(
        "/api/v1/visits",
        json={"status": "ACTIVE"},
        headers={"Authorization": f"Bearer {token_a}"},
    )
    assert resp_create.status_code == 201
    visit_code = resp_create.json()["visit_code"]

    # Doctor B (Facility B) attempts to read Facility A visit -> Must be blocked (404 per Rule 4)
    resp_cross = client.get(
        f"/api/v1/visits/{visit_code}",
        headers={"Authorization": f"Bearer {token_b}"},
    )
    assert resp_cross.status_code == 404

    # Doctor B attempts to lock Facility A visit -> Must be blocked (403)
    resp_lock_cross = client.post(
        f"/api/v1/visits/{visit_code}/lock",
        headers={"Authorization": f"Bearer {token_b}"},
    )
    assert resp_lock_cross.status_code == 403


def test_global_admin_can_read_clinical_visit_data(auth_client):
    client = auth_client["client"]
    token_a = auth_client["token_a"]
    token_admin = auth_client["token_admin"]

    # Doctor A creates visit in Facility A
    resp_create = client.post(
        "/api/v1/visits",
        json={"status": "ACTIVE"},
        headers={"Authorization": f"Bearer {token_a}"},
    )
    assert resp_create.status_code == 201
    visit_code = resp_create.json()["visit_code"]

    # Global administration does not grant access to patient-facing clinical records.
    resp_admin = client.get(
        f"/api/v1/visits/{visit_code}",
        headers={"Authorization": f"Bearer {token_admin}"},
    )
    assert resp_admin.status_code == 403


def test_visit_serializers_only_expose_verified_facility_patient_ids(auth_client):
    client = auth_client["client"]
    db = auth_client["db"]
    facility_a = auth_client["fac_a"]
    facility_b = auth_client["fac_b"]
    headers = {"Authorization": f"Bearer {auth_client['token_a']}"}
    suffix = auth_client["prefix"]
    ma_nguon_tho = f"RAW-LEGACY-PID-{suffix}"

    legacy_patient = PatientModel(
        id=str(uuid.uuid4()),
        anonymized_pid=ma_nguon_tho,
        facility_id=facility_a.id,
    )
    db.add(legacy_patient)
    db.commit()
    verified_patient = get_or_create_patient(
        db,
        f"VALID-SOURCE-PID-{suffix}",
        ma_co_so=facility_a.id,
    )
    foreign_patient = get_or_create_patient(
        db,
        f"FOREIGN-SOURCE-PID-{suffix}",
        ma_co_so=facility_b.id,
    )
    danh_sach_benh_nhan = {
        "legacy": legacy_patient,
        "verified": verified_patient,
        "foreign": foreign_patient,
    }
    danh_sach_luot_kham = {
        label: StudyModel(
            id=str(uuid.uuid4()),
            legacy_visit_code=f"VIS-{label}-{suffix}",
            study_date="2026-11-18",
            facility_id=facility_a.id,
            assignee_id=auth_client["doc_a"].id,
            patient_id=patient.id,
            patient=patient,
            status="PENDING",
        )
        for label, patient in danh_sach_benh_nhan.items()
    }
    db.add_all(danh_sach_luot_kham.values())
    db.commit()

    listed = client.get("/api/v1/visits", headers=headers)
    assert listed.status_code == 200, listed.text
    listed_by_code = {item["visit_code"]: item for item in listed.json()["items"]}
    details = {}
    for label, luot_kham in danh_sach_luot_kham.items():
        detail = client.get(f"/api/v1/visits/{luot_kham.legacy_visit_code}", headers=headers)
        details[label] = detail
        assert detail.status_code == 200, detail.text
        expected_id = verified_patient.anonymized_pid if label == "verified" else None
        assert detail.json()["patient_id"] == expected_id
        assert listed_by_code[luot_kham.legacy_visit_code]["patient_id"] == expected_id
        by_number = client.get(f"/api/v1/visits/{luot_kham.visit_no}", headers=headers)
        assert by_number.status_code == 200
        assert by_number.json()["id"] == detail.json()["id"]

    assert ma_nguon_tho not in listed.text
    assert all(ma_nguon_tho not in response.text for response in details.values())


def test_facility_creation_and_listing(auth_client):
    client = auth_client["client"]
    token_admin = auth_client["token_admin"]
    token_doctor = auth_client["token_a"]

    # Doctor cannot create facility (403)
    resp_forbidden = client.post(
        "/api/v1/facilities",
        json={"facility_code": "FAC-TEST", "name": "Test Facility"},
        headers={"Authorization": f"Bearer {token_doctor}"},
    )
    assert resp_forbidden.status_code == 403

    facility_admin = UserModel(
        id=str(uuid.uuid4()),
        username=f"facility_admin_{auth_client['prefix']}",
        full_name="Facility Admin",
        role="ADMIN",
        facility_id=auth_client["fac_a"].id,
        is_global_admin=False,
        is_active=True,
    )
    db = auth_client["db"]
    db.add(facility_admin)
    db.commit()
    facility_admin_token = create_access_token({"sub": facility_admin.username, "uid": facility_admin.id})
    assert client.post(
        "/api/v1/facilities",
        json={"facility_code": "FAC-TEST", "name": "Test Facility"},
        headers={"Authorization": f"Bearer {facility_admin_token}"},
    ).status_code == 403

    # Admin creates new facility
    admin_headers = {"Authorization": f"Bearer {token_admin}"}
    resp_ok = client.post(
        "/api/v1/facilities",
        json={
            "facility_code": " fac-c ",
            "name": " Facility Gamma ",
            "config": {"directory": {"facility_type": "CLINIC", "address": "123 Main Street"}},
        },
        headers=admin_headers,
    )
    assert resp_ok.status_code == 201, resp_ok.text
    assert resp_ok.json()["facility_code"] == "FAC-C"
    assert resp_ok.json()["name"] == "Facility Gamma"
    assert resp_ok.json()["facility_type"] == "CLINIC"
    assert resp_ok.json()["address"] == "123 Main Street"
    assert client.post(
        "/api/v1/facilities",
        json={"facility_code": " fac-C ", "name": "Duplicate"},
        headers=admin_headers,
    ).status_code == 409
    assert client.post(
        "/api/v1/facilities",
        json={"facility_code": "FAC-EMPTY", "name": "   "},
        headers=admin_headers,
    ).status_code == 422

    # List facilities
    resp_list = client.get(
        "/api/v1/facilities",
        headers={"Authorization": f"Bearer {token_doctor}"},
    )
    assert resp_list.status_code == 200
    facilities = {f["facility_code"]: f for f in resp_list.json()}
    assert auth_client["fac_a"].facility_code in facilities
    assert facilities["FAC-C"] == resp_ok.json()


def test_visit_access_is_readonly_for_another_physicians_studies(auth_client):
    client = auth_client["client"]
    db = auth_client["db"]
    headers = {"Authorization": f"Bearer {auth_client['token_a']}"}
    created = client.post("/api/v1/visits", json={"status": "ACTIVE"}, headers=headers)
    assert created.status_code == 201, created.text
    luot_kham = created.json()

    other_doctor = UserModel(
        id=str(uuid.uuid4()),
        username=f"other_doctor_{auth_client['prefix']}",
        full_name="Other Doctor",
        role="DOCTOR",
        facility_id=auth_client["fac_a"].id,
        is_active=True,
    )
    db.add(other_doctor)
    db.flush()
    study = db.get(StudyModel, luot_kham["id"])
    study.assignee_id = other_doctor.id
    db.commit()

    listed = client.get("/api/v1/visits", headers=headers)
    assert listed.status_code == 200, listed.text
    assert luot_kham["visit_code"] not in {item["visit_code"] for item in listed.json()["items"]}

    detail = client.get(f"/api/v1/visits/{luot_kham['visit_code']}", headers=headers)
    assert detail.status_code == 404

    locked = client.post(f"/api/v1/visits/{luot_kham['visit_code']}/lock", headers=headers)
    assert locked.status_code == 404
