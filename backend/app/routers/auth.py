import hashlib
import hmac
import logging
import math
import os
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, Form, HTTPException, Query, Request, Response
from fastapi.responses import RedirectResponse
from sqlalchemy import case, desc, func, or_
from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app import config
from backend.app.security import (
    ACCESS_TOKEN_EXPIRE_MINUTES,
    JWT_ALGORITHM,
    SUPPORTED_LOGIN_ROLES,
    _signing_key,
    clear_auth_cookies,
    create_access_token,
    get_current_user,
    is_cookie_session_request,
    require_admin,
    require_clinical,
    set_auth_cookies,
)
from backend.db.database import (
    AuditLogModel,
    AuthRateLimitModel,
    PendingGoogleIdentityLinkModel,
    UserModel,
    lay_db,
)
from backend.schemas.schemas import (
    TokenResponse,
    UserProfile,
)
from backend.services.facility_service import is_global_admin
from backend.services.google_identity import GoogleIdentityError, xac_minh_token_ma_google
from backend.services.user_roles import roles_for

router = APIRouter(tags=["Authentication & RBAC"])
logger = logging.getLogger(__name__)


def _session_response(
    user: UserModel,
    token: str,
    request: Request,
    response: Response,
    *,
    force_cookie: bool = False,
) -> TokenResponse:
    cookie_mode = force_cookie or is_cookie_session_request(request)
    response.headers["Cache-Control"] = "no-store"
    if cookie_mode:
        set_auth_cookies(response, token)
    return TokenResponse(
        access_token=None if cookie_mode else token,
        token_type="cookie" if cookie_mode else "bearer",
        user=UserProfile.model_validate(user, from_attributes=True),
    )


def _google_sign_in_failure() -> RedirectResponse:
    return RedirectResponse(
        url="/#login?auth_error=signin",
        status_code=303,
        headers={"Cache-Control": "no-store"},
    )


def _is_google_managed_email(email: str, hosted_domain: str | None) -> bool:
    local_domain = email.rsplit("@", 1)[-1].casefold()
    if local_domain in {"gmail.com", "googlemail.com"}:
        return True
    return bool(hosted_domain and hosted_domain.casefold() == local_domain)


@router.get("/api/auth/google/config")
def google_login_config(request: Request):
    callback_uri = config.GOOGLE_CALLBACK_URI or str(request.url_for("google_callback"))
    return {
        "enabled": bool(config.GOOGLE_CLIENT_ID and callback_uri),
        "client_id": config.GOOGLE_CLIENT_ID,
        "callback_uri": callback_uri,
    }


