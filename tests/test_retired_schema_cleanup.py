"""Retired tables are dropped at startup only while empty; rows are never discarded."""

import logging
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

from sqlalchemy import create_engine, inspect

from backend.db import database

GOC_DU_AN = Path(__file__).resolve().parents[1]


def _engine_with(tmp_path, *statements):
    engine = create_engine(f"sqlite:///{tmp_path / 'retired.db'}")
    with engine.begin() as connection:
        for statement in statements:
            connection.exec_driver_sql(statement)
    return engine


def test_empty_retired_table_is_dropped(tmp_path, monkeypatch):
    engine = _engine_with(tmp_path, "CREATE TABLE old_t (id INTEGER)")
    monkeypatch.setattr(database, "RETIRED_TABLES", ("old_t",))
    with engine.begin() as connection:
        database._drop_retired_schema(connection)
    assert "old_t" not in inspect(engine).get_table_names()


def test_nonempty_retired_table_is_kept(tmp_path, monkeypatch, caplog):
    engine = _engine_with(tmp_path, "CREATE TABLE old_t (id INTEGER)", "INSERT INTO old_t VALUES (1)")
    monkeypatch.setattr(database, "RETIRED_TABLES", ("old_t",))
    with caplog.at_level(logging.WARNING), engine.begin() as connection:
        database._drop_retired_schema(connection)
    assert "old_t" in inspect(engine).get_table_names()
    with engine.connect() as connection:
        assert connection.exec_driver_sql("SELECT COUNT(*) FROM old_t").scalar() == 1
    assert "old_t" in caplog.text


def test_drop_retired_schema_is_idempotent(tmp_path, monkeypatch):
    engine = _engine_with(tmp_path, "CREATE TABLE old_t (id INTEGER)")
    monkeypatch.setattr(database, "RETIRED_TABLES", ("old_t", "never_existed"))
    for _ in range(2):
        with engine.begin() as connection:
            database._drop_retired_schema(connection)
    assert inspect(engine).get_table_names() == []


def test_retired_tables_are_not_recreated_by_models():
    # Not re-running init_db on the shared test DB: mid-suite it would trip the patient-identity
    # HMAC guard on rows other tests wrote with their own keys (startup is covered by the subprocess test).
    retired = set(database.RETIRED_TABLES)
    assert not retired & set(database.Base.metadata.tables), "create_all would recreate a retired table"
    assert not retired & set(inspect(database.engine).get_table_names())


def test_init_db_cleans_empty_legacy_tables_and_keeps_nonempty(tmp_path):
    """Full startup path on a legacy DB: empty retired table dropped, non-empty one kept with its row."""
    db_path = tmp_path / "legacy.db"
    with sqlite3.connect(db_path) as connection:
        connection.execute("CREATE TABLE email_verification_challenges (id VARCHAR(36) PRIMARY KEY)")
        connection.execute("CREATE TABLE correction_requests (id VARCHAR(36) PRIMARY KEY, study_id VARCHAR(36))")
        connection.execute("INSERT INTO correction_requests VALUES ('keep-me', 's1')")
        connection.execute("CREATE TABLE consumed_password_reset_tokens (id VARCHAR(36) PRIMARY KEY)")
        connection.execute("INSERT INTO consumed_password_reset_tokens VALUES ('historical-marker')")
    env = {k: v for k, v in os.environ.items() if k != "DATABASE_URL"}
    env.update(APP_DB_PATH=str(db_path), APP_DATA_DIR=str(tmp_path / "data"), PYTHONPATH=str(GOC_DU_AN))
    script = "from backend.db import database; database.init_db(); database.init_db(); print('INIT_OK')"
    proc = subprocess.run([sys.executable, "-c", script], env=env, capture_output=True, text=True)
    assert proc.returncode == 0 and "INIT_OK" in proc.stdout, proc.stdout + proc.stderr
    with sqlite3.connect(db_path) as connection:
        tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        assert "email_verification_challenges" not in tables
        assert connection.execute("SELECT id FROM correction_requests").fetchall() == [("keep-me",)]
        assert connection.execute("SELECT id FROM consumed_password_reset_tokens").fetchall() == [
            ("historical-marker",)
        ]
