import uuid

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from backend.app.main import app
from backend.app.security import create_access_token
from backend.db.database import AuditLogModel, Base, FacilityModel, UserModel, UserRoleGrantModel, lay_db
from backend.schemas.schemas import AdminCreateUserRequest, AdminCreateUserResponse


@pytest.fixture
def test_env(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_JWT_SECRET", "test-secret-r3-onboarding-credential-handover-998877")
    monkeypatch.setenv("APP_DATA_DIR", str(tmp_path))

    db_path = tmp_path / "test_admin_r3.db"
    engine = create_engine(
        f"sqlite:///{db_path}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)

    ma_quan_tri_vien = str(uuid.uuid4())
    ma_bac_si = str(uuid.uuid4())

    with Session(engine) as db:
        nguoi_dung_quan_tri = UserModel(
            id=ma_quan_tri_vien,
            email="admin-r3@example.test",
            email_verified=True,
            full_name="Admin R3",
            role="ADMIN",
            is_global_admin=True,
            is_active=True,
            token_version=1,
        )
        nguoi_dung_bac_si = UserModel(
            id=ma_bac_si,
            full_name="Doctor R3",
            role="DOCTOR",
            is_active=True,
            token_version=1,
            email="doctor-r3@example.test",
            email_verified=True,
        )
        db.add_all([nguoi_dung_quan_tri, nguoi_dung_bac_si])
        db.add_all(
            [
                UserRoleGrantModel(user_id=ma_quan_tri_vien, role="ADMIN"),
                UserRoleGrantModel(user_id=ma_bac_si, role="DOCTOR"),
            ]
        )
        db.commit()

    def temporary_db():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[lay_db] = temporary_db
    client = TestClient(app, raise_server_exceptions=False)

    admin_headers = {
        "Authorization": "Bearer "
        + create_access_token({"sub": ma_quan_tri_vien, "uid": ma_quan_tri_vien, "token_version": 1})
    }
    doctor_headers = {
        "Authorization": "Bearer " + create_access_token({"sub": ma_bac_si, "uid": ma_bac_si, "token_version": 1})
    }

    try:
        yield {
            "client": client,
            "engine": engine,
            "admin_headers": admin_headers,
            "doctor_headers": doctor_headers,
            "admin_id": ma_quan_tri_vien,
            "doctor_id": ma_bac_si,
        }
    finally:
        app.dependency_overrides.pop(lay_db, None)
        client.close()
        engine.dispose()


def test_schema_contracts():
    """Admin provisioning uses an email identity and exposes no password material."""
    create_req = AdminCreateUserRequest(
        email=" New.Doctor@Example.Test ",
        full_name="New Doctor",
        facility_id="facility-1",
    )
    assert create_req.email == "new.doctor@example.test"
    create_resp = AdminCreateUserResponse(
        status="SUCCESS",
        user_id="test-id",
        email="doctor@example.test",
        roles=["DOCTOR"],
    )
    assert create_resp.status == "SUCCESS"
    assert create_resp.roles == ["DOCTOR"]
    with pytest.raises(ValidationError):
        AdminCreateUserRequest(
            email="doctor@example.test",
            full_name="Doctor",
            facility_id="facility-1",
            password="legacy-password",
        )


def test_admin_provisioning_rejects_password_and_role_fields(test_env):
    client = test_env["client"]
    admin_headers = test_env["admin_headers"]

    create = client.post(
        "/api/admin/users",
        headers=admin_headers,
        json={
            "email": "short-password@example.test",
            "full_name": "Short Password User",
            "facility_id": "FAC-DEFAULT-TEST",
            "password": "legacy-password",
            "role": "ADMIN",
        },
    )
    assert create.status_code == 422, create.text


def test_admin_creates_preprovisioned_doctor_without_password(test_env):
    client = test_env["client"]
    admin_headers = test_env["admin_headers"]
    with Session(test_env["engine"]) as db:
        db.get(FacilityModel, "FAC-DEFAULT-TEST").config = {
            "departments": [{"id": "dep-ps", "name": "Khoa Phụ sản", "code": "PS"}],
        }
        db.commit()

    payload = {
        "email": "dr.new.specialist@example.test",
        "full_name": "BS. Nguyễn Văn Mới",
        "department": "Khoa Phụ sản",
        "facility_id": "FAC-DEFAULT-TEST",
    }
    resp = client.post("/api/admin/users", headers=admin_headers, json=payload)
    assert resp.status_code == 200, resp.text
    data = resp.json()

    assert data["status"] == "SUCCESS"
    assert data["user_id"]
    assert data["email"] == payload["email"]
    assert data["roles"] == ["DOCTOR"]
    assert not {"password", "temp_password", "must_change_password", "username"}.intersection(data)
    with Session(test_env["engine"]) as db:
        bac_si = db.get(UserModel, data["user_id"])
        assert bac_si.email_verified is False


def test_global_admin_updates_user_profile_and_facility(test_env):
    env = test_env
    with Session(env["engine"]) as db:
        db.add(
            FacilityModel(
                id="FAC-EDIT",
                facility_code="FAC-EDIT",
                name="Cơ sở mới",
                is_active=True,
                config={"departments": [{"id": "dep-ps", "name": "Khoa Phụ sản", "code": "PS"}]},
            )
        )
        db.commit()
    response = env["client"].patch(
        f"/api/admin/users/{env['doctor_id']}",
        headers=env["admin_headers"],
        json={"full_name": "Bác sĩ mới", "department": "Khoa Phụ sản", "facility_id": "FAC-EDIT"},
    )
    assert response.status_code == 200, response.text
    with Session(env["engine"]) as db:
        doctor = db.get(UserModel, env["doctor_id"])
        assert (doctor.full_name, doctor.department, doctor.facility_id) == ("Bác sĩ mới", "Khoa Phụ sản", "FAC-EDIT")
        assert doctor.token_version == 2
        audit = db.query(AuditLogModel).filter_by(entity_id=doctor.id, action_type="ADMIN_USER_UPDATE").one()
        assert audit.details["facility_id"] == "FAC-EDIT"


@pytest.mark.parametrize("facility_id", [None, "", "UNKNOWN", "FAC-INACTIVE"])
def test_user_facility_update_rejects_invalid_destination(test_env, facility_id):
    env = test_env
    with Session(env["engine"]) as db:
        db.add(FacilityModel(id="FAC-INACTIVE", facility_code="FAC-INACTIVE", name="Inactive", is_active=False))
        db.commit()
    response = env["client"].patch(
        f"/api/admin/users/{env['doctor_id']}",
        headers=env["admin_headers"],
        json={"department": "Should not persist", "facility_id": facility_id},
    )
    assert response.status_code == 422, response.text
    with Session(env["engine"]) as db:
        assert db.get(UserModel, env["doctor_id"]).department != "Should not persist"


def test_global_admin_facility_affiliation_preserves_system_scope(test_env):
    env = test_env
    with Session(env["engine"]) as db:
        db.add(FacilityModel(id="FAC-OTHER", facility_code="FAC-OTHER", name="Other facility", is_active=True))
        db.get(UserModel, env["doctor_id"]).facility_id = "FAC-OTHER"
        db.commit()
    for facility_id in ("FAC-DEFAULT-TEST", None):
        response = env["client"].patch(
            f"/api/admin/users/{env['admin_id']}",
            headers=env["admin_headers"],
            json={"facility_id": facility_id},
        )
        assert response.status_code == 200, response.text
        profile = env["client"].get("/api/auth/current-user", headers=env["admin_headers"])
        assert profile.status_code == 200, profile.text
        assert profile.json()["facility_id"] == facility_id
        assert profile.json()["is_global_admin"] is True
        users = env["client"].get("/api/auth/users", headers=env["admin_headers"])
        assert users.status_code == 200, users.text
        assert {user["id"] for user in users.json()} == {env["admin_id"], env["doctor_id"]}
        with Session(env["engine"]) as db:
            admin = db.get(UserModel, env["admin_id"])
            assert admin.token_version == 1
            assert admin.is_global_admin is True


@pytest.mark.parametrize("facility_id", ["UNKNOWN", "FAC-INACTIVE", ""])
def test_global_admin_facility_rejects_invalid_destination(test_env, facility_id):
    env = test_env
    with Session(env["engine"]) as db:
        db.add(FacilityModel(id="FAC-INACTIVE", facility_code="FAC-INACTIVE", name="Inactive", is_active=False))
        db.commit()
    response = env["client"].patch(
        f"/api/admin/users/{env['admin_id']}",
        headers=env["admin_headers"],
        json={"facility_id": facility_id},
    )
    assert response.status_code == 422, response.text
    with Session(env["engine"]) as db:
        assert db.get(UserModel, env["admin_id"]).facility_id is None


def test_facility_admin_cannot_manage_global_admin_at_same_workplace(test_env):
    env = test_env
    from backend.app.main import app
    from backend.app.security import require_admin

    with Session(env["engine"]) as db:
        db.get(UserModel, env["admin_id"]).facility_id = "FAC-DEFAULT-TEST"
        db.add(
            UserModel(
                id="local-admin",
                email="local-admin@example.test",
                email_verified=True,
                full_name="Local Admin",
                # No ADMIN grant: uq_user_role_grants_admin permits one ADMIN; override require_admin
                # below to exercise the facility-scoped (non-global) admin branch.
                facility_id="FAC-DEFAULT-TEST",
                is_active=True,
                token_version=1,
            )
        )
        db.commit()

    def _local_admin():
        with Session(env["engine"]) as db:
            user = db.get(UserModel, "local-admin")
            _ = user.role_grants
            db.expunge(user)
            return user

    previous = app.dependency_overrides.get(require_admin)
    app.dependency_overrides[require_admin] = _local_admin
    try:
        users = env["client"].get("/api/auth/users", headers=env["admin_headers"])
        assert users.status_code == 200, users.text
        assert env["admin_id"] not in {user["id"] for user in users.json()}
        for method, body in (("PATCH", {"full_name": "Unauthorized"}), ("DELETE", None)):
            response = env["client"].request(
                method, f"/api/admin/users/{env['admin_id']}", headers=env["admin_headers"], json=body
            )
            assert response.status_code == 404, response.text
    finally:
        if previous is None:
            app.dependency_overrides.pop(require_admin, None)
        else:
            app.dependency_overrides[require_admin] = previous


def test_user_update_api_fails_closed_for_role_and_facility_changes(test_env):
    env = test_env
    from backend.app.main import app
    from backend.app.security import require_admin

    ma_co_so = "FACILITY-ROLE-UPDATE-TEST"
    with Session(env["engine"]) as db:
        co_so = FacilityModel(
            id=ma_co_so,
            facility_code=ma_co_so,
            name="Facility role update test",
            is_active=True,
        )
        db.add(co_so)
        db.flush()
        bac_si = db.get(UserModel, env["doctor_id"])
        bac_si.facility_id = ma_co_so
        db.add(
            UserModel(
                id="local-admin-update",
                email="local-admin-update@example.test",
                email_verified=True,
                full_name="Local Admin Update",
                facility_id=ma_co_so,
                is_active=True,
                token_version=1,
            )
        )
        db.commit()

    def _local_admin():
        with Session(env["engine"]) as db:
            user = db.get(UserModel, "local-admin-update")
            _ = user.role_grants
            db.expunge(user)
            return user

    previous = app.dependency_overrides.get(require_admin)
    app.dependency_overrides[require_admin] = _local_admin
    try:
        phan_hoi_vai_tro = env["client"].patch(
            f"/api/admin/users/{env['doctor_id']}",
            headers=env["admin_headers"],
            json={"role": "ADMIN"},
        )
        assert phan_hoi_vai_tro.status_code == 501, phan_hoi_vai_tro.text

        scope_response = env["client"].patch(
            f"/api/admin/users/{env['doctor_id']}",
            headers=env["admin_headers"],
            json={"facility_id": "OTHER-FACILITY"},
        )
        assert scope_response.status_code == 501, scope_response.text
    finally:
        if previous is None:
            app.dependency_overrides.pop(require_admin, None)
        else:
            app.dependency_overrides[require_admin] = previous

    with Session(env["engine"]) as db:
        bac_si = db.get(UserModel, env["doctor_id"])
        grants = db.query(UserRoleGrantModel).filter_by(user_id=bac_si.id).all()
        role_updates = (
            db.query(AuditLogModel)
            .filter_by(
                entity_id=bac_si.id,
                action_type="ADMIN_USER_UPDATE",
            )
            .count()
        )
        assert bac_si.role == "DOCTOR"
        assert bac_si.facility_id == ma_co_so
        assert [grant.role for grant in grants] == ["DOCTOR"]
        assert role_updates == 0


def test_admin_user_list_exposes_email_and_google_link_state_without_identity_secret(test_env):
    env = test_env
    with Session(env["engine"]) as db:
        bac_si = db.get(UserModel, env["doctor_id"])
        bac_si.google_subject = "synthetic-google-subject-r3"
        bac_si.email_verified = True
        db.commit()

    phan_hoi = env["client"].get("/api/auth/users", headers=env["admin_headers"])
    assert phan_hoi.status_code == 200, phan_hoi.text
    danh_sach_nguoi_dung = {user["id"]: user for user in phan_hoi.json()}
    bac_si = danh_sach_nguoi_dung[env["doctor_id"]]
    assert bac_si["email"] == "doctor-r3@example.test"
    assert bac_si["email_verified"] is True
    assert bac_si["google_linked"] is True
    assert "google_subject" not in bac_si


def test_doctor_cannot_change_facility(test_env):
    with Session(test_env["engine"]) as db:
        original_facility = db.get(UserModel, test_env["doctor_id"]).facility_id
        db.add(FacilityModel(id="FAC-OTHER", facility_code="FAC-OTHER", name="Other facility", is_active=True))
        db.commit()

    response = test_env["client"].patch(
        f"/api/admin/users/{test_env['doctor_id']}",
        headers=test_env["doctor_headers"],
        json={"facility_id": "FAC-OTHER"},
    )

    assert response.status_code == 403, response.text
    with Session(test_env["engine"]) as db:
        assert db.get(UserModel, test_env["doctor_id"]).facility_id == original_facility


def test_non_admin_cannot_create_user_and_password_reset_route_is_removed(test_env):
    client = test_env["client"]
    doctor_headers = test_env["doctor_headers"]
    ma_bac_si = test_env["doctor_id"]

    create_resp = client.post(
        "/api/admin/users",
        headers=doctor_headers,
        json={
            "email": "unauthorized@example.test",
            "full_name": "Test",
            "facility_id": "FAC-DEFAULT-TEST",
        },
    )
    assert create_resp.status_code == 403

    reset_path = f"/api/admin/users/{ma_bac_si}/reset-password"
    assert client.post(reset_path, headers=doctor_headers, json={}).status_code == 404
    assert client.post(reset_path, json={}).status_code == 404
    assert (
        client.post(
            "/api/admin/users",
            json={"email": "unauth@example.test", "full_name": "Test", "facility_id": "FAC-DEFAULT-TEST"},
        ).status_code
        == 401
    )


def test_admin_create_user_email_validation_and_duplicate_protection(test_env):
    client = test_env["client"]
    admin_headers = test_env["admin_headers"]

    invalid_email = client.post(
        "/api/admin/users",
        headers=admin_headers,
        json={"email": "not-an-email", "full_name": "Invalid", "facility_id": "FAC-DEFAULT-TEST"},
    )
    assert invalid_email.status_code == 422

    payload = {
        "email": "unique.doctor@example.test",
        "full_name": "Unique Doctor",
        "facility_id": "FAC-DEFAULT-TEST",
    }
    created = client.post(
        "/api/admin/users",
        headers=admin_headers,
        json=payload,
    )
    assert created.status_code == 200, created.text

    duplicate = client.post(
        "/api/admin/users",
        headers=admin_headers,
        json={**payload, "email": payload["email"].upper()},
    )
    assert duplicate.status_code == 409
