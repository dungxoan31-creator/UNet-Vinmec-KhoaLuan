"""Shared, privacy-preserving database checks for Google auth cutover commands."""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

from sqlalchemy import bindparam, create_engine, inspect, text
from sqlalchemy.engine import URL, Engine, make_url
from sqlalchemy.pool import NullPool

GOC_DU_AN = Path(__file__).resolve().parents[1]
EMAIL_QUAN_TRI_VIEN_MAC_DINH = "dungxoan31@gmail.com"
DANH_SACH_VAI_TRO_CHUAN_TAC = {"ADMIN", "DOCTOR"}
DANH_SACH_COT_NGUOI_DUNG_BAT_BUOC = {
    "id",
    "email",
    "email_verified",
    "google_subject",
    "role",
    "is_global_admin",
    "facility_id",
    "is_active",
    "password_hash",
}


def configured_admin_email(value: str | None) -> str:
    email = (value or EMAIL_QUAN_TRI_VIEN_MAC_DINH).strip().casefold()
    if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
        raise ValueError("invalid_admin_email")
    return email


def masked_email(email: str | None) -> str:
    if not email or "@" not in email:
        return "(missing)"
    local, domain = email.split("@", 1)
    labels = domain.split(".")
    if len(labels) > 1:
        masked_domain = ".".join(f"{label[:1]}***" for label in labels[:-1]) + f".{labels[-1]}"
    else:
        masked_domain = f"{domain[:1]}***"
    return f"{local[:1]}***@{masked_domain}"


def muc_tieu_co_so_du_lieu(explicit: str | None) -> str | URL:
    target = explicit or os.environ.get("DATABASE_URL") or os.environ.get("APP_DB_PATH")
    if not target:
        target = str(GOC_DU_AN / "data" / "demo_workspace" / "ovarian_ai.db")
    if target.startswith(("postgres://", "postgresql://")):
        prefix = "postgresql+psycopg://"
        target = prefix + target.split("://", 1)[1]
    if "://" in target:
        url = make_url(target)
        if url.drivername == "postgresql":
            url = url.set(drivername="postgresql+psycopg")
        return url
    path = Path(target).expanduser()
    if not path.is_absolute():
        path = GOC_DU_AN / path
    return URL.create("sqlite", database=str(path.resolve()))


def tao_engine_co_so_du_lieu(target: str | None, *, read_only: bool) -> Engine:
    url = muc_tieu_co_so_du_lieu(target)
    connect_args: dict[str, Any] = {"timeout": 15}
    if url.get_backend_name() == "sqlite":
        if read_only:
            database = url.database
            if not database:
                raise ValueError("sqlite_database_path_required")
            if not database.startswith("file:"):
                if re.match(r"^/[A-Za-z]:[/\\]", database):
                    database = database[1:]
                database = f"file:{Path(database).expanduser().resolve().as_posix()}"
            query = dict(url.query)
            query.update({"mode": "ro", "uri": "true"})
            url = url.set(database=database, query=query)
            connect_args["uri"] = True
        else:
            connect_args["timeout"] = 30
    return create_engine(url, connect_args=connect_args, poolclass=NullPool)


def them_van_de(
    issues: list[dict[str, Any]],
    code: str,
    message: str,
    *,
    ma_nguoi_dung: str | None = None,
    email: str | None = None,
    severity: str = "error",
) -> None:
    issue: dict[str, Any] = {"code": code, "severity": severity, "message": message}
    if ma_nguoi_dung is not None:
        issue["user_id"] = ma_nguoi_dung
    if email is not None:
        issue["email_masked"] = masked_email(email)
    issues.append(issue)


def _is_true(value: Any) -> bool:
    return value is True or value == 1 or str(value).casefold() in {"true", "t", "1", "yes"}


def _email_domain(email: str | None) -> str | None:
    if not email or email.count("@") != 1:
        return None
    return email.rsplit("@", 1)[1].strip().casefold()


