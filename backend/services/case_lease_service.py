"""Atomic, expiring edit leases for one clinical study at a time."""

import hashlib
import logging
import re
import secrets
import time
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import delete, update
from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from backend.db.database import CaseLeaseModel, StudyModel, UserModel
from backend.services.correction_access import require_case_edit_access, yeu_cau_truy_cap_doc_ca_benh

GIAY_QUYEN_GIU = 45
_DANH_SACH_TRANG_THAI_CUOI_CUNG = {"REVIEWED", "SIGNED_PRELIM", "APPROVED", "LOCKED"}
_NON_REVIEWED_FINAL_STATUSES = _DANH_SACH_TRANG_THAI_CUOI_CUNG - {"REVIEWED"}
logger = logging.getLogger(__name__)


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def bam_token_quyen_giu(token: str) -> str:
    return hashlib.sha256(token.encode("ascii")).hexdigest()


def _phan_hoi_quyen_giu(token: str, expires_at: datetime, ban_sua_doi_ban_xem_xet_ky_vong: int) -> dict:
    return {
        "granted": True,
        "lease_token": token,
        "expires_at": expires_at.replace(tzinfo=UTC).isoformat(),
        "lease_seconds": GIAY_QUYEN_GIU,
        "expected_review_revision": ban_sua_doi_ban_xem_xet_ky_vong,
        "owner_is_self": True,
    }


def _deny(owner_is_self: bool = False) -> dict:
    return {
        "granted": False,
        "lease_token": None,
        "expires_at": None,
        "lease_seconds": GIAY_QUYEN_GIU,
        "owner_is_self": owner_is_self,
    }


def _abort_transaction(db: Session, operation: str):
    """Rollback and close without allowing cleanup failures to replace the operation error."""
    try:
        bind = db.get_bind()
    except Exception:
        bind = None
    rollback_error_type = None
    try:
        db.rollback()
    except Exception as exc:
        rollback_error_type = type(exc).__name__
        logger.critical(
            "Lease transaction rollback failed.",
            extra={
                "lease_rollback_failure": True,
                "lease_operation": operation,
                "rollback_error_type": rollback_error_type,
            },
        )
    try:
        db.close()
    except Exception as exc:
        logger.critical(
            "Lease transaction session close failed.",
            extra={
                "lease_session_close_failure": True,
                "lease_operation": operation,
                "close_error_type": type(exc).__name__,
            },
        )
    return bind, rollback_error_type


def _xac_minh_quyen_giu_dang_hoat_dong(bind, ma_ca_chup, ma_nguoi_dung, tab_id, page_instance_id, token):
    if not token:
        return False
    if bind is None:
        return None
    try:
        with Session(bind=bind) as verify_db:
            lease = (
                verify_db.query(CaseLeaseModel)
                .filter_by(
                    study_id=ma_ca_chup,
                    owner_user_id=ma_nguoi_dung,
                    tab_id=tab_id,
                    page_instance_id=page_instance_id,
                    token_hash=bam_token_quyen_giu(token),
                )
                .first()
            )
            if lease is None or lease.expires_at <= _now():
                return False
            return lease.expires_at
    except Exception:
        return None


def _verify_lease_absent(bind, ma_ca_chup, ma_nguoi_dung, page_instance_id, token):
    if bind is None or not token:
        return None
    try:
        with Session(bind=bind) as verify_db:
            lease = (
                verify_db.query(CaseLeaseModel.study_id)
                .filter_by(
                    study_id=ma_ca_chup,
                    owner_user_id=ma_nguoi_dung,
                    page_instance_id=page_instance_id,
                    token_hash=bam_token_quyen_giu(token),
                )
                .first()
            )
            return lease is None
    except Exception:
        return None


