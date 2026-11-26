"""Offline retirement migrations preserve safety and retain query coverage."""

import sqlite3
from pathlib import Path

import pytest

from scripts.migrate_sqlite_to_postgres import TABLE_ORDER, nonempty_retired_tables

MIGRATIONS = Path(__file__).resolve().parents[1] / "backend" / "db" / "migrations"
UI_EVENTS_UP = MIGRATIONS / "20261122_ui_events_retirement.up.sql"
UI_EVENTS_DOWN = MIGRATIONS / "20261122_ui_events_retirement.down.sql"
ROLE_INDEX_UP = MIGRATIONS / "20261122_user_role_grant_index.up.sql"
ROLE_INDEX_DOWN = MIGRATIONS / "20261122_user_role_grant_index.down.sql"


def _create_ui_events_schema(connection):
    connection.executescript("""
        PRAGMA foreign_keys = ON;
        CREATE TABLE studies (id VARCHAR(36) PRIMARY KEY);
        CREATE TABLE ui_events (
            id VARCHAR(36) NOT NULL PRIMARY KEY,
            case_id VARCHAR(36) REFERENCES studies(id),
            user_id VARCHAR(64) NOT NULL,
            event_type VARCHAR(50) NOT NULL,
            payload_json JSON,
            t_ms FLOAT NOT NULL,
            created_at DATETIME
        );
        CREATE INDEX ix_ui_events_case_id ON ui_events(case_id);
        CREATE INDEX ix_ui_events_user_id ON ui_events(user_id);
        CREATE INDEX ix_ui_events_event_type ON ui_events(event_type);
        CREATE INDEX ix_ui_events_t_ms ON ui_events(t_ms);
        CREATE INDEX ix_ui_events_created_at ON ui_events(created_at);
    """)


def test_ui_events_retirement_is_reversible_for_an_empty_table():
    with sqlite3.connect(":memory:") as connection:
        _create_ui_events_schema(connection)
        connection.executescript(UI_EVENTS_UP.read_text(encoding="utf-8"))
        assert connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='ui_events'"
        ).fetchone() is None

        connection.executescript(UI_EVENTS_DOWN.read_text(encoding="utf-8"))
        assert [row[1] for row in connection.execute("PRAGMA table_info(ui_events)")] == [
            "id", "case_id", "user_id", "event_type", "payload_json", "t_ms", "created_at"
        ]
        indexes = {row[1] for row in connection.execute("PRAGMA index_list(ui_events)")}
        assert indexes >= {
            "ix_ui_events_case_id",
            "ix_ui_events_user_id",
            "ix_ui_events_event_type",
            "ix_ui_events_t_ms",
            "ix_ui_events_created_at",
        }
        assert len(indexes) == 6  # Five ORM indexes plus the primary-key autoindex.
        assert connection.execute("PRAGMA foreign_key_list(ui_events)").fetchone()[2] == "studies"


def test_ui_events_retirement_aborts_without_changing_populated_table():
    with sqlite3.connect(":memory:") as connection:
        _create_ui_events_schema(connection)
        connection.execute("INSERT INTO studies(id) VALUES ('study-1')")
        connection.execute(
            "INSERT INTO ui_events(id, case_id, user_id, event_type, t_ms) "
            "VALUES ('event-1', 'study-1', 'doctor', 'case_open', 1)"
        )
        connection.commit()

        with pytest.raises(sqlite3.IntegrityError):
            connection.executescript(UI_EVENTS_UP.read_text(encoding="utf-8"))
        connection.rollback()

        assert connection.execute("SELECT count(*) FROM ui_events").fetchone()[0] == 1
        assert len(list(connection.execute("PRAGMA index_list(ui_events)"))) == 6


def test_role_grant_prefix_index_is_redundant_and_reversible():
    with sqlite3.connect(":memory:") as connection:
        connection.executescript("""
            CREATE TABLE user_role_grants (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                role TEXT NOT NULL,
                UNIQUE(user_id, role)
            );
            CREATE INDEX ix_user_role_grants_user_id ON user_role_grants(user_id);
            INSERT INTO user_role_grants VALUES ('grant-1', 'user-1', 'ADMIN');
            INSERT INTO user_role_grants VALUES ('grant-2', 'user-1', 'DOCTOR');
        """)
        connection.executescript(ROLE_INDEX_UP.read_text(encoding="utf-8"))

        indexes = {row[1] for row in connection.execute("PRAGMA index_list(user_role_grants)")}
        assert "ix_user_role_grants_user_id" not in indexes
        plan = connection.execute(
            "EXPLAIN QUERY PLAN SELECT role FROM user_role_grants WHERE user_id = 'user-1'"
        ).fetchall()
        assert any("INDEX" in row[3].upper() for row in plan)
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute("INSERT INTO user_role_grants VALUES ('grant-3', 'user-1', 'ADMIN')")
        connection.rollback()

        connection.executescript(ROLE_INDEX_DOWN.read_text(encoding="utf-8"))
        assert "ix_user_role_grants_user_id" in {
            row[1] for row in connection.execute("PRAGMA index_list(user_role_grants)")
        }


def test_role_grant_index_migration_requires_the_composite_unique_constraint():
    with sqlite3.connect(":memory:") as connection:
        connection.executescript("""
            CREATE TABLE user_role_grants (id TEXT PRIMARY KEY, user_id TEXT, role TEXT);
            CREATE INDEX ix_user_role_grants_user_id ON user_role_grants(user_id);
        """)
        with pytest.raises(sqlite3.IntegrityError):
            connection.executescript(ROLE_INDEX_UP.read_text(encoding="utf-8"))
        connection.rollback()
        assert "ix_user_role_grants_user_id" in {
            row[1] for row in connection.execute("PRAGMA index_list(user_role_grants)")
        }


def test_postgres_export_refuses_to_silently_skip_retired_table_rows():
    assert "region_cdss_assessments" not in TABLE_ORDER
    with sqlite3.connect(":memory:") as connection:
        connection.execute("CREATE TABLE ui_events(id TEXT PRIMARY KEY)")
        assert nonempty_retired_tables(connection, {"ui_events"}) == []
        connection.execute("INSERT INTO ui_events VALUES ('event-1')")
        assert nonempty_retired_tables(connection, {"ui_events"}) == ["ui_events"]

        connection.execute("CREATE TABLE region_cdss_assessments(request_id TEXT PRIMARY KEY)")
        assert nonempty_retired_tables(connection, {"region_cdss_assessments"}) == []
        connection.execute("INSERT INTO region_cdss_assessments VALUES ('snapshot-1')")
        assert nonempty_retired_tables(connection, {"region_cdss_assessments"}) == ["region_cdss_assessments"]


def test_retired_ui_events_table_and_route_are_absent_from_runtime():
    from backend.app.main import app
    from backend.db.database import Base

    assert "ui_events" not in Base.metadata.tables
    assert "post" not in app.openapi()["paths"].get("/api/hitl/events", {})
