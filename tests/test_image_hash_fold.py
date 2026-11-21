"""images.file_hash is folded into source_content_sha256 only when every row is verifiable."""

import hashlib
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

from sqlalchemy import Column, MetaData, String, UniqueConstraint, create_engine

from backend.db import database

GOC_DU_AN = Path(__file__).resolve().parents[1]


def _write(path: Path, data: bytes) -> str:
    path.write_bytes(data)
    return hashlib.sha256(data).hexdigest()


def _row(ma_anh, file_hash, sha, raw_path, *, study="s1", filename="a.png"):
    return (ma_anh, study, filename, str(raw_path), file_hash, sha)


def test_classification_rules(tmp_path):
    png = tmp_path / "a.png"
    h_png = _write(png, b"png-bytes")
    dcm = tmp_path / "b.dcm"
    h_dcm_stored = _write(dcm, b"sanitized-dicom")
    other = tmp_path / "c.png"
    _write(other, b"different-bytes")

    rows = [
        _row("same", h_png, h_png, png),  # already consistent
        _row("no-file-hash", None, "x" * 64, png),  # nothing to fold
        _row("backfill", h_png, None, png, study="s2"),  # verified: stored bytes == original for non-DICOM
        _row("dicom-sanitized", h_dcm_stored, "o" * 64, dcm, filename="b.dcm"),  # legit: sanitized vs original
        _row("dicom-no-sha", h_dcm_stored, None, dcm, filename="b.dcm"),  # recomputable from disk; leave sha NULL
    ]
    backfill, problems = database._phan_loai_file_hash_anh(rows)
    assert backfill == [(h_png, "backfill")]
    assert problems == []

    bad = [
        _row("mismatch", h_png, "y" * 64, png),  # two different hashes for a non-DICOM file
        _row("disk-differs", h_png, None, other),  # stored hash does not match the file on disk
        _row("missing-file", h_png, None, tmp_path / "gone.png"),
        _row("conflict-a", None, h_png, png, study="s9"),
        _row("conflict-b", h_png, None, png, study="s9"),  # would collide with conflict-a on (study, sha)
    ]
    backfill, problems = database._phan_loai_file_hash_anh(bad)
    assert backfill == []
    assert sorted(problems) == ["conflict-b", "disk-differs", "mismatch", "missing-file"]


def _legacy_db(tmp_path, file_hash, sha, data=b"legacy-image-bytes"):
    """A DB whose images table still has file_hash + UNIQUE(study_id, file_hash), with FK children."""
    metadata = MetaData()
    for table in database.Base.metadata.sorted_tables:
        if table.name != "images":
            table.to_metadata(metadata)
    images = database.Base.metadata.tables["images"].to_metadata(metadata)
    images.append_column(Column("file_hash", String(64), nullable=True))
    images.append_constraint(UniqueConstraint("study_id", "file_hash", name="uq_study_file_hash"))
    db_path = tmp_path / "legacy.db"
    engine = create_engine(f"sqlite:///{db_path}")
    metadata.create_all(engine)
    engine.dispose()
    raw = tmp_path / "img.png"
    _write(raw, data)
    with sqlite3.connect(db_path) as c:
        c.execute("INSERT INTO facilities (id, facility_code, name, is_active) VALUES ('f1', 'F1', 'F', 1)")
        c.execute(
            "INSERT INTO studies (id, study_date, status, ovary_side, contralateral_status, review_revision, facility_id) "
            "VALUES ('s1', '2026-11-01', 'WAITING', 'LEFT', 'NORMAL', 0, 'f1')"
        )
        c.execute(
            "INSERT INTO images (id, study_id, filename, raw_path, file_hash, source_content_sha256, quality_status) "
            "VALUES ('i1', 's1', 'img.png', ?, ?, ?, 'ACCEPTED')",
            (str(raw), file_hash, sha),
        )
        c.execute(
            "INSERT INTO images (id, study_id, filename, raw_path, source_content_sha256, quality_status, replaces_image_id) "
            "VALUES ('i2', 's1', 'img2.png', ?, ?, 'ACCEPTED', 'i1')",
            (str(raw) + ".2", "z" * 64),
        )
        c.execute("INSERT INTO predictions (id, image_id, raw_mask_rle, measurements) VALUES ('p1', 'i1', '{}', '{}')")
    return db_path


def _run_init_twice(tmp_path, db_path):
    env = {k: v for k, v in os.environ.items() if k != "DATABASE_URL"}
    env.update(APP_DB_PATH=str(db_path), APP_DATA_DIR=str(tmp_path / "data"), PYTHONPATH=str(GOC_DU_AN))
    script = "from backend.db import database; database.init_db(); database.init_db(); print('INIT_OK')"
    proc = subprocess.run([sys.executable, "-c", script], env=env, capture_output=True, text=True)
    assert proc.returncode == 0 and "INIT_OK" in proc.stdout, proc.stdout + proc.stderr


def test_legacy_db_folds_and_drops_file_hash_keeping_children(tmp_path):
    digest = hashlib.sha256(b"legacy-image-bytes").hexdigest()
    db_path = _legacy_db(tmp_path, file_hash=digest, sha=None)
    _run_init_twice(tmp_path, db_path)
    with sqlite3.connect(db_path) as c:
        columns = {row[1] for row in c.execute("PRAGMA table_info(images)")}
        assert "file_hash" not in columns
        assert c.execute("SELECT source_content_sha256 FROM images WHERE id='i1'").fetchone() == (digest,)
        assert c.execute("SELECT replaces_image_id FROM images WHERE id='i2'").fetchone() == ("i1",)
        assert c.execute("SELECT image_id FROM predictions WHERE id='p1'").fetchone() == ("i1",)
        assert c.execute("PRAGMA foreign_key_check").fetchall() == []
        assert c.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        table_sql = c.execute("SELECT sql FROM sqlite_master WHERE name='images'").fetchone()[0]
        assert "file_hash" not in table_sql


def test_legacy_db_with_conflicting_hashes_keeps_file_hash_untouched(tmp_path):
    db_path = _legacy_db(tmp_path, file_hash="a" * 64, sha="b" * 64)
    _run_init_twice(tmp_path, db_path)
    with sqlite3.connect(db_path) as c:
        assert c.execute("SELECT file_hash, source_content_sha256 FROM images WHERE id='i1'").fetchone() == (
            "a" * 64,
            "b" * 64,
        )