def yeu_cau_quyen_giu_ca_benh_dang_hoat_dong(
    db: Session,
    study_id: str,
    user: UserModel,
    lease_token: str | None,
    page_instance_id: str | None,
    allow_reviewed: bool = False,
    expected_revision: int | None = None,
    advance_revision: bool = False,
) -> None:
    """Validate and transactionally renew the lease before a clinical write."""
    valid_token = (
        isinstance(lease_token, str)
        and 32 <= len(lease_token) <= 256
        and lease_token.isascii()
        and re.fullmatch(r"[A-Za-z0-9_-]+", lease_token) is not None
    )
    valid_page = (
        isinstance(page_instance_id, str)
        and 16 <= len(page_instance_id) <= 128
        and page_instance_id.isascii()
        and re.fullmatch(r"[A-Za-z0-9_-]+", page_instance_id) is not None
    )
    if not valid_token or not valid_page:
        _abort_transaction(db, "validate")
        raise HTTPException(status_code=423, detail="An active case-edit lease is required.")

    study = db.query(StudyModel).filter(StudyModel.id == study_id).first()
    if not study:
        _abort_transaction(db, "validate")
        raise HTTPException(status_code=404, detail="Case not found.")
    require_case_edit_access(db, user, study)
    # Check scope before locking, then revalidate under the same study lock used
    # by reassignment. All clinical writes lock study then lease in that order.
    khoa_ca_benh_de_ghi(db, study_id)
    db.refresh(study)
    require_case_edit_access(db, user, study)
    if advance_revision and expected_revision is None:
        _abort_transaction(db, "revision")
        raise HTTPException(status_code=422, detail="An expected review revision is required.")
    if expected_revision is not None and (study.review_revision or 0) != expected_revision:
        _abort_transaction(db, "revision")
        raise HTTPException(status_code=409, detail="The case changed; refresh it before applying this update.")
    blocked_statuses = _NON_REVIEWED_FINAL_STATUSES if allow_reviewed else _DANH_SACH_TRANG_THAI_CUOI_CUNG
    if (study.report_status or "").upper() in blocked_statuses:
        _abort_transaction(db, "validate")
        raise HTTPException(status_code=409, detail="Finalized cases are read-only.")

    now = _now()
    expires_at = now + timedelta(seconds=GIAY_QUYEN_GIU)
    result = db.execute(
        update(CaseLeaseModel)
        .where(
            CaseLeaseModel.study_id == study_id,
            CaseLeaseModel.owner_user_id == user.id,
            CaseLeaseModel.page_instance_id == page_instance_id,
            CaseLeaseModel.token_hash == bam_token_quyen_giu(lease_token),
            CaseLeaseModel.expires_at > now,
        )
        .values(expires_at=expires_at)
    )
    if result.rowcount != 1:
        _abort_transaction(db, "renew")
        raise HTTPException(status_code=423, detail="An active case-edit lease is required.")
    if advance_revision:
        revision_result = db.execute(
            update(StudyModel)
            .where(StudyModel.id == study_id, StudyModel.review_revision == expected_revision)
            .values(review_revision=expected_revision + 1, updated_at=now)
        )
        if revision_result.rowcount != 1:
            _abort_transaction(db, "revision")
            raise HTTPException(status_code=409, detail="The case changed; refresh it before applying this update.")


def khoa_ca_benh_de_ghi(db: Session, ma_ca_chup: str) -> None:
    """Take the Study-row write lock shared by lease acquisition and first upload."""
    result = db.execute(
        update(StudyModel).where(StudyModel.id == ma_ca_chup).values(review_revision=StudyModel.review_revision)
    )
    if result.rowcount != 1:
        _abort_transaction(db, "lock")
        raise HTTPException(status_code=404, detail="Case not found.")


def co_quyen_giu_ca_benh_dang_hoat_dong(db: Session, ma_ca_chup: str) -> bool:
    """Return whether a non-expired edit lease currently exists for the study."""
    return (
        db.query(CaseLeaseModel.study_id)
        .filter(CaseLeaseModel.study_id == ma_ca_chup, CaseLeaseModel.expires_at > _now())
        .first()
        is not None
    )


def verify_active_case_lease_readonly(
    db: Session,
    ma_ca_chup: str,
    user: UserModel,
    token_quyen_giu: str | None,
    page_instance_id: str | None,
) -> None:
    """Preflight a lease without taking a SQLite write lock during file decoding."""
    valid_token = (
        isinstance(token_quyen_giu, str)
        and 32 <= len(token_quyen_giu) <= 256
        and token_quyen_giu.isascii()
        and re.fullmatch(r"[A-Za-z0-9_-]+", token_quyen_giu) is not None
    )
    valid_page = (
        isinstance(page_instance_id, str)
        and 16 <= len(page_instance_id) <= 128
        and page_instance_id.isascii()
        and re.fullmatch(r"[A-Za-z0-9_-]+", page_instance_id) is not None
    )
    if not valid_token or not valid_page:
        raise HTTPException(status_code=423, detail="An active case-edit lease is required.")

    bind = db.get_bind()
    with Session(bind=bind) as read_db:
        study = read_db.query(StudyModel).filter(StudyModel.id == ma_ca_chup).first()
        if not study:
            raise HTTPException(status_code=404, detail="Case not found.")
        require_case_edit_access(read_db, user, study)
        if (study.report_status or "").upper() in _DANH_SACH_TRANG_THAI_CUOI_CUNG:
            raise HTTPException(status_code=409, detail="Finalized cases are read-only.")

        lease = (
            read_db.query(CaseLeaseModel.study_id)
            .filter(
                CaseLeaseModel.study_id == ma_ca_chup,
                CaseLeaseModel.owner_user_id == user.id,
                CaseLeaseModel.page_instance_id == page_instance_id,
                CaseLeaseModel.token_hash == bam_token_quyen_giu(token_quyen_giu),
                CaseLeaseModel.expires_at > _now(),
            )
            .first()
        )
        if lease is None:
            raise HTTPException(status_code=423, detail="An active case-edit lease is required.")


