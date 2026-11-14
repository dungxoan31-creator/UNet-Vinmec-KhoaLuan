from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import Session

from backend.app.main import app
from backend.app.security import create_access_token
from backend.db.database import Base, FacilityModel, PatientDirectoryModel, StudyModel, UserModel, lay_db


def test_intake_can_select_an_active_facility_doctor(patient_directory_env):
    env = patient_directory_env
    headers = {"Authorization": "Bearer " + env["token_a"]}
    with Session(env["engine"]) as db:
        db.add_all(
            [
                UserModel(
                    id="dir-colleague",
                    username="colleague",
                    full_name="Colleague",
                    role="DOCTOR",
                    facility_id="DIR-FAC-A",
                    is_active=True,
                ),
                UserModel(
                    id="dir-inactive",
                    username="inactive",
                    full_name="Inactive",
                    role="DOCTOR",
                    facility_id="DIR-FAC-A",
                    is_active=False,
                ),
            ]
        )
        db.commit()
    response = env["client"].get("/api/patient-directory/doctors", headers=headers)
    assert response.status_code == 200, response.text
    assert {row["id"] for row in response.json()} == {"dir-doctor-a", "dir-colleague"}
    created = env["client"].post(
        "/api/patient-directory",
        headers=headers,
        json={"display_name": "Synthetic selection", "responsible_doctor_id": "dir-colleague"},
    )
    assert created.status_code == 201, created.text
    assert created.json()["received_by"] == "Colleague"
    with Session(env["engine"]) as db:
        db.add(
            StudyModel(
                id="selected-doctor-visit",
                patient_directory_id=created.json()["id"],
                facility_id="DIR-FAC-A",
                study_date="2026-11-14",
                assignee_id="dir-doctor-a",
            )
        )
        db.commit()
    listed = env["client"].get("/api/patient-directory", headers=headers).json()
    assert listed["items"][0]["received_by"] == "Colleague"
    for doctor_id in ("dir-doctor-b", "dir-inactive", "missing"):
        rejected = env["client"].post(
            "/api/patient-directory",
            headers=headers,
            json={"display_name": "Synthetic invalid", "responsible_doctor_id": doctor_id},
        )
        assert rejected.status_code == 422, rejected.text


