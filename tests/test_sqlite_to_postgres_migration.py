"""Test suite for SQLite to PostgreSQL migration engine."""

import sqlite3
import sys
from types import ModuleType
from unittest.mock import MagicMock

from backend.db.database import Base
from scripts.migrate_sqlite_to_postgres import (
    TABLE_ORDER,
    ma_bam_hang_chuan_tac,
    migrate,
    tinh_ma_kiem_tra_hang,
    tinh_thong_ke_bang_sqlite,
    verify_postgresql_constraints_and_indexes,
)


def test_canonical_row_hash_is_deterministic():
    row1 = {"id": 1, "name": "test", "data": None, "is_active": True}
    row2 = {"data": None, "is_active": True, "id": 1, "name": "test"}
    assert ma_bam_hang_chuan_tac(row1) == ma_bam_hang_chuan_tac(row2)
    assert len(ma_bam_hang_chuan_tac(row1)) == 64


def test_checksum_rows_is_independent_of_database_row_return_order():
    rows = [
        {"id": "1", "value": "alpha"},
        {"id": "2", "value": "beta"},
        {"id": "3", "value": "gamma"},
    ]

    assert tinh_ma_kiem_tra_hang(rows) == tinh_ma_kiem_tra_hang(list(reversed(rows)))
    assert tinh_ma_kiem_tra_hang(rows) != tinh_ma_kiem_tra_hang(rows[:-1])


def test_compute_sqlite_table_stats(tmp_path):
    db_file = tmp_path / "test.db"
    conn = sqlite3.connect(str(db_file))
    conn.execute("CREATE TABLE test_tab (id INTEGER PRIMARY KEY, val TEXT)")
    conn.execute("INSERT INTO test_tab VALUES (1, 'alpha'), (2, 'beta')")
    conn.commit()

    count, chk = tinh_thong_ke_bang_sqlite(conn, "test_tab")
    assert count == 2
    assert len(chk) == 64

    # Non-existent table returns 0
    empty_count, empty_chk = tinh_thong_ke_bang_sqlite(conn, "missing_tab")
    assert empty_count == 0
    conn.close()


def test_dry_run_migration(tmp_path):
    db_file = tmp_path / "sample.db"
    conn = sqlite3.connect(str(db_file))
    conn.execute("CREATE TABLE patients (id TEXT PRIMARY KEY, anonymized_pid TEXT)")
    conn.execute("INSERT INTO patients VALUES ('p1', 'PID-001')")
    conn.commit()
    conn.close()

    success = migrate(str(db_file), "", dry_run=True)
    assert success is True


def test_migration_validation_failure_rolls_back_insert_transaction(tmp_path, monkeypatch):
    duong_dan_nguon = tmp_path / "source.db"
    with sqlite3.connect(duong_dan_nguon) as nguon:
        nguon.execute("CREATE TABLE patients (id TEXT PRIMARY KEY)")
        nguon.execute("INSERT INTO patients VALUES ('patient-1')")

    class FakeCursor:
        def __init__(self):
            self.rows = []
            self.gia_tri_fetchone = None

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def execute(self, query, _params=None):
            normalized = " ".join(query.lower().split())
            if "information_schema.columns" in normalized:
                self.rows = [("id", "text")]
            elif 'select * from "patients"' in normalized:
                self.rows = []  # Simulate a destination that did not persist the inserted row.
            elif "from pg_indexes" in normalized:
                self.gia_tri_fetchone = (1,)
            elif "select tgname from pg_trigger" in normalized:
                self.rows = [("trg_audit_logs_no_update",), ("trg_audit_logs_no_delete",)]
            elif "from studies s" in normalized:
                self.gia_tri_fetchone = (0,)

        def executemany(self, _query, _rows):
            pass

        def fetchall(self):
            rows, self.rows = self.rows, []
            return rows

        def fetchone(self):
            value, self.gia_tri_fetchone = self.gia_tri_fetchone, None
            return value

    class FakeTransaction:
        def __init__(self, connection):
            self.connection = connection

        def __enter__(self):
            return self

        def __exit__(self, error_type, _error, _traceback):
            if error_type is None:
                self.connection.commits += 1
            else:
                self.connection.rollbacks += 1
            return False

    class FakeConnection:
        def __init__(self):
            self.commits = 0
            self.rollbacks = 0

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def cursor(self, **_kwargs):
            return FakeCursor()

        def transaction(self):
            return FakeTransaction(self)

    connection = FakeConnection()
    psycopg = ModuleType("psycopg")
    psycopg.connect = lambda _url: connection
    rows_module = ModuleType("psycopg.rows")
    rows_module.dict_row = object()
    monkeypatch.setitem(sys.modules, "psycopg", psycopg)
    monkeypatch.setitem(sys.modules, "psycopg.rows", rows_module)

    assert migrate(str(duong_dan_nguon), "postgresql://test", dry_run=False) is False
    assert connection.commits == 0
    assert connection.rollbacks == 1


def test_topological_table_order_has_required_clinical_entities():
    required = ["patients", "studies", "images", "predictions", "reviews", "users", "facilities", "audit_logs"]
    for ent in required:
        assert ent in TABLE_ORDER


def test_topological_table_order_covers_all_database_tables():
    """Verify that every table defined in Base.metadata exists in TABLE_ORDER."""
    metadata_tables = set(Base.metadata.tables.keys())
    ordered_tables = set(TABLE_ORDER)
    missing = metadata_tables - ordered_tables
    assert not missing, f"Tables missing from TABLE_ORDER: {missing}"


def test_verify_postgresql_constraints_mocked():
    """Verify the constraint verification helper catches missing indexes/triggers."""
    mock_conn = MagicMock()
    mock_cursor = MagicMock()
    mock_conn.cursor.return_value.__enter__.return_value = mock_cursor

    # Case 1: All present
    mock_cursor.fetchone.side_effect = [(1,), (0,), (0,)]  # index and integrity checks found no issues
    mock_cursor.fetchall.return_value = [("trg_audit_logs_no_update",), ("trg_audit_logs_no_delete",)]
    errors = verify_postgresql_constraints_and_indexes(mock_conn)
    assert errors == []

    # Case 2: Missing index and trigger
    mock_cursor.fetchone.side_effect = [None, (3,), (0,)]  # index missing, 3 orphaned studies
    mock_cursor.fetchall.return_value = []  # triggers missing
    errors = verify_postgresql_constraints_and_indexes(mock_conn)
    assert len(errors) == 4
    assert any("ix_studies_facility_status_created" in e for e in errors)
    assert any("trg_audit_logs_no_update" in e for e in errors)
    assert any("trg_audit_logs_no_delete" in e for e in errors)
    assert any("3 studies referencing" in e for e in errors)


def test_verify_postgresql_constraints_flags_cross_facility_links():
    mock_conn = MagicMock()
    mock_cursor = MagicMock()
    mock_conn.cursor.return_value.__enter__.return_value = mock_cursor
    mock_cursor.fetchone.side_effect = [(1,), (0,), (2,)]
    mock_cursor.fetchall.return_value = [
        ("trg_audit_logs_no_update",),
        ("trg_audit_logs_no_delete",),
    ]

    errors = verify_postgresql_constraints_and_indexes(mock_conn)

    assert "Found 2 cross-facility relationship reference(s)." in errors
