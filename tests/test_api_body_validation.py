from datetime import datetime
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from backend.app.main import app
from backend.app.routers.auth import create_access_token
from backend.db.database import (
    Base,
    FacilityModel,
    PatientModel,
    StudyModel,
    UserModel,
    UserRoleGrantModel,
    lay_db,
)


@pytest.fixture
def authenticated_api(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_JWT_SECRET", "test-only-api-validation-signing-secret-123456")
    monkeypatch.setenv("APP_DATA_DIR", str(tmp_path))
    from backend.app.routers import admin as admin_router

    class CandidateRegistry:
        def __init__(self):
            self.adapters = {}

        def register_adapter(self, key, adapter):
            self.adapters[key] = adapter

        def luu_danh_sach_ung_vien_da_luu_ben_vung(self):
            return None

    monkeypatch.setattr(admin_router, "model_registry", CandidateRegistry())
    engine = create_engine(
        f"sqlite:///{tmp_path / 'api-validation.db'}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add(
            FacilityModel(
                id="FAC-API-VAL",
                facility_code="FA-VAL",
                name="API Val Facility",
                is_active=True,
                config={"departments": [{"id": "dep-test", "name": "Test", "code": "TEST"}]},
            )
        )
        db.add_all(
            [
                UserModel(
                    id="api-validation-admin",
                    username="api-validation-admin",
                    full_name="Admin",
                    role="ADMIN",
                    is_global_admin=True,
                    is_active=True,
                ),
                UserModel(
                    id="api-validation-doctor",
                    username="api-validation-doctor",
                    full_name="Doctor",
                    role="DOCTOR",
                    facility_id="FAC-API-VAL",
                    password_hash=None,
                    is_active=True,
                ),
            ]
        )
        db.add_all(
            [
                UserRoleGrantModel(user_id="api-validation-admin", role="ADMIN"),
                UserRoleGrantModel(user_id="api-validation-doctor", role="DOCTOR"),
            ]
        )
        db.commit()

    def temporary_db():
        with Session(engine) as db:
            yield db

    app.dependency_overrides[lay_db] = temporary_db
    client = TestClient(app, raise_server_exceptions=False)
    quan_tri_vien = {
        "Authorization": "Bearer " + create_access_token({"sub": "api-validation-admin", "uid": "api-validation-admin"})
    }
    bac_si = {
        "Authorization": "Bearer "
        + create_access_token(
            {
                "sub": "api-validation-doctor",
                "uid": "api-validation-doctor",
                "role": "DOCTOR",
                "facility_id": "FAC-API-VAL",
            }
        )
    }
    try:
        yield client, engine, quan_tri_vien, bac_si
    finally:
        app.dependency_overrides.pop(lay_db, None)
        client.close()
        engine.dispose()


def test_case_visit_number_is_used_for_create_search_sort_and_detail(authenticated_api):
    client, _, _, doctor = authenticated_api
    visits = []
    for _ in range(2):
        response = client.post(
            "/api/cases",
            headers={**doctor, "Idempotency-Key": str(uuid4())},
            json={"study_date": "2026-11-15"},
        )
        assert response.status_code == 200, response.text
        case = response.json()
        assert "study_code" not in case
        visits.append(case["visit_no"])
        detail = client.get(f"/api/cases/{case['study_id']}", headers=doctor)
        assert detail.status_code == 200, detail.text
        assert detail.json()["visit_no"] == case["visit_no"]
        assert "study_code" not in detail.json()
        found = client.post(
            "/api/workspace/cases/search", headers=doctor, json={"search": case["visit_no"], "sort": "visit_no"}
        )
        assert found.status_code == 200, found.text
        assert [row["study_id"] for row in found.json()["items"]] == [case["study_id"]]
    ordered = client.post("/api/workspace/cases/search", headers=doctor, json={"sort": "visit_no", "direction": "desc"})
    assert ordered.status_code == 200, ordered.text
    assert [row["visit_no"] for row in ordered.json()["items"]] == sorted(visits, reverse=True)


def test_removed_password_routes_and_admin_user_endpoint_validate_requests(authenticated_api):
    client, _, quan_tri_vien, bac_si = authenticated_api

    change_password = client.post(
        "/api/auth/change-password",
        headers=bac_si,
        json={"old_password": "current-password", "new_password": 12345678},
    )
    create_user = client.post(
        "/api/admin/users",
        headers=quan_tri_vien,
        json={"username": 123, "full_name": "New user"},
    )
    reset_password = client.post(
        "/api/admin/users/api-validation-doctor/reset-password",
        headers=quan_tri_vien,
        json={"new_password": 12345678},
    )
    update_user = client.patch(
        "/api/admin/users/api-validation-doctor",
        headers=quan_tri_vien,
        json={"full_name": ["Wrong", "type"]},
    )

    assert [
        change_password.status_code,
        create_user.status_code,
        reset_password.status_code,
        update_user.status_code,
    ] == [404, 422, 404, 422]


def test_local_login_and_registration_routes_are_removed(authenticated_api):
    client, _, _, _ = authenticated_api
    assert client.post("/api/auth/login", json={"username": "a", "password": "b"}).status_code == 404
    assert client.post("/api/auth/register", json={"email": "new@example.test"}).status_code == 404


def test_department_model_and_settings_endpoints_reject_invalid_contracts(authenticated_api):
    client, _, quan_tri_vien, _ = authenticated_api

    create_department = client.post(
        "/api/admin/departments",
        headers=quan_tri_vien,
        json={"id": "dep-invalid", "name": ["Wrong", "type"]},
    )
    update_department = client.patch(
        "/api/admin/departments/dep-test",
        headers=quan_tri_vien,
        json={"id": "dep-test", "name": None},
    )
    register_model = client.post(
        "/api/admin/models/register",
        headers=quan_tri_vien,
        json={"model_id": "candidate-invalid", "name": ["Wrong", "type"], "checkpoint": "candidate.pth"},
    )
    update_settings = client.put(
        "/api/admin/settings",
        headers=quan_tri_vien,
        json={"iqa_threshold": 0.4},
    )

    assert [
        create_department.status_code,
        update_department.status_code,
        register_model.status_code,
        update_settings.status_code,
    ] == [422, 422, 422, 422]


def test_candidate_metadata_can_be_removed_but_serving_models_are_protected(authenticated_api):
    client, _, quan_tri_vien, _ = authenticated_api
    from backend.app.routers import admin as admin_router

    registered = client.post(
        "/api/admin/models/register",
        headers=quan_tri_vien,
        json={"model_id": "candidate-to-remove", "name": "Research candidate", "artifact_id": "artifact-001"},
    )
    assert registered.status_code == 200

    removed = client.delete("/api/admin/models/candidate-to-remove", headers=quan_tri_vien)
    assert removed.status_code == 200
    assert "candidate-to-remove" not in admin_router.model_registry.adapters

    admin_router.model_registry.adapters["attention_unet"] = object()
    protected = client.delete("/api/admin/models/attention_unet", headers=quan_tri_vien)
    assert protected.status_code == 409


def test_case_creation_accepts_explicit_surgically_absent_contralateral(authenticated_api):
    from fastapi.testclient import TestClient

    client, engine, _, bac_si = authenticated_api
    with TestClient(app) as strict_client:
        phan_hoi = strict_client.post(
            "/api/cases",
            headers={**bac_si, "Idempotency-Key": str(uuid4())},
            json={
                "patient_id": "900000108",
                "study_date": "2026-10-27",
                "active_ovary_side": "LEFT",
                "contralateral_status": "SURGICALLY_ABSENT",
            },
        )
    assert phan_hoi.status_code == 200, phan_hoi.text
    assert phan_hoi.json()["ovary_side"] == "LEFT"
    assert phan_hoi.json()["contralateral_status"] == "SURGICALLY_ABSENT"
    with Session(engine) as db:
        study = db.get(StudyModel, phan_hoi.json()["study_id"])
        assert study.ovary_side == "LEFT"
        assert study.contralateral_status == "SURGICALLY_ABSENT"


@pytest.mark.parametrize("unsupported_role", ["TK", "SECRETARY"])
@pytest.mark.parametrize("operation", ["create", "update"])
def test_admin_cannot_assign_roles_without_an_active_api_boundary(authenticated_api, unsupported_role, operation):
    client, _, quan_tri_vien, _ = authenticated_api

    if operation == "create":
        phan_hoi = client.post(
            "/api/admin/users",
            headers=quan_tri_vien,
            json={
                "username": f"unsupported-{unsupported_role.lower()}",
                "full_name": "Unavailable Role",
                "role": unsupported_role,
            },
        )
    else:
        phan_hoi = client.patch(
            "/api/admin/users/nonexistent-user",
            headers=quan_tri_vien,
            json={"role": unsupported_role},
        )

    assert phan_hoi.status_code == 422


@pytest.mark.parametrize(
    "path",
    ["/api/cases", "/api/workspace/cases"],
)
@pytest.mark.parametrize("query", ["limit=0", "limit=101", "offset=-1"])
def test_case_list_rejects_out_of_range_pagination(authenticated_api, path, query):
    client, _, _, bac_si = authenticated_api

    phan_hoi = client.get(f"{path}?{query}", headers=bac_si)

    assert phan_hoi.status_code == 422


def test_case_history_offset_is_not_capped_at_ten_thousand(authenticated_api):
    client, _, _, bac_si = authenticated_api

    for duong_dan in ("/api/cases", "/api/workspace/cases"):
        phan_hoi = client.get(f"{duong_dan}?limit=10&offset=10001", headers=bac_si)
        assert phan_hoi.status_code == 200, phan_hoi.text
        assert phan_hoi.json() == []


def test_workspace_search_returns_total_and_applies_stable_server_sort(authenticated_api):
    client, engine, _, bac_si = authenticated_api
    case_values = [
        ("worklist-a", "WORKLIST-A", "ANALYZED", "2026-10-20"),
        ("worklist-b", "WORKLIST-B", "PENDING", "2026-10-22"),
        ("worklist-c", "WORKLIST-C", "REVIEWED", "2026-10-21"),
        ("worklist-d", "WORKLIST-D", "PARTIALLY_REVIEWED", "2026-10-23"),
    ]
    with Session(engine) as db:
        for ma_benh_nhan, study_code, status, study_date in case_values:
            db.add(
                PatientModel(
                    id=f"patient-{ma_benh_nhan}",
                    anonymized_pid=f"PID-{ma_benh_nhan}",
                )
            )
            db.add(
                StudyModel(
                    id=ma_benh_nhan,
                    patient_id=f"patient-{ma_benh_nhan}",
                    status=status,
                    study_date=study_date,
                    facility_id="FAC-API-VAL",
                    assignee_id="api-validation-doctor",
                )
            )
        db.commit()

    phan_hoi = client.post(
        "/api/workspace/cases/search",
        headers=bac_si,
        json={
            "limit": 2,
            "offset": 1,
            "sort": "status",
            "direction": "asc",
        },
    )

    assert phan_hoi.status_code == 200, phan_hoi.text
    body = phan_hoi.json()
    assert body["total"] == 4
    assert len(body["items"]) == 2
    assert [item["status"] for item in body["items"]] == [
        "PARTIALLY_REVIEWED",
        "PENDING",
    ]

    phan_hoi_benh_nhan = client.post(
        "/api/workspace/cases/search",
        headers=bac_si,
        json={"patient_id": "PID-worklist-b", "limit": 10},
    )
    assert phan_hoi_benh_nhan.status_code == 200, phan_hoi_benh_nhan.text
    assert phan_hoi_benh_nhan.json()["total"] == 1
    assert phan_hoi_benh_nhan.json()["items"][0]["study_id"] == "worklist-b"

    summary_response = client.get(
        "/api/workspace/dashboard/summary?date=2026-10-20&queue=doctor",
        headers=bac_si,
    )
    assert summary_response.status_code == 200, summary_response.text
    summary = summary_response.json()
    assert summary["counts"]["today"] == 1
    assert summary["counts"]["pending"] == 3
    assert "rejected" not in summary["counts"]
    assert {item["study_id"] for item in summary["items"]} == {
        "worklist-a",
        "worklist-b",
        "worklist-c",
        "worklist-d",
    }


def test_case_list_defaults_to_bounded_pages_and_supports_offsets(authenticated_api):
    client, engine, _, bac_si = authenticated_api
    with Session(engine) as db:
        danh_sach_benh_nhan = [
            PatientModel(id=f"page-patient-{index}", anonymized_pid=f"PAGE-PID-{index}") for index in range(101)
        ]
        studies = [
            StudyModel(
                id=f"page-study-{index}",
                patient_id=f"page-patient-{index}",
                study_date="2026-10-21",
                created_at=datetime(2026, 10, 21, 12, 0),
                facility_id="FAC-API-VAL",
                assignee_id="api-validation-doctor",
            )
            for index in range(101)
        ]
        db.add_all(danh_sach_benh_nhan)
        db.add_all(studies)
        db.commit()

    first_page = client.get("/api/cases", headers=bac_si)
    second_page = client.get("/api/cases?limit=100&offset=100", headers=bac_si)

    assert first_page.status_code == second_page.status_code == 200
    assert len(first_page.json()) == 100
    assert len(second_page.json()) == 1
    assert [row["study_id"] for row in first_page.json() + second_page.json()] == sorted(
        (f"page-study-{index}" for index in range(101)), reverse=True
    )


def test_candidate_registration_rolls_back_when_metadata_cannot_be_saved(authenticated_api, monkeypatch):
    client, engine, quan_tri_vien, _ = authenticated_api
    from backend.app.routers import admin as admin_router
    from backend.db.database import AuditLogModel

    def fail_save():
        raise OSError("simulated candidate metadata storage failure")

    monkeypatch.setattr(admin_router.model_registry, "luu_danh_sach_ung_vien_da_luu_ben_vung", fail_save)
    phan_hoi = client.post(
        "/api/admin/models/register",
        headers=quan_tri_vien,
        json={"model_id": "candidate-unsaved", "name": "Candidate", "artifact_id": "artifact-002"},
    )

    assert phan_hoi.status_code == 500
    assert "candidate-unsaved" not in admin_router.model_registry.adapters
    with Session(engine) as db:
        assert db.query(AuditLogModel).filter_by(entity_id="candidate-unsaved").count() == 0


def test_admin_configuration_is_not_updated_when_atomic_save_fails(authenticated_api, monkeypatch):
    client, engine, quan_tri_vien, _ = authenticated_api
    from sqlalchemy.orm import Session as OrmSession

    monkeypatch.setattr(
        OrmSession, "commit", lambda _self: (_ for _ in ()).throw(OSError("simulated database failure"))
    )
    settings = client.put(
        "/api/admin/settings",
        headers=quan_tri_vien,
        json={"facility_id": "FAC-API-VAL", "report_header": "Must not be saved"},
    )
    department = client.post(
        "/api/admin/departments?facility_id=FAC-API-VAL",
        headers=quan_tri_vien,
        json={"id": "dep-unsaved", "name": "Unsaved department", "code": "UNSAVED"},
    )

    assert settings.status_code == department.status_code == 500
    with Session(engine) as db:
        co_so = db.get(FacilityModel, "FAC-API-VAL")
        assert not (co_so.config or {}).get("admin_settings")
        assert [item["id"] for item in co_so.config["departments"]] == ["dep-test"]


def test_admin_facility_defaults_use_facility_data_until_explicitly_configured(
    authenticated_api,
    monkeypatch,
    tmp_path,
):
    client, _engine, quan_tri_vien, _doctor = authenticated_api

    monkeypatch.setenv("APP_DATA_DIR", str(tmp_path))

    defaults = client.get("/api/admin/settings?facility_id=FAC-API-VAL", headers=quan_tri_vien)
    assert defaults.status_code == 200
    assert defaults.json()["facility_name"] == "API Val Facility"
    assert defaults.json()["report_header"] == "API Val Facility"

    configured = client.put(
        "/api/admin/settings",
        headers=quan_tri_vien,
        json={
            "facility_id": "FAC-API-VAL",
            "hospital_name": "Approved Demo Site",
            "report_header": "APPROVED DEMO SITE",
        },
    )
    assert configured.status_code == 200, configured.text
    assert configured.json()["settings"]["hospital_name"] == "Approved Demo Site"
    assert configured.json()["settings"]["report_header"] == "APPROVED DEMO SITE"


def test_department_codes_are_unique_within_facility(authenticated_api):
    client, engine, quan_tri_vien, _ = authenticated_api
    with Session(engine) as db:
        db.add(FacilityModel(id="FAC-OTHER", facility_code="FA-OTHER", name="Other Facility"))
        db.commit()
    first = client.post(
        "/api/admin/departments?facility_id=FAC-API-VAL",
        headers=quan_tri_vien,
        json={"id": "dep-scoped", "name": "Scoped department", "code": "SCOPED"},
    )
    assert first.status_code == 200
    duplicate = client.post(
        "/api/admin/departments?facility_id=FAC-API-VAL",
        headers=quan_tri_vien,
        json={"id": "dep-scoped", "name": "Duplicate", "code": "OTHER"},
    )
    other = client.post(
        "/api/admin/departments?facility_id=FAC-OTHER",
        headers=quan_tri_vien,
        json={"id": "dep-scoped", "name": "Other department", "code": "SCOPED"},
    )
    missing = client.delete("/api/admin/departments/no-such-department?facility_id=FAC-API-VAL", headers=quan_tri_vien)

    assert other.status_code == 200
    assert duplicate.status_code == 409
    assert missing.status_code == 404

    doctor = {
        "email": "scoped-doctor@example.com",
        "full_name": "Scoped doctor",
        "facility_id": "FAC-API-VAL",
        "department": "Other department",
    }
    rejected = client.post("/api/admin/users", headers=quan_tri_vien, json=doctor)
    assert rejected.status_code == 422
    doctor["department"] = "Scoped department"
    created = client.post("/api/admin/users", headers=quan_tri_vien, json=doctor)
    assert created.status_code == 200

    first_scope = "/api/admin/departments/dep-scoped?facility_id=FAC-API-VAL"
    assert client.delete(first_scope, headers=quan_tri_vien).status_code == 409
    renamed = client.patch(first_scope, headers=quan_tri_vien, json={"name": "Renamed department"})
    assert renamed.status_code == 200
    with Session(engine) as db:
        assert db.get(UserModel, created.json()["user_id"]).department == "Renamed department"
    second = client.get("/api/admin/departments?facility_id=FAC-OTHER", headers=quan_tri_vien)
    assert {item["name"] for item in second.json() if item["id"] == "dep-scoped"} == {"Other department"}


def test_admin_model_overview_includes_stable_model_ids_and_candidate_status(monkeypatch):
    from backend.services.model_service import BoChuyenDoiMoHinhUngVien, SoDangKyMoHinh

    class ServingAdapter:
        is_loaded = False

        def get_info(self):
            return {"name": "Serving model", "is_loaded": False}

    registry = SoDangKyMoHinh.__new__(SoDangKyMoHinh)
    registry.adapters = {
        "attention_unet": ServingAdapter(),
        "candidate-research": BoChuyenDoiMoHinhUngVien(name="Research candidate", checkpoint="artifact-003"),
    }
    registry.khoa_mo_hinh_chinh = "attention_unet"
    registry.ensemble_enabled = False
    monkeypatch.setattr(registry, "tai_danh_sach_ung_vien_da_luu_ben_vung", lambda: None)

    overview = registry.get_admin_overview()
    by_id = {model["model_id"]: model for model in overview["registered_models"]}

    assert by_id["attention_unet"]["is_candidate"] is False
    assert by_id["candidate-research"]["is_candidate"] is True


def test_workspace_dashboard_counts_timed_studies_by_calendar_date(authenticated_api):
    client, engine, _, bac_si = authenticated_api
    with Session(engine) as db:
        db.add(PatientModel(id="patient-dashboard-timed", anonymized_pid="PID-DASHBOARD-TIMED"))
        db.add(
            StudyModel(
                id="study-dashboard-timed",
                patient_id="patient-dashboard-timed",
                status="PENDING",
                study_date="2026-10-20 14:05",
                facility_id="FAC-API-VAL",
                assignee_id="api-validation-doctor",
            )
        )
        db.commit()

    phan_hoi = client.get(
        "/api/workspace/dashboard/summary?date=2026-10-20&queue=doctor",
        headers=bac_si,
    )

    assert phan_hoi.status_code == 200, phan_hoi.text
    assert phan_hoi.json()["counts"]["today"] == 1