def bao_cao_preflight(connection, email_quan_tri_vien: str) -> dict[str, Any]:
    issues: list[dict[str, Any]] = []
    inspector = inspect(connection)
    tables = set(inspector.get_table_names())
    missing_tables = {"users", "user_role_grants"} - tables
    if missing_tables:
        them_van_de(issues, "schema_incomplete", "Required authentication tables are missing.")
        return _report(email_quan_tri_vien, 0, 0, issues)

    user_columns = {column["name"] for column in inspector.get_columns("users")}
    missing_columns = DANH_SACH_COT_NGUOI_DUNG_BAT_BUOC - user_columns
    grant_columns = {column["name"] for column in inspector.get_columns("user_role_grants")}
    if "user_id" not in grant_columns or "role" not in grant_columns:
        them_van_de(issues, "schema_incomplete", "Required role grant columns are missing.")
    if missing_columns:
        them_van_de(issues, "schema_incomplete", "Required authentication account columns are missing.")
    if missing_columns or "user_id" not in grant_columns or "role" not in grant_columns:
        return _report(email_quan_tri_vien, 0, 0, issues)

    users = (
        connection.execute(
            text(
                "SELECT id, email, email_verified, google_subject, role, is_global_admin, "
                "facility_id, is_active, password_hash FROM users ORDER BY id"
            )
        )
        .mappings()
        .all()
    )
    grants: dict[str, set[str]] = {}
    for row in connection.execute(text("SELECT user_id, role FROM user_role_grants")):
        grants.setdefault(str(row.user_id), set()).add(str(row.role))

    by_email: dict[str, list[Any]] = {}
    by_subject: dict[str, list[Any]] = {}
    active_users = []
    admin_grant_users: set[str] = set()
    legacy_admin_users: set[str] = set()
    for user in users:
        user_id = str(user["id"])
        email = (user["email"] or "").strip()
        is_active = _is_true(user["is_active"])
        account_severity = "error" if is_active else "warning"
        if email:
            by_email.setdefault(email.casefold(), []).append(user)
        else:
            them_van_de(
                issues,
                "missing_email",
                "Account has no email address; assign and verify an identity before cutover.",
                ma_nguoi_dung=user_id,
                severity=account_severity,
            )

        if user["google_subject"]:
            by_subject.setdefault(str(user["google_subject"]), []).append(user)
        if is_active:
            active_users.append(user)

        if user["role"] not in DANH_SACH_VAI_TRO_CHUAN_TAC:
            them_van_de(
                issues,
                "noncanonical_role",
                "Account has a legacy or unsupported role that requires manual reconciliation.",
                ma_nguoi_dung=user_id,
                email=email or None,
                severity=account_severity,
            )
        elif user["role"] == "ADMIN":
            legacy_admin_users.add(user_id)
        for role in grants.get(user_id, set()):
            if role not in DANH_SACH_VAI_TRO_CHUAN_TAC:
                them_van_de(
                    issues,
                    "noncanonical_role",
                    "Account has a legacy or unsupported role grant that requires manual reconciliation.",
                    ma_nguoi_dung=user_id,
                    email=email or None,
                    severity=account_severity,
                )
            if role == "ADMIN":
                admin_grant_users.add(user_id)

        user_grants = grants.get(user_id, set())
        if is_active and not (user_grants & DANH_SACH_VAI_TRO_CHUAN_TAC):
            them_van_de(
                issues,
                "missing_login_role_grant",
                "Active account has no supported login role grant.",
                ma_nguoi_dung=user_id,
                email=email or None,
            )
        if user["role"] in DANH_SACH_VAI_TRO_CHUAN_TAC and user["role"] not in user_grants:
            them_van_de(
                issues,
                "role_grant_mismatch",
                "The legacy role column has no matching role grant; reconcile permissions before cutover.",
                ma_nguoi_dung=user_id,
                email=email or None,
            )

        if is_active and (not email or not _is_true(user["email_verified"]) or not user["google_subject"]):
            them_van_de(
                issues,
                "identity_link_required",
                "Active account needs a verified email and linked Google subject before cutover.",
                ma_nguoi_dung=user_id,
                email=email or None,
            )

        domain = _email_domain(email)
        if is_active and domain and domain not in {"gmail.com", "googlemail.com"}:
            them_van_de(
                issues,
                "identity_domain_review_required",
                "Confirm this account belongs to an approved Google Workspace domain before linking; hosted-domain evidence is not stored in the user record.",
                ma_nguoi_dung=user_id,
                email=email,
                severity="warning",
            )

    for entries in by_email.values():
        if len(entries) > 1:
            email = (entries[0]["email"] or "").strip()
            them_van_de(
                issues,
                "duplicate_email",
                f"{len(entries)} accounts share the same email address after case normalization.",
                email=email or None,
            )
    for entries in by_subject.values():
        if len(entries) > 1:
            them_van_de(
                issues,
                "duplicate_google_subject",
                "Multiple accounts share one Google subject; resolve the identity collision manually.",
            )

    configured_admins = by_email.get(email_quan_tri_vien, [])
    configured_admin_ids = {str(user["id"]) for user in configured_admins}
    if len(configured_admins) != 1:
        them_van_de(
            issues,
            "configured_admin_missing" if not configured_admins else "conflicting_admin",
            "The configured admin email must resolve to exactly one account.",
            email=email_quan_tri_vien,
        )
    else:
        admin = configured_admins[0]
        admin_id = str(admin["id"])
        admin_roles = grants.get(admin_id, set())
        if (
            not _is_true(admin["is_active"])
            or not _is_true(admin["email_verified"])
            or not admin["google_subject"]
            or admin["role"] != "ADMIN"
            or not {"ADMIN", "DOCTOR"}.issubset(admin_roles)
            or not _is_true(admin["is_global_admin"])
            or admin["facility_id"] is not None
        ):
            them_van_de(
                issues,
                "configured_admin_invariant_invalid",
                "Configured admin must be active, Google-linked, dual-role, and global across facilities.",
                ma_nguoi_dung=admin_id,
                email=email_quan_tri_vien,
            )

    admin_identity_users = admin_grant_users | legacy_admin_users
    if len(admin_identity_users) != 1 or admin_identity_users != configured_admin_ids:
        them_van_de(
            issues,
            "conflicting_admin",
            "Exactly one ADMIN grant must belong to the configured admin account.",
            email=email_quan_tri_vien,
        )

    return _report(email_quan_tri_vien, len(users), len(active_users), issues)


def _report(
    admin_email: str,
    users_checked: int,
    active_users_checked: int,
    issues: list[dict[str, Any]],
) -> dict[str, Any]:
    blocked = any(issue["severity"] == "error" for issue in issues)
    return {
        "status": "BLOCKED" if blocked else "READY",
        "admin_email_masked": masked_email(admin_email),
        "users_checked": users_checked,
        "active_users_checked": active_users_checked,
        "issues": issues,
    }


def retire_hashes(connection) -> int:
    user_ids = [
        str(row.id)
        for row in connection.execute(
            text(
                "SELECT id FROM users WHERE is_active = :active "
                "AND password_hash IS NOT NULL AND email_verified = :verified "
                "AND google_subject IS NOT NULL AND email IS NOT NULL"
            ),
            {"active": True, "verified": True},
        )
    ]
    if user_ids:
        statement = text("UPDATE users SET password_hash = NULL WHERE id IN :user_ids").bindparams(
            bindparam("user_ids", expanding=True)
        )
        connection.execute(statement, {"user_ids": user_ids})
    return len(user_ids)
