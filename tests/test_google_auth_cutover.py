"""Read-only Google auth cutover preflight and explicit hash retirement."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from backend.db.database import Base, FacilityModel, UserModel, UserRoleGrantModel

ROOT = Path(__file__).resolve().parents[1]
PREFLIGHT = ROOT / "scripts" / "preflight_google_auth.py"
RETIRE = ROOT / "scripts" / "retire_password_hashes.py"
EMAIL_QUAN_TRI_VIEN = "cutover.admin@gmail.com"


def _tao_co_so_du_lieu(tmp_path: Path) -> Path:
    path = tmp_path / "google-cutover.sqlite3"
    engine = create_engine(f"sqlite:///{path}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    with engine.begin() as conn:
        conn.exec_driver_sql("ALTER TABLE nguoi_dung ADD COLUMN username VARCHAR(100)")
        conn.exec_driver_sql("ALTER TABLE nguoi_dung ADD COLUMN password_hash VARCHAR(255)")
    with Session(engine) as db:
        db.add(FacilityModel(id="facility-test", facility_code="TEST", name="Test facility"))
        db.commit()
    engine.dispose()
    return path


def _them_nguoi_dung(
    db: Session,
    *,
    ma_nguoi_dung: str,
    username: str,
    email: str | None,
    role: str,
    grants: tuple[str, ...],
    doi_tuong_google: str | None,
    email_da_xac_minh: bool = True,
    active: bool = True,
    password_hash: str | None = "legacy-hash",
    quan_tri_vien_toan_cuc: bool = False,
) -> None:
    db.add(
        UserModel(
            id=ma_nguoi_dung,
            email=email,
            email_verified=email_da_xac_minh,
            google_subject=doi_tuong_google,
            full_name=username,
            role=role if role in {"ADMIN", "DOCTOR"} else None,
            is_active=active,
            is_global_admin=quan_tri_vien_toan_cuc,
            facility_id=None if quan_tri_vien_toan_cuc else "facility-test",
        )
    )
    db.flush()
    db.execute(
        text("UPDATE nguoi_dung SET username = :username, password_hash = :password_hash WHERE nguoi_dung_id = :id"),
        {"id": ma_nguoi_dung, "username": username, "password_hash": password_hash},
    )
    db.add_all(UserRoleGrantModel(user_id=ma_nguoi_dung, role=grant) for grant in grants)


def _seed_valid_accounts(path: Path, *, doctor_linked: bool = True) -> None:
    engine = create_engine(f"sqlite:///{path}", connect_args={"check_same_thread": False})
    with Session(engine) as db:
        _them_nguoi_dung(
            db,
            ma_nguoi_dung="configured-admin",
            username="admin",
            email=EMAIL_QUAN_TRI_VIEN,
            role="ADMIN",
            grants=("ADMIN", "DOCTOR"),
            doi_tuong_google="google-admin-subject",
            password_hash="admin-legacy-hash",
            quan_tri_vien_toan_cuc=True,
        )
        _them_nguoi_dung(
            db,
            ma_nguoi_dung="provisioned-doctor",
            username="doctor",
            email="doctor@gmail.com",
            role="DOCTOR",
            grants=("DOCTOR",),
            doi_tuong_google="google-doctor-subject" if doctor_linked else None,
            password_hash="doctor-legacy-hash",
        )
        db.commit()
    engine.dispose()


def _chay_kich_ban(script: Path, duong_dan_db: Path, *args: str) -> tuple[subprocess.CompletedProcess[str], dict]:
    assert script.is_file(), f"cutover command is missing: {script.name}"
    result = subprocess.run(
        [
            sys.executable,
            str(script),
            "--db",
            str(duong_dan_db),
            "--admin-email",
            EMAIL_QUAN_TRI_VIEN,
            *args,
        ],
        cwd=ROOT,
        env={**os.environ, "APP_ADMIN_EMAIL": EMAIL_QUAN_TRI_VIEN},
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
    with engine.connect() as conn:
        values = {
            row[0]: row[1]
            for row in conn.execute(text("SELECT nguoi_dung_id, password_hash FROM nguoi_dung ORDER BY nguoi_dung_id"))
        }
    engine.dispose()
    return values


def test_preflight_is_read_only_and_masks_email_addresses(tmp_path):
    db_path = _tao_co_so_du_lieu(tmp_path)
    _seed_valid_accounts(db_path)
    before = hashlib.sha256(db_path.read_bytes()).hexdigest()

    result, report = _chay_kich_ban(PREFLIGHT, db_path)

    assert result.returncode == 0, result.stderr
    assert report["status"] == "READY"
    assert report["admin_email_masked"] != EMAIL_QUAN_TRI_VIEN
    assert EMAIL_QUAN_TRI_VIEN not in result.stdout
    assert "google-admin-subject" not in result.stdout
    assert hashlib.sha256(db_path.read_bytes()).hexdigest() == before


def test_preflight_reports_ambiguous_accounts_roles_and_domains(tmp_path):
    db_path = _tao_co_so_du_lieu(tmp_path)
    engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
    with engine.begin() as connection:
        connection.exec_driver_sql("DROP INDEX uq_nguoi_dung_email_thuong")
        connection.exec_driver_sql("DROP INDEX uq_phan_quyen_nguoi_dung_admin")
    with Session(engine) as db:
        _them_nguoi_dung(
            db,
            ma_nguoi_dung="configured-admin",
            username="admin",
            email=EMAIL_QUAN_TRI_VIEN,
            role="ADMIN",
            grants=("ADMIN", "DOCTOR"),
            doi_tuong_google="google-admin-subject",
            quan_tri_vien_toan_cuc=True,
        )
        _them_nguoi_dung(
            db,
            ma_nguoi_dung="missing-account",
            username="legacy-user",
            email=None,
            role="TECHNICIAN",
            grants=(),
            doi_tuong_google=None,
            email_da_xac_minh=False,
        )
        _them_nguoi_dung(
            db,
            ma_nguoi_dung="workspace-doctor",
            username="workspace-doctor",
            email="doctor@vinmec.example",
            role="DOCTOR",
            grants=("DOCTOR",),
            doi_tuong_google="subject-never-print-this",
        )
        _them_nguoi_dung(
            db,
            ma_nguoi_dung="duplicate-email-doctor",
            username="duplicate-doctor",
            email="DOCTOR@VINMEC.EXAMPLE",
            role="DOCTOR",
            grants=("DOCTOR",),
            doi_tuong_google="another-google-subject",
        )
        _them_nguoi_dung(
            db,
            ma_nguoi_dung="second-admin",
            username="second-admin",
            email="second-admin@gmail.com",
            role="ADMIN",
            grants=("ADMIN",),
            doi_tuong_google="second-admin-subject",
            quan_tri_vien_toan_cuc=True,
        )
        db.commit()
    engine.dispose()

    result, report = _chay_kich_ban(PREFLIGHT, db_path)

    assert result.returncode == 1
    codes = {issue["code"] for issue in report["issues"]}
    assert {
        "missing_email",
        "duplicate_email",
        "missing_login_role_grant",
        "identity_link_required",
        "identity_domain_review_required",
        "conflicting_admin",
    } <= codes
    assert "doctor@vinmec.example" not in result.stdout
    assert "subject-never-print-this" not in result.stdout


def test_hash_retirement_defaults_to_dry_run_without_database_writes(tmp_path):
    db_path = _tao_co_so_du_lieu(tmp_path)
    _seed_valid_accounts(db_path)
    before = _hashes(db_path)

    result, report = _chay_kich_ban(RETIRE, db_path)

    assert result.returncode == 0, result.stderr
    assert report["mode"] == "dry_run"
    assert report["hashes_to_retire"] == 2
    assert _hashes(db_path) == before


def test_apply_clears_only_hashes_for_verified_google_linked_accounts(tmp_path):
    db_path = _tao_co_so_du_lieu(tmp_path)
    _seed_valid_accounts(db_path)
    engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
    with Session(engine) as db:
        _them_nguoi_dung(
            db,
            ma_nguoi_dung="inactive-unlinked",
            username="inactive-unlinked",
            email="inactive@gmail.com",
            role="DOCTOR",
            grants=("DOCTOR",),
            doi_tuong_google=None,
            email_da_xac_minh=False,
            active=False,
            password_hash="inactive-legacy-hash",
        )
        db.commit()
    engine.dispose()

    result, report = _chay_kich_ban(RETIRE, db_path, "--apply")

    assert result.returncode == 0, result.stderr
    assert report["mode"] == "apply"
    assert report["hashes_cleared"] == 2
    assert _hashes(db_path) == {
        "configured-admin": None,
        "inactive-unlinked": "inactive-legacy-hash",
        "provisioned-doctor": None,
    }


def test_apply_aborts_atomically_when_an_active_account_needs_linking(tmp_path):
    db_path = _tao_co_so_du_lieu(tmp_path)
    _seed_valid_accounts(db_path, doctor_linked=False)
    before = _hashes(db_path)

    result, report = _chay_kich_ban(RETIRE, db_path, "--apply")

    assert result.returncode == 1
    assert report["status"] == "BLOCKED"
    assert "identity_link_required" in {issue["code"] for issue in report["issues"]}
    assert _hashes(db_path) == before


def test_apply_aborts_atomically_when_admin_invariant_is_conflicted(tmp_path):
    db_path = _tao_co_so_du_lieu(tmp_path)
    engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
    with engine.begin() as connection:
        connection.exec_driver_sql("DROP INDEX uq_phan_quyen_nguoi_dung_admin")
    with Session(engine) as db:
        _them_nguoi_dung(
            db,
            ma_nguoi_dung="configured-admin",
            username="admin",
            email=EMAIL_QUAN_TRI_VIEN,
            role="ADMIN",
            grants=("ADMIN", "DOCTOR"),
            doi_tuong_google="google-admin-subject",
            quan_tri_vien_toan_cuc=True,
            password_hash="admin-legacy-hash",
        )
        _them_nguoi_dung(
            db,
            ma_nguoi_dung="second-admin",
            username="second-admin",
            email="second-admin@gmail.com",
            role="ADMIN",
            grants=(),
            doi_tuong_google="second-admin-subject",
            quan_tri_vien_toan_cuc=True,
            password_hash="second-admin-legacy-hash",
        )
        db.commit()
    engine.dispose()
    before = _hashes(db_path)

    result, report = _chay_kich_ban(RETIRE, db_path, "--apply")

    assert result.returncode == 1
    assert report["status"] == "BLOCKED"
    assert "conflicting_admin" in {issue["code"] for issue in report["issues"]}
    assert _hashes(db_path) == before
