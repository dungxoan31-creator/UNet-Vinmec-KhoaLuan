"""Google callback account-linking and session behavior."""

from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from backend.app.main import app
from backend.db.database import Base, PendingGoogleIdentityLinkModel, UserModel, UserRoleGrantModel, lay_db


@pytest.fixture
def google_auth_client(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_JWT_SECRET", "test-only-long-random-signing-secret-123456")
    monkeypatch.setenv("APP_COOKIE_SECURE", "false")
    from backend.app import config

    monkeypatch.setattr(config, "GOOGLE_CLIENT_ID", "vinmec-test-client-id")
    engine = create_engine(
        f"sqlite:///{tmp_path / 'google-auth.db'}",
        connect_args={"check_same_thread": False, "timeout": 30},
    )
    Base.metadata.create_all(engine)

    def temporary_db():
        with Session(engine) as db:
            yield db

    app.dependency_overrides[lay_db] = temporary_db
    with TestClient(app) as client:
        yield client, engine
    app.dependency_overrides.pop(lay_db, None)
    engine.dispose()


def _install_verified_identity(monkeypatch, *, subject, email, hosted_domain=None):
    from backend.app.routers import auth

    identity = SimpleNamespace(
        subject=subject,
        email=email,
        email_verified=True,
        hosted_domain=hosted_domain,
    )
    monkeypatch.setattr(auth, "xac_minh_token_ma_google", lambda _credential, _client_id: identity, raising=False)


def _post_google_callback(client, *, cookie_token="csrf-token", token_than="csrf-token"):
    client.cookies.set("g_csrf_token", cookie_token)
    return client.post(
        "/api/auth/google/callback",
        data={"credential": "test-provider-credential", "g_csrf_token": token_than},
        follow_redirects=False,
    )


def _them_bac_si(engine, *, ma_nguoi_dung, email, doi_tuong_google=None, active=True):
    with Session(engine) as db:
        user = UserModel(
            id=ma_nguoi_dung,
            username=ma_nguoi_dung,
            email=email,
            email_verified=False,
            google_subject=doi_tuong_google,
            full_name="Pre-provisioned Doctor",
            role="DOCTOR",
            is_active=active,
        )
        db.add(user)
        db.add(UserRoleGrantModel(user_id=ma_nguoi_dung, role="DOCTOR"))
        db.commit()


def _assert_generic_sign_in_failure(response):
    assert response.status_code == 303
    assert response.headers["location"].endswith("/#login?auth_error=signin")
    assert "ova_access_token" not in response.cookies
    assert "ova_csrf_token" not in response.cookies


def test_google_callback_rejects_invalid_csrf_pair(google_auth_client, monkeypatch):
    client, _engine = google_auth_client
    from backend.app.routers import auth

    verifier_called = []
    monkeypatch.setattr(
        auth,
        "xac_minh_token_ma_google",
        lambda *_args: verifier_called.append(True),
        raising=False,
    )

    response = _post_google_callback(client, cookie_token="cookie-token", token_than="different-token")

    _assert_generic_sign_in_failure(response)
    assert verifier_called == []


@pytest.mark.parametrize("account_state", ["unknown", "already_linked_elsewhere", "inactive"])
def test_google_login_never_auto_provisions_or_rebinds_subject(
    google_auth_client, monkeypatch, account_state
):
    client, engine = google_auth_client
    if account_state == "unknown":
        identity = {"subject": "unprovisioned-subject", "email": "new.person@gmail.com"}
    else:
        _them_bac_si(
            engine,
            ma_nguoi_dung=f"{account_state}-user",
            email="doctor@example.org" if account_state == "already_linked_elsewhere" else "doctor@gmail.com",
            doi_tuong_google="old-google-subject" if account_state == "already_linked_elsewhere" else None,
            active=account_state != "inactive",
        )
        identity = {
            "subject": "new-google-subject",
            "email": "doctor@example.org" if account_state == "already_linked_elsewhere" else "doctor@gmail.com",
        }
    _install_verified_identity(monkeypatch, **identity)

    response = _post_google_callback(client)

    _assert_generic_sign_in_failure(response)
    with Session(engine) as db:
        assert db.query(UserModel).count() == (0 if account_state == "unknown" else 1)
        if account_state == "already_linked_elsewhere":
            assert db.get(UserModel, "already_linked_elsewhere-user").google_subject == "old-google-subject"
        if account_state == "inactive":
            assert db.get(UserModel, "inactive-user").google_subject is None


def test_unmanaged_email_creates_pending_request_without_session(google_auth_client, monkeypatch):
    client, engine = google_auth_client
    _them_bac_si(engine, ma_nguoi_dung="yahoo-doctor", email="doctor@yahoo.com")
    _install_verified_identity(
        monkeypatch,
        subject="verified-external-subject",
        email="doctor@yahoo.com",
    )

    response = _post_google_callback(client)

    _assert_generic_sign_in_failure(response)
    with Session(engine) as db:
        pending = db.query(PendingGoogleIdentityLinkModel).one()
        assert pending.user_id == "yahoo-doctor"
        assert pending.google_subject == "verified-external-subject"
        assert pending.email == "doctor@yahoo.com"
        assert pending.status == "PENDING"
        user = db.get(UserModel, "yahoo-doctor")
        assert user.google_subject is None


def test_linked_google_user_receives_existing_session_cookie(google_auth_client, monkeypatch):
    client, engine = google_auth_client
    _them_bac_si(
        engine,
        ma_nguoi_dung="linked-doctor",
        email="doctor@gmail.com",
        doi_tuong_google="stable-google-subject",
    )
    _install_verified_identity(
        monkeypatch,
        subject="stable-google-subject",
        email="doctor@gmail.com",
    )

    response = _post_google_callback(client)

    assert response.status_code == 303
    assert response.headers["location"].endswith("/")
    access_cookie = response.cookies.get("ova_access_token")
    csrf_cookie = response.cookies.get("ova_csrf_token")
    assert access_cookie
    assert csrf_cookie
    assert "httponly" in response.headers["set-cookie"].lower()
    assert "access_token" not in response.text


def test_google_managed_email_links_to_existing_user_and_issues_session(google_auth_client, monkeypatch):
    client, engine = google_auth_client
    _them_bac_si(engine, ma_nguoi_dung="gmail-doctor", email="Doctor@gmail.com")
    _install_verified_identity(
        monkeypatch,
        subject="new-gmail-subject",
        email="doctor@gmail.com",
    )

    response = _post_google_callback(client)

    assert response.status_code == 303
    assert response.headers["location"].endswith("/")
    assert response.cookies.get("ova_access_token")
    with Session(engine) as db:
        user = db.get(UserModel, "gmail-doctor")
        assert user.google_subject == "new-gmail-subject"
        assert user.email_verified is True
