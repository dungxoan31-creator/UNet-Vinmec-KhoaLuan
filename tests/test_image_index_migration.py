"""Offline index migration must preserve rows, NULL semantics and uniqueness."""

import sqlite3
from pathlib import Path

import pytest

MIGRATIONS = Path(__file__).resolve().parents[1] / "backend" / "db" / "migrations"
UP = MIGRATIONS / "20261117_image_content_index.up.sql"
DOWN = MIGRATIONS / "20261117_image_content_index.down.sql"


def test_index_migration_is_reversible_and_preserves_duplicate_protection():
    with sqlite3.connect(":memory:") as connection:
        connection.executescript("""
            CREATE TABLE images (id TEXT PRIMARY KEY, study_id TEXT, source_content_sha256 TEXT,
                UNIQUE(study_id, source_content_sha256));
            CREATE UNIQUE INDEX uq_study_source_content_sha256 ON images(study_id, source_content_sha256);
            INSERT INTO images VALUES ('a', 's', 'hash'), ('b', 's', NULL), ('c', 's', NULL);
        """)
        before = connection.execute("SELECT * FROM images ORDER BY id").fetchall()
        for _ in range(2):
            connection.executescript(UP.read_text(encoding="utf-8"))
        assert connection.execute("SELECT * FROM images ORDER BY id").fetchall() == before
        assert "uq_study_source_content_sha256" not in {
            row[1] for row in connection.execute("PRAGMA index_list(images)")
        }
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute("INSERT INTO images VALUES ('duplicate', 's', 'hash')")
        connection.rollback()
        connection.executescript(DOWN.read_text(encoding="utf-8"))
        assert "uq_study_source_content_sha256" in {row[1] for row in connection.execute("PRAGMA index_list(images)")}
        assert connection.execute("SELECT * FROM images ORDER BY id").fetchall() == before


def test_migration_refuses_to_remove_the_only_unique_index():
    with sqlite3.connect(":memory:") as connection:
        connection.executescript("""
            CREATE TABLE images (id TEXT PRIMARY KEY, study_id TEXT, source_content_sha256 TEXT);
            CREATE UNIQUE INDEX uq_study_source_content_sha256 ON images(study_id, source_content_sha256);
        """)
        before = connection.execute("SELECT name, sql FROM sqlite_master ORDER BY name").fetchall()
        with pytest.raises(sqlite3.IntegrityError):
            connection.executescript(UP.read_text(encoding="utf-8"))
        connection.rollback()
        assert connection.execute("SELECT name, sql FROM sqlite_master ORDER BY name").fetchall() == before
