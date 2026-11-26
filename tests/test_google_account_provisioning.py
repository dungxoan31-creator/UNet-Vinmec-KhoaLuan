"""Configured-admin bootstrap, passwordless provisioning, and link approval."""

import importlib
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from backend.app.main import app
from backend.app.security import create_access_token
from backend.db.database import (
    AuditLogModel,
    Base,
    FacilityModel,
    PendingGoogleIdentityLinkModel,
    UserModel,
    UserRoleGrantModel,
    lay_db,
)


def _engine_moi(tmp_path):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'google-provisioning.db'}",
        connect_args={"check_same_thread": False, "timeout": 30},
    )
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        if db.get(FacilityModel, "FAC-DEFAULT-TEST") is None:
            db.add(
                FacilityModel(
                    id="FAC-DEFAULT-TEST",
                    facility_code=f"FAC-{uuid.uuid4().hex[:8]}",
                    name="Provisioning Test Facility",
                    is_active=True,
                )
            )
            db.commit()
    return engine


def _them_nguoi_dung(
    engine, *, ma_nguoi_dung, username, email, roles, ma_co_so=None, quan_tri_vien_toan_cuc=False, doi_tuong_google=None
):
    with Session(engine) as db:
        db.add(
            UserModel(
                id=ma_nguoi_dung,
                email=email,
                email_verified=True,
                google_subject=doi_tuong_google,
                full_name=username,
                role="ADMIN" if "ADMIN" in roles else "DOCTOR",
                is_global_admin=quan_tri_vien_toan_cuc,
                facility_id=ma_co_so,
                is_active=True,
            )
        )
        db.flush()
        db.add_all([UserRoleGrantModel(user_id=ma_nguoi_dung, role=role) for role in roles])
        db.commit()