@router.post("/api/auth/google/callback", name="google_callback")
def google_callback(
    request: Request,
    response: Response,
    credential: str | None = Form(None),
    g_csrf_token: str | None = Form(None),
    db: Session = Depends(lay_db),
):
    _reserve_public_auth_attempt(request, db)
    csrf_cookie = request.cookies.get("g_csrf_token", "")
    if (
        not credential
        or not g_csrf_token
        or not csrf_cookie
        or not hmac.compare_digest(g_csrf_token, csrf_cookie)
        or not config.GOOGLE_CLIENT_ID
    ):
        return _google_sign_in_failure()

    try:
        identity = xac_minh_token_ma_google(credential, config.GOOGLE_CLIENT_ID)
    except GoogleIdentityError:
        return _google_sign_in_failure()
    except Exception as exc:
        logger.warning(
            "Google identity verification failed.",
            extra={"google_identity_error_type": type(exc).__name__},
        )
        return _google_sign_in_failure()

    if identity.email_verified is not True or not identity.subject or not identity.email:
        return _google_sign_in_failure()

    try:
        auth_subject_key = _reserve_auth_attempt(identity.email, db, namespace="google")
    except HTTPException:
        raise
    except Exception as exc:
        logger.error(
            "Google authentication rate limiter is unavailable.",
            extra={"google_auth_rate_limit_error_type": type(exc).__name__},
        )
        raise HTTPException(status_code=503, detail="Authentication is temporarily unavailable.") from exc

    nguoi_dung = db.query(UserModel).filter_by(google_subject=identity.subject).first()
    if nguoi_dung is None:
        nguoi_dung = db.query(UserModel).filter(func.lower(UserModel.email) == identity.email.casefold()).first()
        if (
            nguoi_dung is None
            or not nguoi_dung.is_active
            or not any(role in SUPPORTED_LOGIN_ROLES for role in roles_for(nguoi_dung))
            or (nguoi_dung.google_subject and nguoi_dung.google_subject != identity.subject)
        ):
            return _google_sign_in_failure()

        if not _is_google_managed_email(identity.email, identity.hosted_domain):
            existing_pending = (
                db.query(PendingGoogleIdentityLinkModel).filter_by(google_subject=identity.subject).first()
            )
            if existing_pending is None:
                db.add(
                    PendingGoogleIdentityLinkModel(
                        user_id=nguoi_dung.id,
                        google_subject=identity.subject,
                        email=identity.email,
                        status="PENDING",
                    )
                )
                db.commit()
            elif (
                existing_pending.user_id != nguoi_dung.id
                or existing_pending.email.casefold() != identity.email.casefold()
            ):
                return _google_sign_in_failure()
            return _google_sign_in_failure()

        nguoi_dung.google_subject = identity.subject
        nguoi_dung.email_verified = True

    if not nguoi_dung.is_active or not any(role in SUPPORTED_LOGIN_ROLES for role in roles_for(nguoi_dung)):
        return _google_sign_in_failure()

    try:
        db.query(AuthRateLimitModel).filter_by(subject_key=auth_subject_key).delete(synchronize_session=False)
        db.add(
            AuditLogModel(
                entity_name="auth",
                entity_id=nguoi_dung.id,
                action_type="GOOGLE_LOGIN_SUCCESS",
                actor_id=nguoi_dung.username,
                details={"provider": "google", "role_grants": roles_for(nguoi_dung)},
                timestamp=datetime.now(UTC),
            )
        )
        db.commit()
    except IntegrityError:
        db.rollback()
        return _google_sign_in_failure()

    token = create_access_token(
        {
            "sub": nguoi_dung.username,
            "uid": nguoi_dung.id,
            "token_version": getattr(nguoi_dung, "token_version", 1) or 1,
        }
    )
    redirect = RedirectResponse(url="/", status_code=303, headers={"Cache-Control": "no-store"})
    _session_response(nguoi_dung, token, request, redirect, force_cookie=True)
    return redirect


__all__ = [
    "ACCESS_TOKEN_EXPIRE_MINUTES",
    "JWT_ALGORITHM",
    "create_access_token",
    "get_current_user",
    "require_admin",
    "require_clinical",
    "router",
]

_MAX_AUTH_ATTEMPTS = 5
_MAX_PUBLIC_AUTH_ATTEMPTS = 30
_AUTH_WINDOW_SECONDS = 60.0


def _utc_now_naive() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _reserve_auth_attempt(
    username: str,
    db: Session,
    *,
    namespace: str | None = None,
    max_attempts: int = _MAX_AUTH_ATTEMPTS,
) -> str:
    secret = _signing_key().encode("utf-8")
    if namespace is not None:
        secret = hmac.new(secret, f"auth-rate-limit:{namespace}".encode(), hashlib.sha256).digest()
    subject_key = hmac.new(secret, username.encode("utf-8"), hashlib.sha256).hexdigest()
    now = _utc_now_naive()
    expired_before = now - timedelta(seconds=_AUTH_WINDOW_SECONDS)
    dialect_name = db.get_bind().dialect.name
    if dialect_name == "sqlite":
        statement = sqlite_insert(AuthRateLimitModel)
    elif dialect_name == "postgresql":
        statement = postgresql_insert(AuthRateLimitModel)
    else:
        raise HTTPException(
            status_code=503,
            detail="Authentication is temporarily unavailable.",
        )

    ban_ghi = db.get(AuthRateLimitModel, subject_key)
    if ban_ghi is not None and ban_ghi.window_started_at > expired_before and ban_ghi.attempt_count >= max_attempts:
        raise HTTPException(
            status_code=429,
            detail="Quá nhiều yêu cầu. Vui lòng thử lại sau.",
        )

    statement = statement.values(
        subject_key=subject_key,
        window_started_at=now,
        attempt_count=1,
    )
    statement = statement.on_conflict_do_update(
        index_elements=[AuthRateLimitModel.subject_key],
        set_={
            "window_started_at": case(
                (AuthRateLimitModel.window_started_at <= expired_before, now),
                else_=AuthRateLimitModel.window_started_at,
            ),
            "attempt_count": case(
                (AuthRateLimitModel.window_started_at <= expired_before, 1),
                else_=AuthRateLimitModel.attempt_count + 1,
            ),
        },
        where=or_(
            AuthRateLimitModel.window_started_at <= expired_before,
            AuthRateLimitModel.attempt_count < max_attempts,
        ),
    )
    db.query(AuthRateLimitModel).filter(AuthRateLimitModel.window_started_at <= expired_before).delete(
        synchronize_session=False
    )
    result = db.execute(statement)
    if result.rowcount == 0:
        raise HTTPException(
            status_code=429,
            detail="Quá nhiều yêu cầu. Vui lòng thử lại sau.",
        )
    db.commit()

    ban_ghi = db.get(AuthRateLimitModel, subject_key)
    if ban_ghi is None:
        raise HTTPException(status_code=503, detail="Authentication is temporarily unavailable.")
    return subject_key


