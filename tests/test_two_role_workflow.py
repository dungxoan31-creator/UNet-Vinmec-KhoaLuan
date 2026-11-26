import re
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.main import app
from backend.app.security import create_access_token
from backend.db.database import Base, FacilityModel, UserModel, UserRoleGrantModel, lay_db

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def two_role_env(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_JWT_SECRET", "test-secret-two-role-contract-2026")
    monkeypatch.setenv("APP_DATA_DIR", str(tmp_path))

    engine = create_engine(
        f"sqlite:///{tmp_path / 'two_role_workflow.db'}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    admin_id = str(uuid.uuid4())
    facility_id = "FAC-TWO-ROLE-TEST"

    with Session(engine) as db:
        db.add(
            FacilityModel(
                id=facility_id,
                facility_code="FAC-TWO-ROLE",
                name="Two role test facility",
                is_active=True,
            )
        )
        db.add(
            UserModel(
                id=admin_id,
                full_name="Two Role Admin",
                role="ADMIN",
                role_grants=[UserRoleGrantModel(role="ADMIN")],
                is_active=True,
                token_version=1,
                is_global_admin=True,
            )
        )
        db.commit()

    def temporary_db():
        with Session(engine) as session:
            yield session

    previous_db_override = app.dependency_overrides.get(lay_db)
    app.dependency_overrides[lay_db] = temporary_db
    client = TestClient(app, raise_server_exceptions=False)
    admin_headers = {
        "Authorization": "Bearer " + create_access_token({"sub": "two-role-admin", "uid": admin_id, "token_version": 1})
    }

    try:
        yield {
            "client": client,
            "engine": engine,
            "admin_headers": admin_headers,
            "facility_id": facility_id,
        }
    finally:
        app.dependency_overrides.pop(lay_db, None)
        if previous_db_override is not None:
            app.dependency_overrides[lay_db] = previous_db_override
        client.close()
        engine.dispose()


def test_admin_user_api_provisions_email_bound_doctor_without_credentials(two_role_env):
    email = f"doctor-{uuid.uuid4().hex[:8]}@example.test"
    response = two_role_env["client"].post(
        "/api/admin/users",
        headers=two_role_env["admin_headers"],
        json={
            "email": email,
            "full_name": "Canonical actor",
            "department": "Khoa Chẩn đoán hình ảnh",
            "facility_id": two_role_env["facility_id"],
        },
    )

    assert response.status_code == 200, response.text
    with Session(two_role_env["engine"]) as db:
        created = db.query(UserModel).filter_by(email=email).one()
        assert created.role == "DOCTOR"
        assert created.password_hash is None
        assert [grant.role for grant in created.role_grants] == ["DOCTOR"]


def test_admin_user_api_rejects_a_second_admin(two_role_env):
    response = two_role_env["client"].post(
        "/api/admin/users",
        headers=two_role_env["admin_headers"],
        json={
            "email": f"second-admin-{uuid.uuid4().hex[:8]}@example.test",
            "full_name": "Second administrator",
            "department": "Quản trị",
            "role": "ADMIN",
            "password": "Canonical-Role-Password-2026!",
            "facility_id": two_role_env["facility_id"],
        },
    )

    assert response.status_code == 422, response.text


@pytest.mark.parametrize(
    "role",
    ["BS", "QT", "TK", "SENIOR", "SECRETARY", "TECHNICIAN", "KT", "KTV"],
)
def test_admin_user_api_rejects_legacy_and_display_role_values(two_role_env, role):
    response = two_role_env["client"].post(
        "/api/admin/users",
        headers=two_role_env["admin_headers"],
        json={
            "username": f"legacy-{role.lower()}-{uuid.uuid4().hex[:8]}",
            "full_name": "Legacy role must be rejected",
            "role": role,
            "password": "Canonical-Role-Password-2026!",
            "facility_id": two_role_env["facility_id"],
        },
    )

    assert response.status_code == 422, response.text


@pytest.mark.parametrize("role", ["SENIOR", "TK", "TECHNICIAN", "KT", "KTV"])
def test_existing_noncanonical_accounts_cannot_login_or_reuse_access_tokens(two_role_env, role):
    username = f"retired-{role.lower()}-{uuid.uuid4().hex[:8]}"
    user_id = str(uuid.uuid4())
    with Session(two_role_env["engine"]) as db:
        db.add(
            UserModel(
                id=user_id,
                full_name="Retired role test account",
                facility_id=two_role_env["facility_id"],
                is_active=True,
                token_version=1,
            )
        )
        db.commit()
        # A retired role label cannot be stored as authority: the grant domain is ADMIN/DOCTOR only.
        db.add(UserRoleGrantModel(user_id=user_id, role=role))
        with pytest.raises(IntegrityError, match="ck_user_role_grants_canonical_role|CHECK"):
            db.commit()
        db.rollback()

    client = two_role_env["client"]
    login = client.post(
        "/api/auth/login",
        json={"username": username, "password": "Legacy-Role-Password-2026!"},
    )
    assert login.status_code == 404, login.text

    legacy_headers = {
        "Authorization": "Bearer " + create_access_token({"sub": username, "uid": user_id, "token_version": 1})
    }
    current_user = client.get("/api/auth/current-user", headers=legacy_headers)
    assert current_user.status_code == 403, current_user.text


def _object_body(source: str, declaration: str) -> str:
    match = re.search(rf"{re.escape(declaration)}\s*\{{(.*?)\n\}};", source, re.S)
    assert match, f"Could not find {declaration} object"
    return match.group(1)


def test_client_role_and_navigation_contract_has_only_the_two_target_actors():
    state = (ROOT / "frontend/app/state.js").read_text(encoding="utf-8")
    navigation = (ROOT / "frontend/app/navigation.js").read_text(encoding="utf-8")
    cases = (ROOT / "frontend/app/cases.js").read_text(encoding="utf-8")
    worklist = (ROOT / "frontend/app/worklist.js").read_text(encoding="utf-8")
    admin_users = (ROOT / "frontend/app/admin-users.js").read_text(encoding="utf-8")

    role_body = _object_body(state, "export const roleLabels =")
    role_entries = dict(re.findall(r'^\s*([A-Z_]+):\s*"([A-Z]+)"\s*,?\s*$', role_body, re.M))
    assert role_entries == {}
    assert 'DOCTOR: "Bác sĩ"' in role_body
    assert 'ADMIN: "Quản trị viên"' in role_body
    assert "export const userRoles" in state
    assert "export const hasRole" in state

    permission_body = _object_body(state, "export const permissions =")
    permission_roles = re.findall(r"^\s*([A-Z_]+):", permission_body, re.M)
    assert set(permission_roles) - {"SHARED"} == {"DOCTOR", "ADMIN"}
    assert '"approval"' not in permission_body
    doctor_permissions = re.search(r"DOCTOR:\s*\[(.*?)\]", permission_body, re.S)
    admin_permissions = re.search(r"ADMIN:\s*\[(.*?)\]", permission_body, re.S)
    assert doctor_permissions and '"evaluation"' not in doctor_permissions.group(1)
    # The evaluation UI is retired for both roles (see tests/test_evaluation_ui_permissions.mjs).
    assert admin_permissions and '"evaluation"' not in admin_permissions.group(1)
    assert doctor_permissions and '"dashboard"' in doctor_permissions.group(1)
    assert admin_permissions and '"dashboard"' not in admin_permissions.group(1)

    assert 'request("/api/admin/users", { method: "POST", body })' in admin_users
    assert 'request("/api/admin/google/links"' in admin_users
    assert "data-approve-link" in admin_users
    assert 'name="password"' not in admin_users
    assert 'name="role"' not in admin_users

    for source in (navigation, cases, worklist):
        assert "approval" not in source.lower()
        assert not re.search(r"role\(\)\s*===?\s*\"(?:TK|KT)\"", source)
        assert not re.search(r"technician_id|assign(?:ment)?[^\n]{0,40}technician", source, re.I)

    assert not re.search(r"state\.user\?\.role\s*===?\s*\"(?:SENIOR|TK|TECHNICIAN|KT|KTV)\"", cases)
    assert 'queue: "doctor"' in cases
    assert 'from "./approval.js"' not in navigation
    assert "SENIOR:" not in role_body
    assert "TK:" not in role_body
    assert "TECHNICIAN:" not in role_body
