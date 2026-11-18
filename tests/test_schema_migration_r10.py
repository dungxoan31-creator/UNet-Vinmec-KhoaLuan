import os

os.environ.setdefault("APP_JWT_SECRET", "test-secret-at-least-32-chars-long-12345")

from datetime import UTC, datetime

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
    NotificationListResponse,
    NotificationReadRequest,
    NotificationResponseItem,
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

    # 1. Check studies table has assignee_id
    study_cols = {col["name"]: col for col in inspector.get_columns("studies")}
    assert "assignee_id" in study_cols, "studies table must have assignee_id column"
    assert study_cols["assignee_id"]["nullable"] is True

    # 2. The retired technician correction workflow leaves no table behind
    assert "correction_requests" not in inspector.get_table_names()

    # 3. Check notifications table exists and has proper columns
    assert "notifications" in inspector.get_table_names()
    notif_cols = {col["name"]: col for col in inspector.get_columns("notifications")}
    for required_col in [
        "id",
        "recipient_id",
        "facility_id",
        "study_id",
        "event_type",
        "title",
        "message",
        "is_read",
        "read_at",
        "created_at",
        "dedup_key",
    ]:
        assert required_col in notif_cols, f"notifications missing {required_col}"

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

    # NotificationResponseItem & NotificationListResponse
    now_iso = datetime.now(UTC).isoformat()
    notif_item = NotificationResponseItem(
        id="notif-1",
        recipient_id="doc-123",
        facility_id="FAC-001",
        study_id="study-1",
        case_id="study-1",
        event_type="CASE_ASSIGNED",
        title="New Case Assigned",
        message="You have been assigned study-1",
        is_read=False,
        read_at=None,
        created_at=now_iso,
    )
    assert notif_item.id == "notif-1"

    notif_list = NotificationListResponse(items=[notif_item], total=1)
    assert notif_list.total == 1
    assert len(notif_list.items) == 1

    # NotificationReadRequest
    read_req = NotificationReadRequest(ids=["notif-1", "notif-2"])
    assert len(read_req.ids) == 2