def _reserve_public_auth_attempt(request: Request, db: Session) -> None:
    """Throttle public auth routes by the socket peer, never by forwarded headers."""
    if os.getenv("APP_AUTH_IP_RATE_LIMIT_ENABLED", "true").strip().lower() in {
        "0",
        "false",
        "no",
        "off",
    }:
        return
    if request.client is None or not request.client.host:
        raise HTTPException(status_code=503, detail="Authentication source is unavailable.")
    try:
        with Session(bind=db.get_bind()) as limiter_db:
            _reserve_auth_attempt(
                request.client.host,
                limiter_db,
                namespace="public-auth-ip",
                max_attempts=_MAX_PUBLIC_AUTH_ATTEMPTS,
            )
    except HTTPException:
        raise
    except Exception as exc:
        logger.error(
            "Public authentication rate limiter is unavailable.",
            extra={"public_auth_rate_limit_storage_error": type(exc).__name__},
        )
        raise HTTPException(
            status_code=503,
            detail="Authentication is temporarily unavailable.",
        ) from exc


@router.get("/api/auth/users")
def get_system_users(
    page: int | None = Query(None, ge=1, le=1_000_000),
    page_size: int = Query(25, ge=1, le=500),
    q: str | None = None,
    department: str | None = None,
    facility_id: str | None = None,
    role: str | None = None,
    status: str | None = None,
    sort_by: str | None = None,
    sort_order: str = "asc",
    current_user: UserModel = Depends(require_admin),
    db: Session = Depends(lay_db),
):
    is_global = is_global_admin(current_user)
    query = db.query(UserModel)
    if not is_global:
        if not current_user.facility_id:
            raise HTTPException(
                status_code=403,
                detail="Cơ sở y tế do quản trị viên gán cho tài khoản. Bạn không thể tự chọn tại đây. Vui lòng liên hệ quản trị viên toàn hệ thống để được gán cơ sở.",
            )
        query = query.filter(UserModel.facility_id == current_user.facility_id, UserModel.is_global_admin.is_(False))

    # Backward compatibility: if no pagination or search/filtering params are provided, return full list
    is_paginated = page is not None or bool(q or department or facility_id or role or status or sort_by)
    if not is_paginated:
        return [UserProfile.model_validate(user, from_attributes=True) for user in query.all()]

    # Filter by search query (name, email, or username)
    if q and q.strip():
        search_fmt = f"%{q.strip()}%"
        query = query.filter(
            or_(
                UserModel.email.ilike(search_fmt),
                UserModel.full_name.ilike(search_fmt),
                UserModel.username.ilike(search_fmt),
            )
        )

    # Filter by department
    if department and department.strip():
        query = query.filter(UserModel.department == department.strip())

    # Filter by facility
    if facility_id and facility_id.strip():
        if is_global:
            query = query.filter(UserModel.facility_id == facility_id.strip())

    # Filter by role
    if role and role.strip():
        query = query.filter(UserModel.role == role.strip())

    # Filter by account status
    if status and status.strip():
        st_norm = status.strip().upper()
        if st_norm in ("ACTIVE", "HOẠT ĐỘNG", "ĐANG HOẠT ĐỘNG"):
            query = query.filter(UserModel.is_active.is_(True), UserModel.email_verified.is_(True))
        elif st_norm in ("LOCKED", "ĐÃ KHÓA"):
            query = query.filter(UserModel.is_active.is_(False))
        elif st_norm in ("INACTIVE", "UNVERIFIED", "CHƯA KÍCH HOẠT", "CHƯA XÁC MINH EMAIL"):
            query = query.filter(UserModel.email_verified.is_(False), UserModel.is_active.is_(True))
        elif st_norm in ("PENDING_GOOGLE", "CHỜ DUYỆT GOOGLE"):
            pending_subq = db.query(PendingGoogleIdentityLinkModel.user_id).filter(
                PendingGoogleIdentityLinkModel.status == "PENDING"
            )
            query = query.filter(UserModel.id.in_(pending_subq))

    # Sort users
    sort_col = UserModel.created_at
    if sort_by == "full_name":
        sort_col = UserModel.full_name
    elif sort_by == "email":
        sort_col = UserModel.email
    elif sort_by == "department":
        sort_col = UserModel.department
    elif sort_by == "facility_id":
        sort_col = UserModel.facility_id
    elif sort_by == "status":
        sort_col = UserModel.is_active
    elif sort_by == "role":
        sort_col = UserModel.role

    if sort_order.lower() == "desc":
        query = query.order_by(desc(sort_col), desc(UserModel.id))
    else:
        query = query.order_by(sort_col.asc(), UserModel.id.asc())

    total = query.count()
    current_page = max(1, page or 1)
    effective_limit = max(1, min(page_size, 500))
    offset = (current_page - 1) * effective_limit
    users_page = query.offset(offset).limit(effective_limit).all()
    total_pages = max(1, math.ceil(total / effective_limit))

    return {
        "items": [UserProfile.model_validate(user, from_attributes=True) for user in users_page],
        "total": total,
        "page": current_page,
        "page_size": effective_limit,
        "total_pages": total_pages,
    }


