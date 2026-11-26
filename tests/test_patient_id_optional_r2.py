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
    UserRoleGrantModel,
)


@pytest.fixture
def r2_client_env():
    test_db = SessionLocal()
    prefix = uuid.uuid4().hex[:6]

    fac = FacilityModel(
        id=f"fac-{prefix}",
        facility_code=f"F-{prefix}".upper(),
        name=f"Hospital {prefix}",
        is_active=True,
    )
    test_db.add(fac)

    doc = UserModel(
        id=str(uuid.uuid4()),
        full_name="Dr. Tester",
        role="DOCTOR",
        role_grants=[UserRoleGrantModel(role="DOCTOR")],
        facility_id=fac.id,
        is_active=True,
    )
    test_db.add(doc)
    test_db.commit()

    token = create_access_token({"sub": doc.id, "uid": doc.id})
    client = TestClient(app)

    try:
        yield {
            "client": client,
            "fac": fac,
            "doc": doc,
            "token": token,
            "headers": {
                "Authorization": f"Bearer {token}",
            },
            "db": test_db,
            "prefix": prefix,
        }
    finally:
        test_db.close()


def test_create_case_without_patient_id(r2_client_env):
    """POST /api/cases without patient_id succeeds with patient_id=None (R2 P1)."""
    client = r2_client_env["client"]
    headers = {**r2_client_env["headers"], "Idempotency-Key": str(uuid.uuid4())}
    db = r2_client_env["db"]
    danh_sach_benh_nhan_truoc = db.query(PatientModel).count()

    payload = {
        "study_date": "2026-10-31",
        "active_ovary_side": "RIGHT",
    }

    resp = client.post("/api/cases", headers=headers, json=payload)
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["patient_id"] is None
    study_id = data["study_id"]

    # Verify database model
    study = db.get(StudyModel, study_id)
    assert study is not None
    assert study.patient_id is None
    assert study.patient is None
    assert db.query(PatientModel).count() == danh_sach_benh_nhan_truoc

    # Verify GET /api/cases/{study_id}
    detail_resp = client.get(f"/api/cases/{study_id}", headers=r2_client_env["headers"])
    assert detail_resp.status_code == 200, detail_resp.text
    detail = detail_resp.json()
    assert detail["patient_id"] is None
    assert detail["patient_age"] is None
    assert detail["visit_no"] == data["visit_no"]
    assert "study_code" not in detail


def test_create_case_with_null_patient_id(r2_client_env):
    """POST /api/cases with patient_id=None succeeds with patient_id=None."""
    client = r2_client_env["client"]
    headers = {**r2_client_env["headers"], "Idempotency-Key": str(uuid.uuid4())}
    db = r2_client_env["db"]

    payload = {
        "patient_id": None,
        "study_date": "2026-10-31",
        "active_ovary_side": "LEFT",
        "contralateral_status": "NORMAL",
    }

    resp = client.post("/api/cases", headers=headers, json=payload)
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["patient_id"] is None
    study_id = data["study_id"]

    study = db.get(StudyModel, study_id)
    assert study is not None
    assert study.patient_id is None


def test_create_case_legacy_with_valid_patient_id(r2_client_env):
    """POST /api/cases with valid patient_id persists and resolves patient pseudonym (Backward Compatibility)."""
    client = r2_client_env["client"]
    headers = {**r2_client_env["headers"], "Idempotency-Key": str(uuid.uuid4())}
    db = r2_client_env["db"]

    source_pid = f"{int(r2_client_env['prefix'], 16):09d}"
    db.add(
        PatientModel(
            id=str(uuid.uuid4()),
            display_name="Registered Patient",
            patient_code=source_pid,
            facility_id=r2_client_env["fac"].id,
        )
    )
    db.commit()
    payload = {
        "patient_id": source_pid,
        "study_date": "2026-10-31",
        "patient_age": "32",
        "active_ovary_side": "BOTH",
    }

    resp = client.post("/api/cases", headers=headers, json=payload)
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["patient_id"] == source_pid
    study_id = data["study_id"]

    study = db.get(StudyModel, study_id)
    assert study is not None
    assert study.patient_id is not None
    assert study.patient is not None
    assert study.patient_age == "32"  # age is a fact of the visit, not of the patient

    detail_resp = client.get(f"/api/cases/{study_id}", headers=r2_client_env["headers"])
    assert detail_resp.status_code == 200
    assert detail_resp.json()["patient_id"] == study.patient.patient_code
    assert detail_resp.json()["patient_age"] == "32"


