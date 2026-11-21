import sqlite3

import pytest

from backend.db.database import _merge_sqlite_visits


@pytest.fixture
def legacy_database():
    with sqlite3.connect(":memory:") as db:
        db.executescript("""
            PRAGMA foreign_keys = ON;
            CREATE TABLE visits (
                id TEXT PRIMARY KEY, visit_code TEXT, status TEXT, is_locked BOOL,
                patient_id TEXT, facility_id TEXT, created_at TIMESTAMP, updated_at TIMESTAMP
            );
            CREATE UNIQUE INDEX ix_visits_visit_code ON visits(visit_code);
            CREATE TABLE studies (
                id TEXT PRIMARY KEY, visit_no TEXT, status TEXT, patient_id TEXT,
                facility_id TEXT, visit_id VARCHAR(36),
                FOREIGN KEY (visit_id) REFERENCES visits (id)
            );
            CREATE UNIQUE INDEX uq_studies_visit_no ON studies(visit_no);
            CREATE TABLE images (study_id TEXT REFERENCES studies(id) ON DELETE CASCADE);
            CREATE VIEW stale_image_view AS SELECT obsolete FROM images;
            INSERT INTO visits VALUES ('old-id', 'VIS-LEGACY', 'LOCKED', 1, 'patient', 'facility',
                                       '2026-11-18 08:00:00', '2026-11-18 09:00:00');
            INSERT INTO studies VALUES ('study', '000186', 'REVIEWED', 'patient', 'facility', 'old-id');
            INSERT INTO images VALUES ('study');
        """)
        yield db


def test_merge_preserves_old_identifiers_images_and_lock(legacy_database):
    db = legacy_database
    _merge_sqlite_visits(db)
    _merge_sqlite_visits(db)

    assert db.execute("SELECT id, visit_no, legacy_visit_id, legacy_visit_code, status FROM studies").fetchall() == [
        ("study", "000186", "old-id", "VIS-LEGACY", "LOCKED"),
    ]
    assert db.execute("SELECT legacy_visit_created_at, visit_updated_at FROM studies").fetchone() == (
        "2026-11-18 08:00:00",
        "2026-11-18 09:00:00",
    )
    assert db.execute("SELECT name FROM sqlite_schema WHERE name='visits'").fetchone() is None
    assert "visit_id" not in {row[1] for row in db.execute("PRAGMA table_info(studies)")}
    assert db.execute("SELECT study_id FROM images").fetchall() == [("study",)]
    assert db.execute("PRAGMA foreign_key_check").fetchall() == []
    assert db.execute("PRAGMA foreign_keys").fetchone() == (1,)


def test_merge_leaves_database_unchanged_for_shared_visit(legacy_database):
    db = legacy_database
    db.execute("INSERT INTO studies VALUES ('second-study', '000187', 'PENDING', NULL, NULL, 'old-id')")
    db.commit()

    with pytest.raises(RuntimeError, match="exactly one study"):
        _merge_sqlite_visits(db)

    assert db.execute("SELECT visit_code FROM visits").fetchone() == ("VIS-LEGACY",)
    assert db.execute("SELECT count(*) FROM studies WHERE visit_id='old-id'").fetchone() == (2,)
    assert db.execute("PRAGMA foreign_keys").fetchone() == (1,)


def test_merge_preserves_unknown_legacy_columns_for_manual_review(legacy_database):
    db = legacy_database
    db.execute("PRAGMA legacy_alter_table = ON")
    db.execute("ALTER TABLE visits ADD COLUMN import_note TEXT")
    db.execute("PRAGMA legacy_alter_table = OFF")
    db.execute("UPDATE visits SET import_note = 'original note'")
    db.commit()

    with pytest.raises(RuntimeError, match="unexpected visits columns"):
        _merge_sqlite_visits(db)

    assert db.execute("SELECT import_note FROM visits").fetchone() == ("original note",)
    assert db.execute("SELECT visit_id FROM studies").fetchone() == ("old-id",)


@pytest.mark.parametrize("anomaly", ["unknown_status", "ambiguous_code"])
def test_merge_keeps_unmappable_legacy_visits(legacy_database, anomaly):
    db = legacy_database
    if anomaly == "unknown_status":
        db.execute("UPDATE visits SET status = 'EXTERNAL_CANCELLED', is_locked = 0")
        expected = "unknown visit status"
    else:
        db.execute("UPDATE visits SET visit_code = '000187'")
        db.execute("INSERT INTO studies VALUES ('unlinked', '000187', 'PENDING', NULL, NULL, NULL)")
        expected = "identifies a different study"
    db.commit()
    before = db.execute("SELECT * FROM visits").fetchall()

    with pytest.raises(RuntimeError, match=expected):
        _merge_sqlite_visits(db)

    assert db.execute("SELECT * FROM visits").fetchall() == before
    assert db.execute("SELECT visit_id FROM studies WHERE id = 'study'").fetchone() == ("old-id",)