def chiem_giu_quyen_giu_ca_benh(
    db: Session,
    ma_ca_chup: str,
    user: UserModel,
    tab_id: str,
    page_instance_id: str,
    token_quyen_giu: str | None,
) -> dict:
    ma_nguoi_dung = str(user.id)
    study = db.query(StudyModel).filter(StudyModel.id == ma_ca_chup).first()
    if not study:
        raise HTTPException(status_code=404, detail="Case not found.")
    require_case_edit_access(db, user, study)
    if (study.report_status or "").upper() in _NON_REVIEWED_FINAL_STATUSES:
        raise HTTPException(status_code=409, detail="Finalized cases are read-only.")
    expected_review_revision = study.review_revision or 0

    for attempt in range(3):
        now = _now()
        expires_at = now + timedelta(seconds=GIAY_QUYEN_GIU)
        candidate_token = None
        try:
            if not token_quyen_giu:
                khoa_ca_benh_de_ghi(db, ma_ca_chup)
                study = db.query(StudyModel).filter(StudyModel.id == ma_ca_chup).populate_existing().first()
                if not study:
                    raise HTTPException(status_code=404, detail="Case not found.")
                require_case_edit_access(db, user, study)
                if (study.report_status or "").upper() in _NON_REVIEWED_FINAL_STATUSES:
                    raise HTTPException(status_code=409, detail="Finalized cases are read-only.")
                expected_review_revision = study.review_revision or 0

            if token_quyen_giu:
                token_hash = bam_token_quyen_giu(token_quyen_giu)
                candidate_token = token_quyen_giu
                renewed = db.execute(
                    update(CaseLeaseModel)
                    .where(
                        CaseLeaseModel.study_id == ma_ca_chup,
                        CaseLeaseModel.owner_user_id == ma_nguoi_dung,
                        CaseLeaseModel.tab_id == tab_id,
                        CaseLeaseModel.page_instance_id == page_instance_id,
                        CaseLeaseModel.token_hash == token_hash,
                        CaseLeaseModel.expires_at > now,
                    )
                    .values(expires_at=expires_at)
                )
                if renewed.rowcount == 1:
                    study = db.query(StudyModel).filter(StudyModel.id == ma_ca_chup).populate_existing().first()
                    if study is None:
                        _abort_transaction(db, "revision")
                        raise HTTPException(status_code=404, detail="Case not found.")
                    expected_review_revision = study.review_revision or 0
                    db.commit()
                    return _phan_hoi_quyen_giu(token_quyen_giu, expires_at, expected_review_revision)
                # A heartbeat is renewal-only. It must not recreate a released or
                # expired lease after a delayed request arrives.
                _abort_transaction(db, "renew")
                active = (
                    db.query(CaseLeaseModel)
                    .filter(
                        CaseLeaseModel.study_id == ma_ca_chup,
                        CaseLeaseModel.expires_at > now,
                    )
                    .first()
                )
                owner_is_self = bool(active and str(active.owner_user_id) == ma_nguoi_dung)
                return _deny(owner_is_self=owner_is_self)

            new_token = secrets.token_urlsafe(32)
            candidate_token = new_token
            insert = postgresql_insert if db.get_bind().dialect.name == "postgresql" else sqlite_insert
            statement = insert(CaseLeaseModel).values(
                study_id=ma_ca_chup,
                owner_user_id=ma_nguoi_dung,
                tab_id=tab_id,
                page_instance_id=page_instance_id,
                token_hash=bam_token_quyen_giu(new_token),
                acquired_at=now,
                expires_at=expires_at,
            )
            statement = statement.on_conflict_do_update(
                index_elements=[CaseLeaseModel.study_id],
                set_={
                    CaseLeaseModel.nguoi_so_huu_id: ma_nguoi_dung,
                    CaseLeaseModel.the_id: tab_id,
                    CaseLeaseModel.phien_trang_id: page_instance_id,
                    CaseLeaseModel.ma_bam_token: bam_token_quyen_giu(new_token),
                    CaseLeaseModel.khoa_luc: now,
                    CaseLeaseModel.het_han_luc: expires_at,
                },
                where=CaseLeaseModel.expires_at <= now,
            )
            acquired = db.execute(statement)
            if acquired.rowcount != 1:
                _abort_transaction(db, "acquire")
                active = (
                    db.query(CaseLeaseModel)
                    .filter(
                        CaseLeaseModel.study_id == ma_ca_chup,
                        CaseLeaseModel.expires_at > now,
                    )
                    .first()
                )
                owner_is_self = bool(active and str(active.owner_user_id) == ma_nguoi_dung)
                return _deny(owner_is_self=owner_is_self)
            db.commit()
            return _phan_hoi_quyen_giu(new_token, expires_at, expected_review_revision)
        except OperationalError as exc:
            bind, rollback_error_type = _abort_transaction(db, "acquire")
            persisted_expiry = _xac_minh_quyen_giu_dang_hoat_dong(
                bind, ma_ca_chup, ma_nguoi_dung, tab_id, page_instance_id, candidate_token
            )
            if isinstance(persisted_expiry, datetime):
                logger.critical(
                    "Lease commit raised after the active token was persisted; returning verified lease.",
                    extra={"lease_commit_error_after_persist": True},
                )
                return _phan_hoi_quyen_giu(candidate_token, persisted_expiry, expected_review_revision)
            if attempt < 2 and ("locked" in str(exc).lower() or "busy" in str(exc).lower()):
                time.sleep(0.15 * (attempt + 1))
                continue
            if persisted_expiry is None:
                logger.critical(
                    "Lease commit outcome is uncertain.",
                    extra={
                        "lease_state_unknown": True,
                        "rollback_error_type": rollback_error_type,
                    },
                )
            raise HTTPException(status_code=503, detail="Lease storage is busy; retry shortly.") from exc
        except Exception:
            bind, rollback_error_type = _abort_transaction(db, "acquire")
            persisted_expiry = _xac_minh_quyen_giu_dang_hoat_dong(
                bind, ma_ca_chup, ma_nguoi_dung, tab_id, page_instance_id, candidate_token
            )
            if isinstance(persisted_expiry, datetime):
                logger.critical(
                    "Lease commit raised after the active token was persisted; returning verified lease.",
                    extra={"lease_commit_error_after_persist": True},
                )
                return _phan_hoi_quyen_giu(candidate_token, persisted_expiry, expected_review_revision)
            if persisted_expiry is None:
                logger.critical(
                    "Lease commit outcome is uncertain.",
                    extra={
                        "lease_state_unknown": True,
                        "rollback_error_type": rollback_error_type,
                    },
                )
            raise


