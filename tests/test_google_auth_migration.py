"""Storage and migration contracts for Google-only authentication roles."""

from __future__ import annotations

import importlib
import importlib.util
import uuid

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.db import database


def _auth_api():
    assert hasattr(database, "UserRoleGrantModel"), "role grant storage is not implemented"
    assert importlib.util.find_spec("backend.services.user_roles") is not None, (
        "user role membership service is not implemented"
    )
    return importlib.import_module("backend.services.user_roles")


@pytest.fixture
def auth_engine():
    engine = create_engine("sqlite+pysqlite:///:memory:")
    database.Base.metadata.create_all(engine)
    yield engine
    engine.dispose()


def _user(role: str, *, email: str | None = None, google_subject: str | None = None):
    return database.UserModel(
        id=str(uuid.uuid4()),
        email=email,
        email_verified=bool(email),
        google_subject=google_subject,
        full_name="Test user",
        role=role,
        is_active=True,
    )


# Backfilling user_role_grants from the retired users.role column is part of the 2026-11-24
# schema normalization; see tests/test_schema_normalization_20261124.py.


def test_admin_role_grant_is_unique(auth_engine):
    _auth_api()
    first = _user("DOCTOR")
    second = _user("DOCTOR")
    with Session(auth_engine) as db:
        db.add_all([first, second])
        db.commit()
        db.add(database.UserRoleGrantModel(user_id=first.id, role="ADMIN"))
        db.commit()
        db.add(database.UserRoleGrantModel(user_id=second.id, role="ADMIN"))
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()


def test_google_subject_is_unique(auth_engine):
    _auth_api()
    with Session(auth_engine) as db:
        db.add_all([_user("DOCTOR", google_subject="google-sub-1"), _user("DOCTOR", google_subject="google-sub-1")])
        with pytest.raises(IntegrityError):
            db.commit()


def test_pending_google_link_does_not_store_credential(auth_engine):
    _auth_api()
    link_model = database.PendingGoogleIdentityLinkModel
    assert "credential" not in link_model.__table__.columns
    assert "id_token" not in link_model.__table__.columns
    with Session(auth_engine) as db:
        user = _user("DOCTOR", email="doctor@example.org")
        db.add(user)
        db.flush()
        link = link_model(user_id=user.id, google_subject="google-pending-1", email=user.email)
        db.add(link)
        db.commit()
        stored_columns = {
            row[1] for row in db.execute(text("PRAGMA table_info(yeu_cau_lien_ket_google)")).all()
        }
        assert link.google_subject == "google-pending-1"
        assert link.email == user.email
        assert {"nguoi_dung_id", "dinh_danh_google_subject", "email", "trang_thai"} <= stored_columns