@pytest.fixture
def provisioning_client(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_JWT_SECRET", "test-only-long-random-signing-secret-123456")
    engine = _engine_moi(tmp_path)
    admin_id = "configured-test-admin"
    doctor_id = "configured-test-doctor"
    _them_nguoi_dung(
        engine,
        ma_nguoi_dung=admin_id,
        username="test-admin",
        email="admin@example.test",
        roles=["ADMIN", "DOCTOR"],
        quan_tri_vien_toan_cuc=True,
    )
    _them_nguoi_dung(
        engine,
        ma_nguoi_dung=doctor_id,
        username="test-doctor",
        email="doctor@example.test",
        roles=["DOCTOR"],
        ma_co_so="FAC-DEFAULT-TEST",
    )

    def temporary_db():
        with Session(engine) as db:
            yield db

    app.dependency_overrides[lay_db] = temporary_db
    with TestClient(app) as client:
        yield {
            "client": client,
            "engine": engine,
            "admin_id": admin_id,
            "doctor_id": doctor_id,
            "admin_headers": {
                "Authorization": "Bearer "
                + create_access_token({"sub": "test-admin", "uid": admin_id, "token_version": 1})
            },
            "doctor_headers": {
                "Authorization": "Bearer "
                + create_access_token({"sub": "test-doctor", "uid": doctor_id, "token_version": 1})
            },
        }
    app.dependency_overrides.pop(lay_db, None)
    engine.dispose()


@pytest.mark.parametrize("path", ["/api/auth/users", "/api/auth/current-user"])
def test_profiles_serialize_nullable_workplace_fields(provisioning_client, path):
    fixture = provisioning_client
    db_fields = ("department", "title")
    response_fields = ("department", "title")
    with Session(fixture["engine"]) as db:
        db.query(UserModel).filter_by(id=fixture["doctor_id"]).update({field: None for field in db_fields})
        db.commit()

    headers = fixture["admin_headers"] if path.endswith("/users") else fixture["doctor_headers"]
    response = fixture["client"].get(path, headers=headers)
    assert response.status_code == 200, response.text
    profiles = response.json() if path.endswith("/users") else [response.json()]
    doctor = next(profile for profile in profiles if profile["id"] == fixture["doctor_id"])
    assert all(doctor[field] == "" for field in response_fields)
    assert doctor["roles"] == ["DOCTOR"]
    with Session(fixture["engine"]) as db:
        doctor_row = db.get(UserModel, fixture["doctor_id"])
        assert all(getattr(doctor_row, field) is None for field in db_fields)


def test_configured_admin_bootstrap_sets_only_both_global_roles(tmp_path):
    engine = _engine_moi(tmp_path)
    try:
        user_roles = importlib.import_module("backend.services.user_roles")
        bootstrap = getattr(user_roles, "bootstrap_configured_admin")
        with Session(engine) as db:
            admin = bootstrap(db, "dungxoan31@gmail.com")
            db.commit()
            admin = bootstrap(db, "DUNGXOAN31@gmail.com")
            db.commit()
            assert admin.email == "dungxoan31@gmail.com"
            assert admin.roles == ["ADMIN", "DOCTOR"]
            assert admin.is_global_admin is True
            assert admin.facility_id is None
            assert "password_hash" not in UserModel.__table__.columns
            assert admin.password_hash is None
            assert db.query(UserRoleGrantModel).filter_by(role="ADMIN").count() == 1
    finally:
        engine.dispose()


def test_bootstrap_refuses_to_demote_another_admin(tmp_path):
    engine = _engine_moi(tmp_path)
    _them_nguoi_dung(
        engine,
        ma_nguoi_dung="legacy-admin",
        username="legacy-admin",
        email="legacy-admin@example.test",
        roles=["ADMIN"],
        quan_tri_vien_toan_cuc=True,
    )
    try:
        user_roles = importlib.import_module("backend.services.user_roles")
        bootstrap = getattr(user_roles, "bootstrap_configured_admin")
        with Session(engine) as db:
            with pytest.raises(RuntimeError, match="APP_ADMIN_EMAIL"):
                bootstrap(db, "dungxoan31@gmail.com")
        with Session(engine) as db:
            assert db.query(UserModel).count() == 1
            assert db.query(UserRoleGrantModel).filter_by(role="ADMIN").count() == 1
    finally:
        engine.dispose()


def test_bootstrap_preserves_configured_admin_workplace(tmp_path):
    engine = _engine_moi(tmp_path)
    try:
        bootstrap = importlib.import_module("backend.services.user_roles").bootstrap_configured_admin
        with Session(engine) as db:
            admin = bootstrap(db, "admin@example.test")
            admin.facility_id = "FAC-DEFAULT-TEST"
            db.commit()
            admin = bootstrap(db, "admin@example.test")
            db.commit()
            assert admin.facility_id == "FAC-DEFAULT-TEST"
            assert admin.is_global_admin is True
            assert admin.roles == ["ADMIN", "DOCTOR"]
    finally:
        engine.dispose()


def test_admin_provisioning_requires_unique_email_and_returns_no_password(provisioning_client):
    client = provisioning_client["client"]
    headers = provisioning_client["admin_headers"]
    payload = {
        "email": "new.doctor@example.test",
        "full_name": "New Doctor",
        "department": "Khoa Siêu âm",
        "facility_id": "FAC-DEFAULT-TEST",
    }

    created = client.post("/api/admin/users", headers=headers, json=payload)

    assert created.status_code == 200, created.text
    response = created.json()
    assert response["email"] == payload["email"]
    assert response["user_id"]
    assert not {"password", "temp_password", "must_change_password", "username"}.intersection(response)
    with Session(provisioning_client["engine"]) as db:
        user = db.get(UserModel, response["user_id"])
        assert user.email == payload["email"]
        assert "password_hash" not in UserModel.__table__.columns
        assert user.password_hash is None
        assert user.roles == ["DOCTOR"]

    duplicate = client.post("/api/admin/users", headers=headers, json={**payload, "email": payload["email"].upper()})
    assert duplicate.status_code == 409
    missing_email = client.post("/api/admin/users", headers=headers, json={"full_name": "No email"})
    assert missing_email.status_code == 422


def test_non_admin_cannot_provision_users_or_approve_identity_links(provisioning_client):
    client = provisioning_client["client"]
    headers = provisioning_client["doctor_headers"]
    payload = {
        "email": "unauthorized@example.test",
        "full_name": "Unauthorized",
        "facility_id": "FAC-DEFAULT-TEST",
    }
    create = client.post("/api/admin/users", headers=headers, json=payload)
    approve = client.post(
        "/api/admin/google/links/pending-link/approve",
        headers=headers,
        json={"user_id": provisioning_client["doctor_id"]},
    )
    assert create.status_code == 403
    assert approve.status_code == 403


def test_approval_links_only_the_pending_subject_to_its_existing_user(provisioning_client):
    engine = provisioning_client["engine"]
    client = provisioning_client["client"]
    with Session(engine) as db:
        pending = PendingGoogleIdentityLinkModel(
            user_id=provisioning_client["doctor_id"],
            google_subject="approved-google-subject",
            email="doctor@example.test",
            status="PENDING",
        )
        db.add(pending)
        db.commit()
        pending_id = pending.id

    reassign = client.post(
        f"/api/admin/google/links/{pending_id}/approve",
        headers=provisioning_client["admin_headers"],
        json={"user_id": "another-preprovisioned-user"},
    )
    assert reassign.status_code == 409
    with Session(engine) as db:
        assert db.get(UserModel, provisioning_client["doctor_id"]).google_subject is None

    response = client.post(
        f"/api/admin/google/links/{pending_id}/approve",
        headers=provisioning_client["admin_headers"],
        json={"user_id": provisioning_client["doctor_id"]},
    )

    assert response.status_code == 200, response.text
    with Session(engine) as db:
        doctor = db.get(UserModel, provisioning_client["doctor_id"])
        approved = db.get(PendingGoogleIdentityLinkModel, pending_id)
        assert doctor.google_subject == "approved-google-subject"
        assert doctor.roles == ["DOCTOR"]
        assert doctor.facility_id == "FAC-DEFAULT-TEST"
        assert approved.status == "APPROVED"
        assert approved.reviewed_by_user_id == provisioning_client["admin_id"]
        assert db.query(AuditLogModel).filter_by(action_type="GOOGLE_IDENTITY_LINK_APPROVE").count() == 1


@pytest.mark.parametrize("subject_conflict", [False, True])
def test_unprovisioned_request_is_provisioned_and_approved_in_one_transaction(provisioning_client, subject_conflict):
    client = provisioning_client["client"]
    engine = provisioning_client["engine"]
    user_id = "waiting-doctor"
    email = "waiting@example.test"
    subject = "waiting-google-subject"
    with Session(engine) as db:
        db.add(UserModel(id=user_id, email=email, full_name="Chưa có họ tên", is_active=False, facility_id=None))
        db.flush()
        pending = PendingGoogleIdentityLinkModel(
            user_id=user_id, google_subject=subject, email=email, status="UNPROVISIONED",
        )
        db.add(pending)
        if subject_conflict:
            db.get(UserModel, provisioning_client["doctor_id"]).google_subject = subject
        db.commit()
        pending_id = pending.id

    response = client.post("/api/admin/users", headers=provisioning_client["admin_headers"], json={
        "email": email,
        "full_name": "New Doctor",
        "department": "Khoa Siêu âm",
        "facility_id": "FAC-DEFAULT-TEST",
        "pending_google_link_id": pending_id,
    })

    assert response.status_code == (409 if subject_conflict else 200), response.text
    with Session(engine) as db:
        user = db.get(UserModel, user_id)
        pending = db.get(PendingGoogleIdentityLinkModel, pending_id)
        if subject_conflict:
            assert pending.status == "UNPROVISIONED"
            assert not user.is_active and not user.roles and user.facility_id is None
            assert user.full_name == "Chưa có họ tên"
            assert user.google_subject is None
        else:
            assert pending.status == "APPROVED"
            assert pending.reviewed_by_user_id == provisioning_client["admin_id"]
            assert user.is_active and user.email_verified and user.roles == ["DOCTOR"]
            assert user.full_name == "New Doctor"
            assert user.google_subject == subject
        approval_logs = db.query(AuditLogModel).filter_by(action_type="GOOGLE_IDENTITY_LINK_APPROVE").count()
        provisioning_logs = db.query(AuditLogModel).filter_by(action_type="ADMIN_USER_CREATE").count()
        assert approval_logs == provisioning_logs == (0 if subject_conflict else 1)