@pytest.fixture
def patient_directory_env(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_JWT_SECRET", "isolated-patient-directory-test-secret-123456")
    engine = create_engine(
        f"sqlite:///{tmp_path / 'patient-directory.sqlite3'}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        facility_a = FacilityModel(id="DIR-FAC-A", facility_code="DIR-A", name="Directory A", is_active=True)
        facility_b = FacilityModel(id="DIR-FAC-B", facility_code="DIR-B", name="Directory B", is_active=True)
        doctor_a = UserModel(
            id="dir-doctor-a",
            username="dir-doctor-a",
            full_name="Doctor A",
            role="DOCTOR",
            facility_id=facility_a.id,
            is_active=True,
        )
        doctor_b = UserModel(
            id="dir-doctor-b",
            username="dir-doctor-b",
            full_name="Doctor B",
            role="DOCTOR",
            facility_id=facility_b.id,
            is_active=True,
        )
        doctor_unassigned = UserModel(
            id="dir-doctor-unassigned",
            username="dir-doctor-unassigned",
            full_name="Doctor Unassigned",
            role="DOCTOR",
            facility_id=None,
            is_active=True,
        )
        db.add_all([facility_a, facility_b, doctor_a, doctor_b, doctor_unassigned])
        db.commit()

    def temporary_db():
        with Session(engine) as db:
            yield db

    app.dependency_overrides[lay_db] = temporary_db
    client = TestClient(app)
    try:
        yield {
            "client": client,
            "engine": engine,
            "token_a": create_access_token({"sub": "dir-doctor-a", "uid": "dir-doctor-a"}),
            "token_b": create_access_token({"sub": "dir-doctor-b", "uid": "dir-doctor-b"}),
            "token_unassigned": create_access_token({"sub": "dir-doctor-unassigned", "uid": "dir-doctor-unassigned"}),
        }
    finally:
        app.dependency_overrides.pop(lay_db, None)
        client.close()
        engine.dispose()


def test_patient_directory_is_facility_scoped_and_uses_optimistic_versions(patient_directory_env):
    env = patient_directory_env
    client = env["client"]
    headers_a = {"Authorization": f"Bearer {env['token_a']}"}
    headers_b = {"Authorization": f"Bearer {env['token_b']}"}

    created = client.post(
        "/api/patient-directory",
        headers=headers_a,
        json={"display_name": "Synthetic Patient Alpha", "birth_year": 1988},
    )
    benh_nhan = created.json()
    listed_a = client.get("/api/patient-directory", headers=headers_a)
    listed_b = client.get("/api/patient-directory", headers=headers_b)
    update_a = client.put(
        f"/api/patient-directory/{benh_nhan.get('id', 'missing')}",
        headers=headers_a,
        json={"display_name": "Synthetic Patient Alpha Updated", "expected_version": 1},
    )
    stale_update = client.put(
        f"/api/patient-directory/{benh_nhan.get('id', 'missing')}",
        headers=headers_a,
        json={"display_name": "Stale Overwrite", "expected_version": 1},
    )
    cross_facility_update = client.put(
        f"/api/patient-directory/{benh_nhan.get('id', 'missing')}",
        headers=headers_b,
        json={"display_name": "Cross-Facility Overwrite", "expected_version": 2},
    )
    deleted = client.delete(
        f"/api/patient-directory/{benh_nhan.get('id', 'missing')}?expected_version=2",
        headers=headers_a,
    )
    reopened_list = client.get("/api/patient-directory", headers=headers_a)

    assert created.status_code == 201, created.text
    assert benh_nhan["version"] == 1
    assert "source_patient_id" not in benh_nhan
    assert listed_a.status_code == listed_b.status_code == 200
    assert len(listed_a.json()["items"]) == 1
    assert listed_b.json()["items"] == []
    assert update_a.status_code == 200, update_a.text
    assert update_a.json()["version"] == 2
    assert stale_update.status_code == 409
    assert cross_facility_update.status_code == 404
    assert deleted.status_code == 204
    assert reopened_list.json()["items"] == []

    with Session(env["engine"]) as db:
        row = db.execute(
            text("SELECT display_name, is_active FROM patient_directory WHERE id = :id"),
            {"id": benh_nhan["id"]},
        ).one()
        assert row.display_name == "Synthetic Patient Alpha Updated"
        assert not row.is_active


def test_patient_directory_rejects_raw_identifier_fields_and_unassigned_users(patient_directory_env):
    client = patient_directory_env["client"]
    headers_a = {"Authorization": f"Bearer {patient_directory_env['token_a']}"}
    headers_unassigned = {"Authorization": f"Bearer {patient_directory_env['token_unassigned']}"}
    invalid = client.post(
        "/api/patient-directory",
        headers=headers_a,
        json={"display_name": "Synthetic Patient", "source_patient_id": "REAL-PID-MUST-NOT-BE-STORED"},
    )
    denied = client.post(
        "/api/patient-directory",
        headers=headers_unassigned,
        json={"display_name": "Unassigned User Record"},
    )

    assert invalid.status_code == 422
    assert denied.status_code == 403


def test_patient_directory_search_and_pagination_are_facility_scoped(patient_directory_env):
    client = patient_directory_env["client"]
    headers_a = {"Authorization": f"Bearer {patient_directory_env['token_a']}"}
    headers_b = {"Authorization": f"Bearer {patient_directory_env['token_b']}"}
    for name in ("Directory Alpha", "Directory Beta", "Directory Gamma"):
        phan_hoi = client.post(
            "/api/patient-directory",
            headers=headers_a,
            json={"display_name": name},
        )
        assert phan_hoi.status_code == 201, phan_hoi.text

    page = client.get("/api/patient-directory?limit=1&offset=1", headers=headers_a)
    searched = client.get("/api/patient-directory?search=Beta", headers=headers_a)
    cross_facility = client.get("/api/patient-directory?search=Beta", headers=headers_b)

    assert page.status_code == 200
    assert page.json()["total"] == 3
    assert len(page.json()["items"]) == 1
    assert searched.json()["total"] == 1
    assert searched.json()["items"][0]["display_name"] == "Directory Beta"
    assert cross_facility.json()["total"] == 0
    assert cross_facility.json()["items"] == []


def test_case_links_facility_directory_record_and_rejects_cross_facility_reference(patient_directory_env):
    env = patient_directory_env
    client = env["client"]
    headers_a = {"Authorization": f"Bearer {env['token_a']}", "Idempotency-Key": str(uuid4())}
    headers_b = {"Authorization": f"Bearer {env['token_b']}", "Idempotency-Key": str(uuid4())}
    phan_hoi_benh_nhan = client.post(
        "/api/patient-directory",
        headers={"Authorization": f"Bearer {env['token_a']}"},
        json={"display_name": "Directory Linked Patient", "birth_year": 1990},
    )
    ma_benh_nhan = phan_hoi_benh_nhan.json()["id"]

    case_a = client.post(
        "/api/cases",
        headers=headers_a,
        json={
            "patient_directory_id": ma_benh_nhan,
            "patient_age": "34",
            "study_date": "2026-11-04",
            "active_ovary_side": "UNKNOWN",
        },
    )
    case_b = client.post(
        "/api/cases",
        headers=headers_b,
        json={
            "patient_directory_id": ma_benh_nhan,
            "study_date": "2026-11-04",
            "active_ovary_side": "UNKNOWN",
        },
    )

    assert phan_hoi_benh_nhan.status_code == 201, phan_hoi_benh_nhan.text
    assert case_a.status_code == 200, case_a.text
    assert case_a.json()["patient_directory_id"] == ma_benh_nhan
    assert case_a.json()["patient_name"] == "Directory Linked Patient"
    assert case_a.json()["patient_age"] == "34"
    assert case_b.status_code == 404
    with Session(env["engine"]) as db:
        study = db.query(StudyModel).filter_by(id=case_a.json()["study_id"]).one()
        directory_patient = db.query(PatientDirectoryModel).filter_by(id=ma_benh_nhan).one()
        assert study.patient_directory_id == ma_benh_nhan
        assert study.patient_age == "34"
        assert study.facility_id == directory_patient.facility_id == "DIR-FAC-A"
        assert study.patient_id is None
        assert db.query(StudyModel).count() == 1


def test_concurrent_patient_directory_updates_do_not_overwrite_each_other(patient_directory_env):
    env = patient_directory_env
    client = env["client"]
    created = client.post(
        "/api/patient-directory",
        headers={"Authorization": f"Bearer {env['token_a']}"},
        json={"display_name": "Concurrent Original", "birth_year": 1991},
    )
    ma_benh_nhan = created.json()["id"]
    select_barrier = Barrier(2)

    def synchronize_reads(_connection, _cursor, statement, parameters, _context, _executemany):
        normalized = statement.lower()
        values = parameters.values() if isinstance(parameters, dict) else parameters
        if normalized.startswith("update patient_directory") and ma_benh_nhan in values:
            select_barrier.wait(timeout=10)

    event.listen(env["engine"], "before_cursor_execute", synchronize_reads)

    def update(name):
        with TestClient(client.app) as concurrent_client:
            return concurrent_client.put(
                f"/api/patient-directory/{ma_benh_nhan}",
                headers={"Authorization": f"Bearer {env['token_a']}"},
                json={"display_name": name, "expected_version": 1},
            )

    try:
        with ThreadPoolExecutor(max_workers=2) as workers:
            responses = list(workers.map(update, ["Concurrent Edit A", "Concurrent Edit B"]))
    finally:
        event.remove(env["engine"], "before_cursor_execute", synchronize_reads)

    assert sorted(response.status_code for response in responses) == [200, 409], [
        (response.status_code, response.text) for response in responses
    ]
    with Session(env["engine"]) as db:
        saved = db.get(PatientDirectoryModel, ma_benh_nhan)
        assert saved.version == 2
        assert saved.display_name in {"Concurrent Edit A", "Concurrent Edit B"}


def test_patient_directory_patient_code_generation_and_search(patient_directory_env):
    env = patient_directory_env
    client = env["client"]

    # 1. Create with auto-generated patient_code
    res_auto = client.post(
        "/api/patient-directory",
        headers={"Authorization": f"Bearer {env['token_a']}"},
        json={"display_name": "Nguyen Van Tu Dong", "birth_year": 1990},
    )
    assert res_auto.status_code == 201
    auto_data = res_auto.json()
    assert auto_data["patient_code"] is not None
    assert auto_data["patient_code"].startswith("PID-")

    # 2. Create with explicit HIS patient_code
    res_his = client.post(
        "/api/patient-directory",
        headers={"Authorization": f"Bearer {env['token_a']}"},
        json={"display_name": "Tran Thi HIS", "birth_year": 1985, "patient_code": "BN-2026-999"},
    )
    assert res_his.status_code == 201
    his_data = res_his.json()
    assert his_data["patient_code"] == "BN-2026-999"

    # 3. Search by patient_code
    search_res = client.get(
        "/api/patient-directory?search=BN-2026-999",
        headers={"Authorization": f"Bearer {env['token_a']}"},
    )
    assert search_res.status_code == 200
    search_data = search_res.json()
    assert search_data["total"] == 1
    assert search_data["items"][0]["display_name"] == "Tran Thi HIS"


def test_directory_demographics_roundtrip_and_identifier_privacy(patient_directory_env):
    env = patient_directory_env
    client = env["client"]
    headers = {"Authorization": f"Bearer {env['token_a']}"}
    payload = {
        "display_name": "Synthetic Demographics",
        "birth_date": "1997-06-28",
        "nationality": "VN",
        "phone": "0900000000",
        "national_id": "000000000001",
    }
    result = client.post("/api/patient-directory", headers=headers, json=payload)
    assert result.status_code == 201, result.text
    row = result.json()
    assert row["gender"] == "female"
    assert row["birth_year"] == 1997
    assert row["birth_date"] == "1997-06-28"
    assert row["phone"] == payload["phone"]
    assert row["nationality"] == "VN"
    assert row["has_national_id"] is True
    assert row["received_by"] == "Doctor A"
    assert payload["national_id"] not in result.text
    listed = client.get("/api/patient-directory", headers=headers).json()["items"][0]
    assert listed["phone"] == payload["phone"]
    updated = client.put(
        "/api/patient-directory/" + row["id"],
        headers=headers,
        json={"display_name": payload["display_name"], "phone": None, "expected_version": 1},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["phone"] is None
    assert updated.json()["has_national_id"] is True
    contradictory = client.put(
        "/api/patient-directory/" + row["id"],
        headers=headers,
        json={"display_name": payload["display_name"], "birth_year": 1998, "expected_version": 2},
    )
    assert contradictory.status_code == 422
    with Session(env["engine"]) as db:
        stored = db.get(PatientDirectoryModel, row["id"])
        assert len(stored.national_id_hmac) == 64
        assert stored.national_id_hmac != payload["national_id"]
        from backend.db.database import AuditLogModel

        assert payload["national_id"] not in str([r.details for r in db.query(AuditLogModel).all()])
    denied = client.get("/api/patient-directory/" + row["id"], headers={"Authorization": f"Bearer {env['token_b']}"})
    assert denied.status_code == 404


@pytest.mark.parametrize(
    "extra",
    [
        {"phone": "abc"},
        {"national_id": "abc"},
        {"gender": "invalid"},
        {"birth_date": "2999-01-01"},
        {"birth_date": "1997-06-28", "birth_year": 1998},
    ],
)
def test_directory_rejects_invalid_demographics(patient_directory_env, extra):
    env = patient_directory_env
    result = env["client"].post(
        "/api/patient-directory",
        headers={"Authorization": f"Bearer {env['token_a']}"},
        json={"display_name": "Synthetic Invalid", **extra},
    )
    assert result.status_code == 422, result.text


def test_directory_migration_preserves_legacy_rows(tmp_path):
    from backend.db.database import _run_sqlite_schema_migrations

    engine = create_engine(f"sqlite:///{tmp_path / 'legacy.sqlite3'}")
    with engine.begin() as connection:
        connection.execute(
            text("""CREATE TABLE patient_directory (
            id VARCHAR(36) PRIMARY KEY, facility_id VARCHAR(36) NOT NULL,
            patient_code VARCHAR(32), display_name VARCHAR(120) NOT NULL, birth_year INTEGER,
            version INTEGER NOT NULL DEFAULT 1, is_active BOOLEAN NOT NULL DEFAULT 1,
            created_at DATETIME NOT NULL, updated_at DATETIME NOT NULL)""")
        )
    Base.metadata.create_all(engine)
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO facilities (id, facility_code, name, is_active) VALUES ('legacy-fac', 'LEG', 'Legacy Facility', 1)"
            )
        )
        connection.execute(
            text(
                "INSERT INTO patient_directory (id, facility_id, patient_code, display_name, birth_year, created_at, updated_at) VALUES ('legacy-row', 'legacy-fac', 'INTERNAL-LEGACY', 'Synthetic Legacy', 1980, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
            )
        )
    for _ in range(2):
        _run_sqlite_schema_migrations(engine.connect())
    with Session(engine) as db:
        row = db.get(PatientDirectoryModel, "legacy-row")
        assert row.display_name == "Synthetic Legacy"
        assert row.patient_code == "INTERNAL-LEGACY"
        assert row.birth_year == 1980
        assert row.gender == "female"
        assert row.national_id_hmac is None
        assert row.phone is None
    engine.dispose()


def test_directory_lists_latest_visit_and_assigned_doctor(patient_directory_env):
    env = patient_directory_env
    headers = {"Authorization": f"Bearer {env['token_a']}"}
    patient = (
        env["client"]
        .post("/api/patient-directory", headers=headers, json={"display_name": "Synthetic Visit Patient"})
        .json()
    )
    from datetime import datetime

    with Session(env["engine"]) as db:
        db.add_all(
            [
                StudyModel(
                    id="synthetic-old",
                    patient_directory_id=patient["id"],
                    facility_id="DIR-FAC-A",
                    study_date="2026-11-12",
                    created_at=datetime(2026, 11, 12),
                    assignee_id="dir-doctor-a",
                ),
                StudyModel(
                    id="synthetic-new",
                    patient_directory_id=patient["id"],
                    facility_id="DIR-FAC-A",
                    study_date="2026-11-13",
                    created_at=datetime(2026, 11, 13),
                    assignee_id="dir-doctor-a",
                ),
            ]
        )
        db.commit()
        visit_no = db.get(StudyModel, "synthetic-new").visit_no
    listed = env["client"].get("/api/patient-directory", headers=headers).json()["items"][0]
    assert listed["visit_no"] == visit_no
    assert listed["received_at"].startswith("2026-11-13")
    assert listed["received_at"].endswith(("Z", "+00:00"))
    assert listed["received_by"] == "Doctor A"


def test_directory_cccd_without_secret_fails_closed(patient_directory_env, monkeypatch):
    from backend.app.routers import patient_directory

    def unavailable_key(**kwargs):
        raise RuntimeError("Key unavailable")

    monkeypatch.setattr(patient_directory, "bi_mat_pid_benh_nhan", unavailable_key)
    env = patient_directory_env
    response = env["client"].post(
        "/api/patient-directory",
        headers={"Authorization": f"Bearer {env['token_a']}"},
        json={"display_name": "Synthetic Missing Key", "national_id": "000000000001"},
    )
    assert response.status_code == 503
    with Session(env["engine"]) as db:
        assert db.query(PatientDirectoryModel).count() == 0


def test_directory_validation_does_not_echo_cccd(patient_directory_env):
    env = patient_directory_env
    response = env["client"].post(
        "/api/patient-directory",
        headers={"Authorization": f"Bearer {env['token_a']}"},
        json={
            "display_name": "Synthetic Validation",
            "national_id": "000000000001",
            "birth_date": "1997-06-28",
            "birth_year": 1998,
        },
    )
    assert response.status_code == 422
    assert "000000000001" not in response.text
    assert "input" not in response.json()["detail"][0]


def test_directory_records_dual_role_receiver(patient_directory_env):
    from backend.db.database import UserRoleGrantModel

    env = patient_directory_env
    with Session(env["engine"]) as db:
        db.add(
            UserModel(
                id="dir-dual",
                username="dir-dual",
                full_name="Dual Role",
                role="ADMIN",
                facility_id="DIR-FAC-A",
                is_active=True,
            )
        )
        db.add_all(
            [
                UserRoleGrantModel(user_id="dir-dual", role="ADMIN"),
                UserRoleGrantModel(user_id="dir-dual", role="DOCTOR"),
            ]
        )
        db.commit()
    headers = {"Authorization": "Bearer " + create_access_token({"sub": "dir-dual", "uid": "dir-dual"})}
    created = env["client"].post("/api/patient-directory", headers=headers, json={"display_name": "Synthetic Dual"})
    assert created.status_code == 201, created.text
    assert created.json()["received_by"] == "Dual Role"
    listed = env["client"].get("/api/patient-directory", headers=headers).json()["items"]
    assert [item["received_by"] for item in listed] == ["Dual Role"]


@pytest.mark.parametrize("dual_role", [False, True])
def test_patient_creation_records_doctor_and_visit_is_assigned_immediately(patient_directory_env, dual_role):
    from backend.db.database import UserRoleGrantModel

    env = patient_directory_env
    if dual_role:
        with Session(env["engine"]) as db:
            doctor = db.get(UserModel, "dir-doctor-a")
            doctor.role = "ADMIN"
            doctor.is_global_admin = True
            db.add_all(
                [
                    UserRoleGrantModel(user_id=doctor.id, role="ADMIN"),
                    UserRoleGrantModel(user_id=doctor.id, role="DOCTOR"),
                ]
            )
            db.commit()
    headers = {"Authorization": f"Bearer {env['token_a']}"}
    created = env["client"].post(
        "/api/patient-directory", headers=headers, json={"display_name": "Synthetic Assigned Patient"}
    )
    assert created.status_code == 201, created.text
    patient = created.json()
    assert patient["received_by"] == "Doctor A"
    visit = env["client"].post(
        "/api/cases",
        headers={**headers, "Idempotency-Key": str(uuid4())},
        json={"patient_directory_id": patient["id"], "study_date": "2026-11-14T09:00"},
    )
    assert visit.status_code == 200, visit.text
    with Session(env["engine"]) as db:
        study = db.get(StudyModel, visit.json()["study_id"])
        assert study.assignee_id == "dir-doctor-a"
        assert study.patient_directory_id == patient["id"]
        assert study.facility_id == "DIR-FAC-A"
        assert study.visit_no
    listed = env["client"].get("/api/patient-directory", headers=headers).json()["items"]
    assert listed[0]["received_by"] == "Doctor A"
    assert listed[0]["visit_no"] == visit.json()["visit_no"]


def test_case_detail_carries_persisted_report_demographics(patient_directory_env):
    env = patient_directory_env
    headers = {"Authorization": f"Bearer {env['token_a']}"}
    patient = (
        env["client"]
        .post(
            "/api/patient-directory",
            headers=headers,
            json={"display_name": "Synthetic Report Patient", "birth_date": "1990-02-03", "gender": "female"},
        )
        .json()
    )
    year_only = (
        env["client"]
        .post(
            "/api/patient-directory",
            headers=headers,
            json={"display_name": "Synthetic Year Patient", "birth_year": 1985, "gender": "unknown"},
        )
        .json()
    )
    with Session(env["engine"]) as db:
        db.add_all(
            [
                StudyModel(
                    id="synthetic-report-study",
                    patient_directory_id=patient["id"],
                    facility_id="DIR-FAC-A",
                    study_date="2026-11-13",
                    assignee_id="dir-doctor-a",
                ),
                StudyModel(
                    id="synthetic-year-study",
                    patient_directory_id=year_only["id"],
                    facility_id="DIR-FAC-A",
                    study_date="2026-11-13",
                    assignee_id="dir-doctor-a",
                ),
            ]
        )
        db.commit()
    detail = env["client"].get("/api/cases/synthetic-report-study", headers=headers)
    assert detail.status_code == 200, detail.text
    assert detail.json()["patient_birth_date"] == "1990-02-03"
    assert detail.json()["patient_gender"] == "female"
    year_detail = env["client"].get("/api/cases/synthetic-year-study", headers=headers).json()
    assert year_detail["patient_birth_date"] == "1985"
    assert year_detail["patient_gender"] == "unknown"
