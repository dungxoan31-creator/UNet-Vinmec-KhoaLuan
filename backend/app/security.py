"""Shared authentication dependencies and token/password primitives for the API."""

import os
import secrets
from datetime import UTC, datetime, timedelta

import jwt
from fastapi import Depends, Header, HTTPException, Request, Response
from sqlalchemy.orm import Session

from backend.db.database import UserModel, lay_db
from backend.services.audit_service import record_clinical_access
from backend.services.user_roles import co_vai_tro, roles_for

JWT_ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 60 * 24
SUPPORTED_LOGIN_ROLES = frozenset({"DOCTOR", "ADMIN"})
TEN_TOKEN_COOKIE_TRUY_CAP = "ova_access_token"
TEN_CSRF_COOKIE = "ova_csrf_token"
TEN_CSRF_HEADER = "X-CSRF-Token"


def _signing_key() -> str:
    key = os.environ.get("APP_JWT_SECRET", "")
    if len(key) < 32:
        try:
            from backend.app.config import DATA_DIR

            secret_file = os.path.join(DATA_DIR, ".app_jwt_secret")
            if os.path.isfile(secret_file):
                with open(secret_file, encoding="ascii") as sf:
                    key = sf.read().strip()
            elif os.environ.get("APP_ENVIRONMENT", "LOCAL") in ("LOCAL", "TEST", "DEV", "DEVELOPMENT"):
                generated = secrets.token_urlsafe(48)
                with open(secret_file, "w", encoding="ascii") as sf:
                    sf.write(generated)
                key = generated
        except Exception:
            pass
    if len(key) < 32:
        raise HTTPException(status_code=503, detail="Configure APP_JWT_SECRET with at least 32 characters.")
    return key


def create_access_token(data: dict, expires_delta: timedelta | None = None) -> str:
    now = datetime.now(UTC)
    payload = {
        "purpose": "access",
        "type": "access",
        **data,
        "exp": now + (expires_delta or timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)),
        "iat": now,
    }
    return jwt.encode(payload, _signing_key(), algorithm=JWT_ALGORITHM)


def is_cookie_session_request(request: Request) -> bool:
    return request.headers.get("x-auth-mode", "").strip().lower() == "cookie"


def _secure_auth_cookies() -> bool:
    configured = os.environ.get("APP_COOKIE_SECURE")
    if configured is not None:
        return configured.strip().lower() in {"1", "true", "yes", "on"}
    environment = os.environ.get("APP_ENVIRONMENT", "LOCAL").strip().upper()
    return environment not in {"LOCAL", "TEST", "DEV", "DEVELOPMENT"}


def set_auth_cookies(response: Response, token_truy_cap: str) -> None:
    """Issue a host-only HttpOnly access cookie and a separate CSRF double-submit token."""
    max_age = ACCESS_TOKEN_EXPIRE_MINUTES * 60
    common = {"max_age": max_age, "path": "/", "secure": _secure_auth_cookies(), "samesite": "strict"}
    response.set_cookie(TEN_TOKEN_COOKIE_TRUY_CAP, token_truy_cap, httponly=True, **common)
    response.set_cookie(TEN_CSRF_COOKIE, secrets.token_urlsafe(32), httponly=False, **common)


def clear_auth_cookies(response: Response) -> None:
    secure = _secure_auth_cookies()
    response.delete_cookie(TEN_TOKEN_COOKIE_TRUY_CAP, path="/", secure=secure, httponly=True, samesite="strict")
    response.delete_cookie(TEN_CSRF_COOKIE, path="/", secure=secure, httponly=False, samesite="strict")


