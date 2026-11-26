"""Role membership and safe migration helpers for local application users."""

from __future__ import annotations

import uuid

from sqlalchemy import func, text
from sqlalchemy.orm import Session

from backend.db.database import UserModel, UserRoleGrantModel

DANH_SACH_VAI_TRO_CHUAN_TAC = frozenset({"ADMIN", "DOCTOR"})


def khoi_tao_quan_tri_vien_cau_hinh(db: Session, admin_email: str, full_name: str = "Quản trị viên") -> UserModel:
    """Create or reconcile the one explicitly configured global ADMIN+DOCTOR user."""
    email = (admin_email or "").strip().casefold()
    if email.count("@") != 1 or not all(email.split("@", 1)):
        raise RuntimeError("APP_ADMIN_EMAIL must contain the email address of the single configured administrator.")

    dialect_name = db.get_bind().dialect.name
    if dialect_name == "sqlite":
        try:
            db.connection().exec_driver_sql("BEGIN IMMEDIATE")
        except Exception:
            pass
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
            email=email,
            email_verified=False,
            full_name=(full_name or "Quản trị viên").strip() or "Quản trị viên",
            facility_id=None,
            is_active=True,
        )
        db.add(nguoi_dung)
        db.flush()
    else:
        if not nguoi_dung.is_active:
            raise RuntimeError(
                "The APP_ADMIN_EMAIL account is inactive; reactivate it through an audited operator action."
            )
        nguoi_dung.email = email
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
    """Return the user's persisted canonical grants (the only source of authority) in a stable order."""
    granted = user._granted_roles() if isinstance(user, UserModel) else {
        grant.role for grant in (getattr(user, "role_grants", None) or ())
    }
    return tuple(sorted(role for role in granted if role in DANH_SACH_VAI_TRO_CHUAN_TAC))


# Backward compatibility alias
roles_for = danh_sach_vai_tro_cho


def co_vai_tro(user: UserModel, role: str) -> bool:
    """Check a role grant without treating a display alias as authority."""
    return role in DANH_SACH_VAI_TRO_CHUAN_TAC and role in danh_sach_vai_tro_cho(user)