def test_case_and_visit_responses_hide_unverified_legacy_patient_ids(r2_client_env):
    client = r2_client_env["client"]
    db = r2_client_env["db"]
    headers = r2_client_env["headers"]
    create_headers = {**headers, "Idempotency-Key": str(uuid.uuid4())}
    source_sentinel = f"RAW-LEGACY-PID-{uuid.uuid4().hex}"

    phan_hoi_ca_benh = client.post(
        "/api/cases",
        headers=create_headers,
        json={"study_date": "2026-11-07", "active_ovary_side": "LEFT"},
    )
    assert phan_hoi_ca_benh.status_code == 200, phan_hoi_ca_benh.text
    assert phan_hoi_ca_benh.json()["patient_linked"] is False
    study = db.get(StudyModel, phan_hoi_ca_benh.json()["study_id"])
    assert study is not None

    legacy_patient = PatientModel(
        id=str(uuid.uuid4()),
        display_name="",
        facility_id=r2_client_env["fac"].id,
    )
    db.add(legacy_patient)
    db.flush()
    study.patient_id = legacy_patient.id
    db.commit()
    db.expire_all()

    phan_hoi_luot_kham = client.post(
        "/api/v1/visits",
        headers=headers,
        json={"study_id": study.id},
    )
    assert phan_hoi_luot_kham.status_code == 201, phan_hoi_luot_kham.text
    visit_code = phan_hoi_luot_kham.json()["visit_code"]

    case_detail = client.get(f"/api/cases/{study.id}", headers=headers)
    case_list = client.get("/api/cases", headers=headers)
    visit_list = client.get("/api/v1/visits", headers=headers)
    visit_detail = client.get(f"/api/v1/visits/{visit_code}", headers=headers)

    assert case_detail.status_code == case_list.status_code == 200
    assert visit_list.status_code == visit_detail.status_code == 200
    case_items = case_list.json()
    if isinstance(case_items, dict):
        case_items = case_items.get("items", [])
    listed_case = next(item for item in case_items if item["study_id"] == study.id)

    payloads = [
        phan_hoi_luot_kham.json(),
        case_detail.json(),
        listed_case,
        next(item for item in visit_list.json()["items"] if item["visit_code"] == visit_code),
        visit_detail.json(),
    ]
    for payload in payloads:
        assert payload["patient_id"] is None
        assert payload["patient_linked"] is True
        assert source_sentinel not in str(payload)
        assert legacy_patient.id not in str(payload)


def test_legacy_patient_search_uses_post_body_not_get_query(r2_client_env):
    from backend.services.patient_identity import ma_bam_cccd

    client = r2_client_env["client"]
    db = r2_client_env["db"]
    headers = r2_client_env["headers"]
    source_sentinel = "090000123456"
    idempotency_key = str(uuid.uuid4())
    create_payload = {"study_date": "2026-11-07"}

    phan_hoi_ca_benh = client.post(
        "/api/cases",
        headers={**headers, "Idempotency-Key": idempotency_key},
        json=create_payload,
    )
    assert phan_hoi_ca_benh.status_code == 200, phan_hoi_ca_benh.text
    study = db.get(StudyModel, phan_hoi_ca_benh.json()["study_id"])
    assert study is not None

    legacy_patient = PatientModel(
        id=str(uuid.uuid4()),
        display_name="",
        national_id_hmac=ma_bam_cccd(source_sentinel, r2_client_env["fac"].id),
        facility_id=r2_client_env["fac"].id,
    )
    db.add(legacy_patient)
    db.flush()
    study.patient_id = legacy_patient.id
    db.commit()
    db.expire_all()

    get_response = client.get("/api/cases", headers=headers, params={"search": source_sentinel})
    post_response = client.post("/api/cases/search", headers=headers, json={"search": source_sentinel})
    metadata_search = client.get("/api/cases", headers=headers, params={"search": study.visit_no})
    replay_response = client.post(
        "/api/cases",
        headers={**headers, "Idempotency-Key": idempotency_key},
        json=create_payload,
    )

    assert get_response.status_code == post_response.status_code == metadata_search.status_code == 200
    assert replay_response.status_code == 200
    assert all(item["study_id"] != study.id for item in get_response.json())
    assert any(item["study_id"] == study.id for item in post_response.json())
    assert any(item["study_id"] == study.id for item in metadata_search.json())
    assert source_sentinel not in post_response.text
    assert source_sentinel not in str(post_response.request.url)
    assert replay_response.json()["patient_id"] is None
    assert source_sentinel not in replay_response.text


def test_list_and_search_cases_with_anonymous_study(r2_client_env):
    """GET /api/cases and POST /api/cases/search return anonymous studies without error."""
    client = r2_client_env["client"]
    headers = {**r2_client_env["headers"], "Idempotency-Key": str(uuid.uuid4())}

    payload = {
        "study_date": "2026-10-31",
        "active_ovary_side": "RIGHT",
    }
    create_resp = client.post("/api/cases", headers=headers, json=payload)
    assert create_resp.status_code == 200
    study_id = create_resp.json()["study_id"]

    # List cases
    list_resp = client.get("/api/cases", headers=r2_client_env["headers"])
    assert list_resp.status_code == 200
    items = list_resp.json()
    if isinstance(items, dict):
        items = items.get("items", [])
    found = next((item for item in items if item["study_id"] == study_id), None)
    assert found is not None
    assert found["patient_id"] is None
    assert found["patient_age"] is None

    # Search cases
    search_resp = client.post(
        "/api/cases/search",
        headers=r2_client_env["headers"],
        json={"search": create_resp.json()["visit_no"]},
    )
    assert search_resp.status_code == 200
    search_items = search_resp.json()
    assert any(item["study_id"] == study_id for item in search_items)


def test_idempotent_replay_without_patient_id(r2_client_env):
    """Replaying intake without patient_id returns same study with patient_id=None."""
    client = r2_client_env["client"]
    idempotency_key = str(uuid.uuid4())
    headers = {**r2_client_env["headers"], "Idempotency-Key": idempotency_key}

    payload = {
        "study_date": "2026-10-31",
        "active_ovary_side": "LEFT",
    }
    resp1 = client.post("/api/cases", headers=headers, json=payload)
    assert resp1.status_code == 200
    data1 = resp1.json()
    assert data1["patient_id"] is None

    # Replay
    resp2 = client.post("/api/cases", headers=headers, json=payload)
    assert resp2.status_code == 200
    data2 = resp2.json()
    assert data2["study_id"] == data1["study_id"]
    assert data2["patient_id"] is None
    assert "tiếp tục dùng ca này" in data2["message"]