def get_current_user(
    request: Request,
    authorization: str | None = Header(None),
    db: Session = Depends(lay_db),
) -> UserModel:
    if authorization:
        if not authorization.startswith("Bearer "):
            raise HTTPException(status_code=401, detail="Sign in required.", headers={"WWW-Authenticate": "Bearer"})
        access_token = authorization[7:]
    else:
        access_token = request.cookies.get(TEN_TOKEN_COOKIE_TRUY_CAP)
        if not access_token:
            raise HTTPException(status_code=401, detail="Sign in required.", headers={"WWW-Authenticate": "Bearer"})
        if request.method.upper() not in {"GET", "HEAD", "OPTIONS"}:
            csrf_cookie = request.cookies.get(TEN_CSRF_COOKIE)
            csrf_header = request.headers.get(TEN_CSRF_HEADER)
            if (
                not isinstance(csrf_cookie, str)
                or not isinstance(csrf_header, str)
                or not csrf_cookie
                or not secrets.compare_digest(csrf_cookie, csrf_header)
            ):
                raise HTTPException(status_code=403, detail="CSRF validation failed.")
    try:
        payload = jwt.decode(
            access_token,
            _signing_key(),
            algorithms=[JWT_ALGORITHM],
            options={"require": ["exp", "iat", "sub"]},
        )
    except jwt.PyJWTError as exc:
        raise HTTPException(status_code=401, detail="Invalid or expired token.") from exc

    if payload.get("purpose") == "reset_password" or payload.get("type") == "reset":
        raise HTTPException(status_code=401, detail="Invalid token type.")

    ten_dang_nhap = payload.get("sub")
    uid = payload.get("uid")
    token_ver = payload.get("token_version")
    issued_at = payload.get("iat")

    nguoi_dung = db.query(UserModel).filter(UserModel.username == ten_dang_nhap).first() if ten_dang_nhap else None
    if not nguoi_dung or not nguoi_dung.is_active:
        raise HTTPException(status_code=401, detail="Account unavailable.")
    if not roles_for(nguoi_dung):
        raise HTTPException(status_code=403, detail="Vai trò tài khoản không được hỗ trợ.")
    if nguoi_dung.email and not nguoi_dung.email_verified:
        raise HTTPException(status_code=401, detail="Account unavailable.")

    if uid and nguoi_dung.id != uid:
        raise HTTPException(status_code=401, detail="Account identity changed.")
    created_at = getattr(nguoi_dung, "created_at", None)
    if not uid and created_at is not None and issued_at is not None:
        created_ts = (created_at.replace(tzinfo=UTC) if created_at.tzinfo is None else created_at).timestamp()
        if float(issued_at) < (created_ts - 1.0):
            raise HTTPException(status_code=401, detail="Account identity changed.")

    if token_ver is not None and getattr(nguoi_dung, "token_version", None) is not None:
        if token_ver != nguoi_dung.token_version:
            raise HTTPException(status_code=401, detail="Token has been revoked.")
    else:
        revoked_at = getattr(nguoi_dung, "tokens_revoked_at", None)
        if revoked_at is not None and issued_at is not None:
            revoked_ts = (revoked_at.replace(tzinfo=UTC) if revoked_at.tzinfo is None else revoked_at).timestamp()
            if float(issued_at) <= revoked_ts:
                raise HTTPException(status_code=401, detail="Token has been revoked.")

    return nguoi_dung


def require_admin(current_user: UserModel = Depends(get_current_user)) -> UserModel:
    if not co_vai_tro(current_user, "ADMIN"):
        raise HTTPException(status_code=403, detail="Admin role required.")
    if not getattr(current_user, "facility_id", None) and getattr(current_user, "is_global_admin", False) is not True:
        raise HTTPException(status_code=403, detail="Tài khoản quản trị chưa được gán cơ sở.")
    return current_user


def require_clinical(
    current_user: UserModel = Depends(get_current_user),
    request: Request = None,
    db: Session = Depends(lay_db),
) -> UserModel:
    if not co_vai_tro(current_user, "DOCTOR"):
        if request is not None and hasattr(db, "rollback"):
            db.rollback()
            route_template = getattr(request.scope.get("route"), "path", None)
            record_clinical_access(
                db,
                current_user,
                loai_hanh_dong="CLINICAL_API_ACCESS_DENIED",
                ten_thuc_the="route",
                ma_thuc_the="clinical",
                outcome="DENIED",
                route_template=route_template,
            )
        raise HTTPException(
            status_code=403,
            detail="Tài khoản quản trị viên hoặc phi lâm sàng không có quyền truy cập hồ sơ và hình ảnh người bệnh.",
        )
    return current_user


def require_case_reader(
    current_user: UserModel = Depends(get_current_user),
    request: Request = None,
    db: Session = Depends(lay_db),
) -> UserModel:
    """Allow only the canonical clinical role to enter case-read endpoints."""
    if not (co_vai_tro(current_user, "DOCTOR") or co_vai_tro(current_user, "ADMIN")):
        if request is not None and hasattr(db, "rollback"):
            db.rollback()
            route_template = getattr(request.scope.get("route"), "path", None)
            record_clinical_access(
                db,
                current_user,
                loai_hanh_dong="CLINICAL_API_ACCESS_DENIED",
                ten_thuc_the="route",
                ma_thuc_the="clinical",
                outcome="DENIED",
                route_template=route_template,
            )
        raise HTTPException(status_code=403, detail="Không có quyền xem hồ sơ ca bệnh.")
    return current_user


# Backward compatibility aliases
tao_token_truy_cap = create_access_token
la_yeu_cau_phien_cookie = is_cookie_session_request
thiet_lap_cookie_xac_thuc = set_auth_cookies
xoa_cookie_xac_thuc = clear_auth_cookies
lay_nguoi_dung_hien_tai = get_current_user
yeu_cau_quyen_quan_tri = require_admin
yeu_cau_quyen_lam_sang = require_clinical
yeu_cau_quyen_doc_ca = require_case_reader
