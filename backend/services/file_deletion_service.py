"""Safe, retryable cleanup of uploaded files after durable database changes."""

import uuid
from pathlib import Path

from sqlalchemy.orm import Session

from backend.db.database import PendingFileDeletionModel


def dua_tep_tai_len_vao_hang_doi_xoa(db: Session, raw_paths: list[str], upload_root: str | Path) -> list[str]:
    """Add in-root uploads to the same transaction as their owning case deletion."""
    root = Path(upload_root).resolve()
    deletion_ids = []
    for duong_dan_tho in raw_paths:
        if not duong_dan_tho:
            continue
        nguon = Path(duong_dan_tho)
        parent = nguon.parent.resolve()
        if not parent.is_relative_to(root) or nguon.name.startswith("sample_"):
            continue
        candidate = parent / nguon.name
        deletion_id = str(uuid.uuid4())
        db.add(
            PendingFileDeletionModel(
                id=deletion_id,
                relative_path=candidate.relative_to(root).as_posix(),
            )
        )
        deletion_ids.append(deletion_id)
    return deletion_ids


# Backward compatibility alias
enqueue_upload_deletions = dua_tep_tai_len_vao_hang_doi_xoa


def _xac_dinh_duong_dan_cho_xu_ly(relative_path: str, goc_tai_len: str | Path) -> Path | None:
    if not relative_path:
        return None
    root = Path(goc_tai_len).resolve()
    relative = Path(relative_path)
    if relative.is_absolute() or ".." in relative.parts:
        return None
    nguon = root / relative
    parent = nguon.parent.resolve()
    if not parent.is_relative_to(root) or nguon.name.startswith("sample_"):
        return None
    return parent / nguon.name


def thu_lai_xoa_tep_cho_xu_ly(
    db: Session,
    goc_tai_len: str | Path,
    deletion_ids: list[str] | None = None,
) -> bool:
    """Delete queued uploads idempotently; return whether any requested work remains."""
    query = db.query(PendingFileDeletionModel).order_by(PendingFileDeletionModel.created_at)
    if deletion_ids is not None:
        if not deletion_ids:
            return False
        query = query.filter(PendingFileDeletionModel.id.in_(deletion_ids))

    completed_ids = []
    for pending in query.all():
        duong_dan = _xac_dinh_duong_dan_cho_xu_ly(pending.relative_path, goc_tai_len)
        if duong_dan is None:
            continue
        try:
            duong_dan.unlink(missing_ok=True)
        except (OSError, RuntimeError):
            continue
        completed_ids.append(pending.id)

    if completed_ids:
        for pending_id in completed_ids:
            db.query(PendingFileDeletionModel).filter(PendingFileDeletionModel.id == pending_id).delete(
                synchronize_session=False
            )
        try:
            db.commit()
        except Exception:
            # The unlink is idempotent; leaving the durable row allows a later retry.
            db.rollback()
            return True

    remaining = db.query(PendingFileDeletionModel)
    if deletion_ids is not None:
        remaining = remaining.filter(PendingFileDeletionModel.id.in_(deletion_ids))
    return remaining.first() is not None


# Backward compatibility alias
retry_pending_file_deletions = thu_lai_xoa_tep_cho_xu_ly
