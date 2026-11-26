"""Offline migrations for region_cdss_assessments and images.dataset_split/is_empty_mask."""

import sqlite3
from pathlib import Path

import pytest

MIGRATIONS = Path(__file__).resolve().parents[1] / "backend" / "db" / "migrations"


def _sql(name: str) -> str:
    return (MIGRATIONS / f"20261122_{name}").read_text(encoding="utf-8")


def _columns(connection, table):
    return [row[1] for row in connection.execute(f"PRAGMA table_info({table})")]


def _images_db():
    connection = sqlite3.connect(":memory:")
    connection.executescript(
        """
        CREATE TABLE images (id TEXT PRIMARY KEY, study_id TEXT, raw_path TEXT, laterality TEXT, width INT,
            height INT, pixel_spacing_mm FLOAT, is_empty_mask BOOLEAN, dataset_split VARCHAR(20), created_at DATETIME);
        INSERT INTO images VALUES ('i1', 's1', 'p', 'L', 1, 1, NULL, NULL, NULL, NULL), ('i2', 's1', 'p', 'R', 1, 1, NULL, NULL, NULL, NULL);
        CREATE VIEW hinh_anh AS SELECT id AS ma_anh, dataset_split AS tap_du_lieu FROM images;
        """
    )
    return connection


def test_image_dataset_columns_retirement_round_trips_empty_metadata():
    with _images_db() as connection:
        connection.executescript(_sql("image_dataset_columns_retirement.up.sql"))
        assert "dataset_split" not in _columns(connection, "images")
        assert "is_empty_mask" not in _columns(connection, "images")
        assert _columns(connection, "hinh_anh") == [
            "ma_anh", "ma_ca", "duong_dan_tep", "ben_buong_trung", "chieu_rong", "chieu_cao",
            "ty_le_diem_anh_mm", "thoi_diem_tao",
        ]
        assert connection.execute("SELECT count(*) FROM images").fetchone()[0] == 2
        connection.executescript(_sql("image_dataset_columns_retirement.down.sql"))
        assert {"dataset_split", "is_empty_mask"} <= set(_columns(connection, "images"))
        assert "tap_du_lieu" in _columns(connection, "hinh_anh")
        assert connection.execute(
            "SELECT count(*) FROM images WHERE dataset_split IS NOT NULL OR is_empty_mask IS NOT NULL"
        ).fetchone()[0] == 0


@pytest.mark.parametrize(
    "update",
    ["dataset_split = 'TRAIN'", "dataset_split = 'TEST'", "is_empty_mask = 0", "is_empty_mask = 1"],
)
def test_image_dataset_columns_retirement_aborts_on_any_recorded_value(update):
    connection = _images_db()
    connection.execute(f"UPDATE images SET {update} WHERE id = 'i2'")
    connection.commit()
    with pytest.raises(sqlite3.IntegrityError):
        connection.executescript(_sql("image_dataset_columns_retirement.up.sql"))
    connection.rollback()
    assert {"dataset_split", "is_empty_mask"} <= set(_columns(connection, "images"))


def _cdss_db(rows):
    connection = sqlite3.connect(":memory:")
    connection.executescript(
        "CREATE TABLE region_assignment_batches (request_id TEXT PRIMARY KEY);"
        "CREATE TABLE studies (id TEXT PRIMARY KEY); CREATE TABLE images (id TEXT PRIMARY KEY);"
        "CREATE TABLE reviews (id TEXT PRIMARY KEY); CREATE TABLE region_caliper_events (request_id TEXT PRIMARY KEY);"
    )
    connection.executescript(_sql("region_cdss_retirement.down.sql"))
    for i in range(rows):
        connection.execute(
            "INSERT INTO region_cdss_assessments VALUES (?, 'a', 's', 'i', 'r', 'g', 1, 'm', 1, '{}', '{}', NULL, NULL, '{}', 'x', 'h', 'now')",
            (str(i),),
        )
    connection.commit()
    return connection


def test_region_cdss_retirement_drops_empty_table_and_restores_it():
    connection = _cdss_db(0)
    connection.executescript(_sql("region_cdss_retirement.up.sql"))
    assert not connection.execute("SELECT 1 FROM sqlite_master WHERE name LIKE '%region_cdss%'").fetchone()
    connection.executescript(_sql("region_cdss_retirement.down.sql"))
    assert "ix_region_cdss_history" in {row[1] for row in connection.execute("PRAGMA index_list(region_cdss_assessments)")}


def test_region_cdss_retirement_aborts_when_rows_exist():
    connection = _cdss_db(1)
    with pytest.raises(sqlite3.IntegrityError):
        connection.executescript(_sql("region_cdss_retirement.up.sql"))
    connection.rollback()
    assert connection.execute("SELECT count(*) FROM region_cdss_assessments").fetchone()[0] == 1