@router.get("/api/auth/current-user", response_model=UserProfile)
def get_current_user_profile(user: UserModel = Depends(get_current_user)):
    return UserProfile.model_validate(user, from_attributes=True)


@router.post("/api/auth/logout")
def logout(response: Response, user: UserModel = Depends(get_current_user), db: Session = Depends(lay_db)):
    """Invalidate current user session and revoke active tokens."""
    user.tokens_revoked_at = datetime.now(UTC)
    user.token_version = (getattr(user, "token_version", 1) or 1) + 1
    db.commit()
    response.headers["Cache-Control"] = "no-store"
    clear_auth_cookies(response)
    return {"status": "SUCCESS", "message": "Đã đăng xuất và thu hồi phiên làm việc."}


@router.post("/api/auth/refresh")
def refresh_token(request: Request, response: Response, user: UserModel = Depends(get_current_user)):
    """Renew clinical session JWT token."""
    token = create_access_token(
        {
            "sub": user.username,
            "uid": user.id,
            "token_version": getattr(user, "token_version", 1) or 1,
        }
    )
    cookie_mode = is_cookie_session_request(request)
    if cookie_mode:
        response.headers["Cache-Control"] = "no-store"
        set_auth_cookies(response, token)
    return {
        "access_token": None if cookie_mode else token,
        "token_type": "cookie" if cookie_mode else "bearer",
        "expires_in": ACCESS_TOKEN_EXPIRE_MINUTES * 60,
    }


# Backward compatibility aliases
cau_hinh_dang_nhap_google = google_login_config
phan_hoi_xac_thuc_google = google_callback
lay_danh_sach_nguoi_dung_he_thong = get_system_users
lay_ho_so_nguoi_dung_hien_tai = get_current_user_profile
dang_xuat = logout
lam_moi_token = refresh_token
