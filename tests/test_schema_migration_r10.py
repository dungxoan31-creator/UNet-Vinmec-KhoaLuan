import os

os.environ.setdefault("APP_JWT_SECRET", "test-secret-at-least-32-chars-long-12345")


import pytest
from pydantic import ValidationError
from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import sessionmaker

from backend.db.database import (
    init_db,
)
from backend.schemas.schemas import (
    CaseAssignRequest,
    CaseClaimResponse,
    NotificationReadRequest,
)


def test_schema_models_and_migration(tmp_path, monkeypatch):
    """Verify StudyModel assignee_id, retired correction table absent, NotificationModel and idempotent init_db."""
    from backend.db import database

    db_path = tmp_path / "schema-migration-r10.sqlite3"
    local_engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
    monkeypatch.setattr(database, "DB_PATH", str(db_path))
    monkeypatch.setattr(database, "engine", local_engine)
    monkeypatch.setattr(database, "SessionLocal", sessionmaker(bind=local_engine))

    init_db()

    inspector = inspect(local_engine)

    # 1. Check the canonical ca_kham table has bac_si_phu_trach_id.
    study_cols = {col["name"]: col for col in inspector.get_columns("ca_kham")}
    assert "bac_si_phu_trach_id" in study_cols, "ca_kham table must have bac_si_phu_trach_id column"
    assert study_cols["bac_si_phu_trach_id"]["nullable"] is True

    # 2. The retired technician correction workflow leaves no table behind
    assert "correction_requests" not in inspector.get_table_names()

    # 3. Check thong_bao table exists and has proper columns
    assert "thong_bao" in inspector.get_table_names()
    notif_cols = {col["name"]: col for col in inspector.get_columns("thong_bao")}
    for required_col in [
        "thong_bao_id",
        "nguoi_nhan_id",
        "ca_kham_id",
        "loai_su_kien",
        "tieu_de",
        "noi_dung",
        "doc_luc",  # the read flag is derived from doc_luc
        "tao_luc",
    ]:
        assert required_col in notif_cols, f"thong_bao missing {required_col}"
    assert "is_read" not in notif_cols
    assert "facility_id" not in notif_cols
    assert "dedup_key" not in notif_cols

    # 4. Idempotency of init_db
    init_db()
    local_engine.dispose()


def test_pydantic_schemas_validation():
    """Verify new Pydantic DTOs for assignment, correction and notification."""
    # CaseAssignRequest
    assign_req = CaseAssignRequest(assignee_id="doc-123")
    assert assign_req.assignee_id == "doc-123"

    with pytest.raises(ValidationError):
        CaseAssignRequest()

    # CaseClaimResponse
    claim_resp = CaseClaimResponse(status="CLAIMED", study_id="study-1", assignee_id="doc-123")
    assert claim_resp.status == "CLAIMED"

    # NotificationReadRequest
    read_req = NotificationReadRequest(ids=["notif-1", "notif-2"])
    assert len(read_req.ids) == 2
