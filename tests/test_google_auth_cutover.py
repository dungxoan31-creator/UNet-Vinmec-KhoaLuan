"""Read-only Google auth cutover preflight and explicit hash retirement."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from backend.db.database import Base, FacilityModel, UserModel, UserRoleGrantModel

ROOT = Path(__file__).resolve().parents[1]
PREFLIGHT = ROOT / "scripts" / "preflight_google_auth.py"
RETIRE = ROOT / "scripts" / "retire_password_hashes.py"
ADMIN_EMAIL = "cutover.admin@gmail.com"


def _create_database(tmp_path: Path) -> Path:
    path = tmp_path / "google-cutover.sqlite3"
    engine = create_engine(f"sqlite:///{path}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add(FacilityModel(id="facility-test", facility_code="TEST", name="Test facility"))
        db.commit()
    engine.dispose()
    return path


def _add_user(
    db: Session,
    *,
    user_id: str,
    username: str,
    email: str | None,
    role: str,
    grants: tuple[str, ...],
    google_subject: str | None,
    email_verified: bool = True,
    active: bool = True,
    password_hash: str | None = "legacy-hash",
    global_admin: bool = False,
) -> None:
    db.add(
        UserModel(
            id=user_id,
            username=username,
            email=email,
            email_verified=email_verified,
            google_subject=google_subject,
            full_name=username,
            role=role,
            is_active=active,
            is_global_admin=global_admin,
            facility_id=None if global_admin else "facility-test",
            password_hash=password_hash,
        )
    )
    db.flush()
    db.add_all(UserRoleGrantModel(user_id=user_id, role=grant) for grant in grants)


def _seed_valid_accounts(path: Path, *, doctor_linked: bool = True) -> None:
    engine = create_engine(f"sqlite:///{path}", connect_args={"check_same_thread": False})
    with Session(engine) as db:
        _add_user(
            db,
            user_id="configured-admin",
            username="admin",
            email=ADMIN_EMAIL,
            role="ADMIN",
            grants=("ADMIN", "DOCTOR"),
            google_subject="google-admin-subject",
            password_hash="admin-legacy-hash",
            global_admin=True,
        )
        _add_user(
            db,
            user_id="provisioned-doctor",
            username="doctor",
            email="doctor@gmail.com",
            role="DOCTOR",
            grants=("DOCTOR",),
            google_subject="google-doctor-subject" if doctor_linked else None,
            password_hash="doctor-legacy-hash",
        )
        db.commit()
    engine.dispose()


def _run_script(script: Path, db_path: Path, *args: str) -> tuple[subprocess.CompletedProcess[str], dict]:
    assert script.is_file(), f"cutover command is missing: {script.name}"
    result = subprocess.run(
        [
            sys.executable,
            str(script),
            "--db",
            str(db_path),
            "--admin-email",
            ADMIN_EMAIL,
            *args,
        ],
        cwd=ROOT,
        env={**os.environ, "APP_ADMIN_EMAIL": ADMIN_EMAIL},
        capture_output=True,
        text=True,
        check=False,
    )
    try:
        payload = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise AssertionError(
            f"{script.name} must emit a JSON report; stdout={result.stdout!r}, stderr={result.stderr!r}"
        ) from exc
    return result, payload


def _hashes(path: Path) -> dict[str, str | None]:
    engine = create_engine(f"sqlite:///{path}", connect_args={"check_same_thread": False})
    with Session(engine) as db:
        values = {user.id: user.password_hash for user in db.query(UserModel).order_by(UserModel.id)}
    engine.dispose()
    return values


def test_preflight_is_read_only_and_masks_email_addresses(tmp_path):
    db_path = _create_database(tmp_path)
    _seed_valid_accounts(db_path)
    before = hashlib.sha256(db_path.read_bytes()).hexdigest()

    result, report = _run_script(PREFLIGHT, db_path)

    assert result.returncode == 0, result.stderr
    assert report["status"] == "READY"
    assert report["admin_email_masked"] != ADMIN_EMAIL
    assert ADMIN_EMAIL not in result.stdout
    assert "google-admin-subject" not in result.stdout
    assert hashlib.sha256(db_path.read_bytes()).hexdigest() == before


def test_preflight_reports_ambiguous_accounts_roles_and_domains(tmp_path):
    db_path = _create_database(tmp_path)
    engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
    with engine.begin() as connection:
        connection.exec_driver_sql("DROP INDEX uq_users_email_lower")
        connection.exec_driver_sql("DROP INDEX uq_user_role_grants_admin")
    with Session(engine) as db:
        _add_user(
            db,
            user_id="configured-admin",
            username="admin",
            email=ADMIN_EMAIL,
            role="ADMIN",
            grants=("ADMIN", "DOCTOR"),
            google_subject="google-admin-subject",
            global_admin=True,
        )
        _add_user(
            db,
            user_id="missing-account",
            username="legacy-user",
            email=None,
            role="TECHNICIAN",
            grants=(),
            google_subject=None,
            email_verified=False,
        )
        _add_user(
            db,
            user_id="workspace-doctor",
            username="workspace-doctor",
            email="doctor@vinmec.example",
            role="DOCTOR",
            grants=("DOCTOR",),
            google_subject="subject-never-print-this",
        )
        _add_user(
            db,
            user_id="duplicate-email-doctor",
            username="duplicate-doctor",
            email="DOCTOR@VINMEC.EXAMPLE",
            role="DOCTOR",
            grants=("DOCTOR",),
            google_subject="another-google-subject",
        )
        _add_user(
            db,
            user_id="second-admin",
            username="second-admin",
            email="second-admin@gmail.com",
            role="ADMIN",
            grants=("ADMIN",),
            google_subject="second-admin-subject",
            global_admin=True,
        )
        db.commit()
    engine.dispose()

    result, report = _run_script(PREFLIGHT, db_path)

    assert result.returncode == 1
    codes = {issue["code"] for issue in report["issues"]}
    assert {
        "missing_email",
        "duplicate_email",
        "noncanonical_role",
        "identity_link_required",
        "identity_domain_review_required",
        "conflicting_admin",
    } <= codes
    assert "doctor@vinmec.example" not in result.stdout
    assert "subject-never-print-this" not in result.stdout


def test_hash_retirement_defaults_to_dry_run_without_database_writes(tmp_path):
    db_path = _create_database(tmp_path)
    _seed_valid_accounts(db_path)
    before = _hashes(db_path)

    result, report = _run_script(RETIRE, db_path)

    assert result.returncode == 0, result.stderr
    assert report["mode"] == "dry_run"
    assert report["hashes_to_retire"] == 2
    assert _hashes(db_path) == before


def test_apply_clears_only_hashes_for_verified_google_linked_accounts(tmp_path):
    db_path = _create_database(tmp_path)
    _seed_valid_accounts(db_path)
    engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
    with Session(engine) as db:
        _add_user(
            db,
            user_id="inactive-unlinked",
            username="inactive-unlinked",
            email="inactive@gmail.com",
            role="DOCTOR",
            grants=("DOCTOR",),
            google_subject=None,
            email_verified=False,
            active=False,
            password_hash="inactive-legacy-hash",
        )
        db.commit()
    engine.dispose()

    result, report = _run_script(RETIRE, db_path, "--apply")

    assert result.returncode == 0, result.stderr
    assert report["mode"] == "apply"
    assert report["hashes_cleared"] == 2
    assert _hashes(db_path) == {
        "configured-admin": None,
        "inactive-unlinked": "inactive-legacy-hash",
        "provisioned-doctor": None,
    }


def test_apply_aborts_atomically_when_an_active_account_needs_linking(tmp_path):
    db_path = _create_database(tmp_path)
    _seed_valid_accounts(db_path, doctor_linked=False)
    before = _hashes(db_path)

    result, report = _run_script(RETIRE, db_path, "--apply")

    assert result.returncode == 1
    assert report["status"] == "BLOCKED"
    assert "identity_link_required" in {issue["code"] for issue in report["issues"]}
    assert _hashes(db_path) == before


def test_apply_aborts_atomically_when_admin_invariant_is_conflicted(tmp_path):
    db_path = _create_database(tmp_path)
    engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
    with engine.begin() as connection:
        connection.exec_driver_sql("DROP INDEX uq_user_role_grants_admin")
    with Session(engine) as db:
        _add_user(
            db,
            user_id="configured-admin",
            username="admin",
            email=ADMIN_EMAIL,
            role="ADMIN",
            grants=("ADMIN", "DOCTOR"),
            google_subject="google-admin-subject",
            global_admin=True,
            password_hash="admin-legacy-hash",
        )
        _add_user(
            db,
            user_id="second-admin",
            username="second-admin",
            email="second-admin@gmail.com",
            role="ADMIN",
            grants=(),
            google_subject="second-admin-subject",
            global_admin=True,
            password_hash="second-admin-legacy-hash",
        )
        db.commit()
    engine.dispose()
    before = _hashes(db_path)

    result, report = _run_script(RETIRE, db_path, "--apply")

    assert result.returncode == 1
    assert report["status"] == "BLOCKED"
    assert "conflicting_admin" in {issue["code"] for issue in report["issues"]}
    assert _hashes(db_path) == before
