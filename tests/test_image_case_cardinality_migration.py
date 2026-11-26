"""Contract tests for the offline SQLite image-cardinality migration."""

import sqlite3
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
MIGRATIONS = ROOT / "backend" / "db" / "migrations"


def _database() -> sqlite3.Connection:
    db = sqlite3.connect(":memory:")
    db.execute("PRAGMA foreign_keys = ON")
    db.executescript(
        """
        CREATE TABLE studies (id TEXT PRIMARY KEY);
        CREATE TABLE images (
            id TEXT PRIMARY KEY,
            study_id TEXT NOT NULL REFERENCES studies(id),
            quality_status TEXT NOT NULL DEFAULT 'PENDING_REVIEW',
            replaces_image_id TEXT REFERENCES images(id)
        );
        INSERT INTO studies (id) VALUES ('study-a'), ('study-b');
        """
    )
    db.executescript((MIGRATIONS / "20261124_image_case_cardinality.up.sql").read_text(encoding="utf-8"))
    return db


def test_limits_two_active_images_but_keeps_replacement_history():
    db = _database()
    db.executemany(
        "INSERT INTO images (id, study_id) VALUES (?, 'study-a')",
        [("left",), ("right",)],
    )
    with pytest.raises(sqlite3.IntegrityError, match="at most two active"):
        db.execute("INSERT INTO images (id, study_id) VALUES ('third', 'study-a')")

    db.execute("UPDATE images SET quality_status = 'NEEDS_REUPLOAD' WHERE id = 'left'")
    db.execute(
        "INSERT INTO images (id, study_id, replaces_image_id) VALUES ('left-v2', 'study-a', 'left')"
    )
    assert db.execute("SELECT COUNT(*) FROM images WHERE study_id = 'study-a'").fetchone()[0] == 3
    with pytest.raises(sqlite3.IntegrityError, match="at most two active"):
        db.execute("INSERT INTO images (id, study_id) VALUES ('third', 'study-a')")
    db.close()


@pytest.mark.parametrize(
    "target_study,target_status,existing_replacement",
    [("study-b", "NEEDS_REUPLOAD", False), ("study-a", "PENDING_REVIEW", False), ("study-a", "NEEDS_REUPLOAD", True)],
)
def test_replacement_must_be_same_study_pending_and_single_use(target_study, target_status, existing_replacement):
    db = _database()
    db.execute("INSERT INTO images (id, study_id, quality_status) VALUES ('old', 'study-a', ?)", (target_status,))
    if existing_replacement:
        db.execute(
            "INSERT INTO images (id, study_id, replaces_image_id) VALUES ('replacement-1', 'study-a', 'old')"
        )
    with pytest.raises(sqlite3.IntegrityError, match="Replacement must target"):
        db.execute(
            "INSERT INTO images (id, study_id, replaces_image_id) VALUES ('replacement-2', ?, 'old')",
            (target_study,),
        )
    db.close()


def test_image_case_and_replacement_lineage_cannot_be_rewritten():
    db = _database()
    db.execute("INSERT INTO images (id, study_id) VALUES ('image', 'study-a')")
    with pytest.raises(sqlite3.IntegrityError, match="lineage are immutable"):
        db.execute("UPDATE images SET study_id = 'study-b' WHERE id = 'image'")
    db.close()


def test_down_migration_removes_only_the_new_objects():
    db = _database()
    db.executescript((MIGRATIONS / "20261124_image_case_cardinality.down.sql").read_text(encoding="utf-8"))
    names = {
        row[0]
        for row in db.execute("SELECT name FROM sqlite_master WHERE type IN ('trigger', 'index')")
    }
    assert not any(name.startswith("trg_images_") for name in names)
    assert "uq_images_replacement_target" not in names
    assert db.execute("SELECT COUNT(*) FROM studies").fetchone()[0] == 2
    db.close()
