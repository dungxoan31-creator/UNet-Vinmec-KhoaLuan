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
        username=f"user-{uuid.uuid4().hex}",
        email=email,
        email_verified=bool(email),
        google_subject=google_subject,
        full_name="Test user",
        role=role,
        is_active=True,
    )


def test_migration_backfills_canonical_roles_idempotently(auth_engine):
    roles = _auth_api()
    doctor = _user("DOCTOR")
    admin = _user("ADMIN")
    doctor_id, admin_id = doctor.id, admin.id
    with Session(auth_engine) as db:
        db.add_all([doctor, admin])
        db.commit()

    roles.migrate_auth_roles(auth_engine)
    roles.migrate_auth_roles(auth_engine)

    with Session(auth_engine) as db:
        assert roles.roles_for(db.get(database.UserModel, doctor_id)) == ("DOCTOR",)
        assert roles.roles_for(db.get(database.UserModel, admin_id)) == ("ADMIN",)
        assert db.query(database.UserRoleGrantModel).count() == 2


def test_migration_does_not_promote_display_role(auth_engine):
    roles = _auth_api()
    display_role_user = _user("BS")
    display_role_user_id = display_role_user.id
    with Session(auth_engine) as db:
        db.add(display_role_user)
        db.commit()

    report = roles.migrate_auth_roles(auth_engine)

    with Session(auth_engine) as db:
        assert roles.roles_for(db.get(database.UserModel, display_role_user_id)) == ()
        assert report.unmapped_users == (display_role_user_id,)


def test_migration_fails_closed_on_conflicting_identity_data(auth_engine):
    roles = _auth_api()
    first_admin = _user("ADMIN")
    second_admin = _user("ADMIN")
    with Session(auth_engine) as db:
        db.add_all([first_admin, second_admin])
        db.commit()

    with pytest.raises(RuntimeError, match="multiple legacy ADMIN"):
        roles.migrate_auth_roles(auth_engine)

    with Session(auth_engine) as db:
        assert db.query(database.UserRoleGrantModel).count() == 0
        assert db.query(database.UserModel).count() == 2


def test_duplicate_google_subject_aborts_role_migration_atomically(auth_engine):
    roles = _auth_api()
    first = _user("DOCTOR", google_subject="first-sub")
    second = _user("DOCTOR", google_subject="second-sub")
    first_id, second_id = first.id, second.id
    with Session(auth_engine) as db:
        db.add_all([first, second])
        db.commit()

    with auth_engine.begin() as connection:
        connection.execute(text("DROP INDEX uq_users_google_subject"))
        connection.execute(
            text("UPDATE users SET google_subject = 'duplicate-sub' WHERE id IN (:first, :second)"),
            {"first": first_id, "second": second_id},
        )

    with pytest.raises(RuntimeError, match="duplicate Google subject"):
        roles.migrate_auth_roles(auth_engine)

    with Session(auth_engine) as db:
        assert db.query(database.UserRoleGrantModel).count() == 0
        assert db.query(database.UserModel).count() == 2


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
            row[1] for row in db.execute(text("PRAGMA table_info(pending_google_identity_links)")).all()
        }
        assert link.google_subject == "google-pending-1"
        assert link.email == user.email
        assert {"user_id", "google_subject", "email", "status"} <= stored_columns