def giai_phong_quyen_giu_ca_benh(
    db: Session,
    ma_ca_chup: str,
    user: UserModel,
    token_quyen_giu: str,
    page_instance_id: str,
) -> dict:
    ma_nguoi_dung = str(user.id)
    study = db.query(StudyModel).filter(StudyModel.id == ma_ca_chup).first()
    if study:
        yeu_cau_truy_cap_doc_ca_benh(db, user, study)
    released = False
    for attempt in range(3):
        try:
            result = db.execute(
                delete(CaseLeaseModel).where(
                    CaseLeaseModel.study_id == ma_ca_chup,
                    CaseLeaseModel.owner_user_id == ma_nguoi_dung,
                    CaseLeaseModel.page_instance_id == page_instance_id,
                    CaseLeaseModel.token_hash == bam_token_quyen_giu(token_quyen_giu),
                )
            )
            released = result.rowcount == 1
            db.commit()
            return {"released": released}
        except OperationalError as exc:
            bind, rollback_error_type = _abort_transaction(db, "release")
            is_released = _verify_lease_absent(bind, ma_ca_chup, ma_nguoi_dung, page_instance_id, token_quyen_giu)
            if is_released is True:
                logger.critical(
                    "Lease release commit raised after the requested lease was removed; returning verified result.",
                    extra={"lease_release_commit_error_after_persist": True},
                )
                return {"released": released}
            if attempt < 2 and ("locked" in str(exc).lower() or "busy" in str(exc).lower()):
                time.sleep(0.15 * (attempt + 1))
                continue
            if is_released is None:
                logger.critical(
                    "Lease release commit outcome is uncertain.",
                    extra={
                        "lease_release_state_unknown": True,
                        "rollback_error_type": rollback_error_type,
                    },
                )
            raise HTTPException(status_code=503, detail="Lease storage is busy; retry shortly.") from exc
        except Exception:
            bind, rollback_error_type = _abort_transaction(db, "release")
            is_released = _verify_lease_absent(bind, ma_ca_chup, ma_nguoi_dung, page_instance_id, token_quyen_giu)
            if is_released is True:
                logger.critical(
                    "Lease release commit raised after the requested lease was removed; returning verified result.",
                    extra={"lease_release_commit_error_after_persist": True},
                )
                return {"released": released}
            if is_released is None:
                logger.critical(
                    "Lease release commit outcome is uncertain.",
                    extra={
                        "lease_release_state_unknown": True,
                        "rollback_error_type": rollback_error_type,
                    },
                )
            raise


def thu_hoi_moi_quyen_giu_ca_benh(db: Session, ma_ca_chup: str) -> None:
    """Revoke all active editing leases on a case upon locking."""
    db.execute(delete(CaseLeaseModel).where(CaseLeaseModel.study_id == ma_ca_chup))
