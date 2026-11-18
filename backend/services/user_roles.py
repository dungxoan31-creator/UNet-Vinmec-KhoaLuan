"""Role membership and safe migration helpers for local application users."""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy import func, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.db.database import UserModel, UserRoleGrantModel

DANH_SACH_VAI_TRO_CHUAN_TAC = frozenset({"ADMIN", "DOCTOR"})


@dataclass(frozen=True)
class BaoCaoChuyenDoiVaiTro:
    unmapped_users: tuple[str, ...]


RoleMigrationReport = BaoCaoChuyenDoiVaiTro


def khoi_tao_quan_tri_vien_cau_hinh(db: Session, admin_email: str, full_name: str = "Quản trị viên") -> UserModel:
    """Create or reconcile the one explicitly configured global ADMIN+DOCTOR user."""
    email = (admin_email or "").strip().casefold()
    if email.count("@") != 1 or not all(email.split("@", 1)):
        raise RuntimeError("APP_ADMIN_EMAIL must contain the email address of the single configured administrator.")

    dialect_name = db.get_bind().dialect.name
    if dialect_name == "sqlite":
        db.connection().exec_driver_sql("BEGIN IMMEDIATE")
    elif dialect_name == "postgresql":
        db.execute(text("SELECT pg_advisory_xact_lock(731904261)"))

    matches = db.query(UserModel).filter(func.lower(UserModel.email) == email).all()
    if len(matches) > 1:
        raise RuntimeError("Duplicate account emails prevent APP_ADMIN_EMAIL bootstrap; resolve them manually.")
    nguoi_dung = matches[0] if matches else None

    admins = (
        db.query(UserModel)
        .join(UserRoleGrantModel, UserRoleGrantModel.user_id == UserModel.id)
        .filter(UserRoleGrantModel.role == "ADMIN")
        .all()
    )
    conflicting = [candidate for candidate in admins if nguoi_dung is None or candidate.id != nguoi_dung.id]
    if conflicting:
        raise RuntimeError(
            "An existing ADMIN account does not match APP_ADMIN_EMAIL; resolve or explicitly migrate the "
            "existing administrator before startup. No account was demoted."
        )

    if nguoi_dung is None:
        nguoi_dung = UserModel(
            id=str(uuid.uuid4()),
            username=f"admin-{uuid.uuid4().hex[:12]}",
            email=email,
            email_verified=False,
            full_name=(full_name or "Quản trị viên").strip() or "Quản trị viên",
            role="ADMIN",
            facility_id=None,
            is_global_admin=True,
            is_active=True,
            password_hash=None,
        )
        db.add(nguoi_dung)
        db.flush()
    else:
        if not nguoi_dung.is_active:
            raise RuntimeError(
                "The APP_ADMIN_EMAIL account is inactive; reactivate it through an audited operator action."
            )
        if nguoi_dung.role not in DANH_SACH_VAI_TRO_CHUAN_TAC:
            raise RuntimeError(
                "The APP_ADMIN_EMAIL account has a noncanonical legacy role; resolve it manually before startup."
            )
        nguoi_dung.email = email
        nguoi_dung.role = "ADMIN"
        nguoi_dung.is_global_admin = True
        if not nguoi_dung.full_name.strip():
            nguoi_dung.full_name = (full_name or "Quản trị viên").strip() or "Quản trị viên"

    existing_roles = set(danh_sach_vai_tro_cho(nguoi_dung))
    for vai_tro in ("ADMIN", "DOCTOR"):
        if vai_tro not in existing_roles:
            db.add(UserRoleGrantModel(user_id=nguoi_dung.id, role=vai_tro))
    db.flush()
    return nguoi_dung


# Backward compatibility alias
bootstrap_configured_admin = khoi_tao_quan_tri_vien_cau_hinh


def danh_sach_vai_tro_cho(user: UserModel) -> tuple[str, ...]:
    """Return the user's persisted canonical grants in a stable order."""
    grants = getattr(user, "role_grants", None)
    if grants:
        return tuple(sorted({grant.role for grant in grants if grant.role in DANH_SACH_VAI_TRO_CHUAN_TAC}))
    legacy_role = getattr(user, "role", None)
    if legacy_role in DANH_SACH_VAI_TRO_CHUAN_TAC:
        return (legacy_role,)
    return ()


# Backward compatibility alias
roles_for = danh_sach_vai_tro_cho


def co_vai_tro(user: UserModel, role: str) -> bool:
    """Check a role grant without treating a display alias as authority."""
    return role in DANH_SACH_VAI_TRO_CHUAN_TAC and role in danh_sach_vai_tro_cho(user)


def chuyen_doi_vai_tro_xac_thuc(bind) -> BaoCaoChuyenDoiVaiTro:
    """Backfill canonical legacy roles atomically and leave all other roles untouched."""
    with Session(bind=bind) as db:
        dialect_name = db.get_bind().dialect.name
        if dialect_name == "sqlite":
            db.connection().exec_driver_sql("BEGIN IMMEDIATE")
        elif dialect_name == "postgresql":
            db.execute(text("SELECT pg_advisory_xact_lock(731904262)"))

        duplicate_subject = (
            db.query(UserModel.google_subject)
            .filter(UserModel.google_subject.isnot(None))
            .group_by(UserModel.google_subject)
            .having(func.count(UserModel.id) > 1)
            .first()
        )
        if duplicate_subject:
            raise RuntimeError("Auth role migration found a duplicate Google subject; resolve it manually.")

        legacy_admin_ids = {user_id for (user_id,) in db.query(UserModel.id).filter(UserModel.role == "ADMIN").all()}
        grant_admin_ids = {
            user_id
            for (user_id,) in db.query(UserRoleGrantModel.user_id).filter(UserRoleGrantModel.role == "ADMIN").all()
        }
        if not grant_admin_ids and len(legacy_admin_ids) > 1:
            raise RuntimeError("Auth role migration found multiple legacy ADMIN users; resolve them manually.")

        unmapped_user_ids: list[str] = []
        danh_sach_nguoi_dung = db.query(UserModel).order_by(UserModel.id).all()
        for nguoi_dung in danh_sach_nguoi_dung:
            if nguoi_dung.role not in DANH_SACH_VAI_TRO_CHUAN_TAC:
                if nguoi_dung.role:
                    unmapped_user_ids.append(nguoi_dung.id)
                continue

            existing = (
                db.query(UserRoleGrantModel.id)
                .filter(
                    UserRoleGrantModel.user_id == nguoi_dung.id,
                    UserRoleGrantModel.role == nguoi_dung.role,
                )
                .first()
            )
            if existing is None:
                if nguoi_dung.role == "ADMIN" and grant_admin_ids:
                    continue
                db.add(UserRoleGrantModel(user_id=nguoi_dung.id, role=nguoi_dung.role))
                if nguoi_dung.role == "ADMIN":
                    grant_admin_ids.add(nguoi_dung.id)

        try:
            db.flush()
        except IntegrityError:
            pass
        db.commit()

    return BaoCaoChuyenDoiVaiTro(unmapped_users=tuple(unmapped_user_ids))


# Backward compatibility alias
migrate_auth_roles = chuyen_doi_vai_tro_xac_thuc
