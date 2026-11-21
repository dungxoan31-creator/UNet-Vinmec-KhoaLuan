import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from backend.db import database


@pytest.mark.parametrize("mismatch", [False, True])
def test_upgrade_legacy_active_learning_queue(mismatch):
    engine = create_engine("sqlite://")
    try:
        database.Base.metadata.create_all(engine)
        with engine.begin() as conn:
            conn.exec_driver_sql(
                "INSERT INTO studies (id, study_date, status, ovary_side, contralateral_status, review_revision) "
                "VALUES ('study', '2026-11-19', 'WAITING', 'UNKNOWN', 'UNKNOWN', 0)"
            )
            conn.exec_driver_sql(
                "INSERT INTO images (id, study_id, filename, raw_path) "
                "VALUES ('image', 'study', 'image.png', 'image.png')"
            )
            conn.exec_driver_sql(
                "INSERT INTO reviews (id, image_id, doctor_action, verified_mask_rle) "
                "VALUES ('review', 'image', 'MODIFIED', '{}')"
            )
            conn.exec_driver_sql("DROP TABLE active_learning_queue")
            conn.exec_driver_sql("""
                CREATE TABLE active_learning_queue (
                    review_id VARCHAR(36) NOT NULL PRIMARY KEY,
                    study_id VARCHAR(36) NOT NULL,
                    image_id VARCHAR(36) NOT NULL,
                    prediction_id VARCHAR(36),
                    sample JSON NOT NULL,
                    created_at DATETIME NOT NULL,
                    FOREIGN KEY (review_id) REFERENCES reviews(id) ON DELETE CASCADE,
                    FOREIGN KEY (study_id) REFERENCES studies(id) ON DELETE CASCADE,
                    FOREIGN KEY (image_id) REFERENCES images(id) ON DELETE CASCADE
                )
            """)
            conn.exec_driver_sql("CREATE INDEX ix_active_learning_queue_study_id ON active_learning_queue(study_id)")
            conn.exec_driver_sql("CREATE INDEX ix_active_learning_queue_image_id ON active_learning_queue(image_id)")
            conn.exec_driver_sql(
                "CREATE VIEW hinh_anh AS\nSELECT id AS ma_anh,\n    file_path AS duong_dan_tep\nFROM images"
            )
            conn.exec_driver_sql(
                "CREATE TRIGGER hinh_anh_read_only INSTEAD OF UPDATE ON hinh_anh "
                "BEGIN SELECT RAISE(ABORT, 'read only'); END"
            )
            conn.exec_driver_sql(
                "INSERT INTO active_learning_queue VALUES (?, ?, ?, ?, ?, ?)",
                (
                    "review",
                    "study",
                    "image",
                    "unexpected" if mismatch else None,
                    '{"model_version": "model-a"}',
                    "2026-11-19 10:30:00",
                ),
            )

        if mismatch:
            with pytest.raises(RuntimeError, match="active_learning_queue.*disagree"):
                with engine.begin() as conn:
                    conn.exec_driver_sql("BEGIN IMMEDIATE")
                    database._normalize_active_learning_queue(conn)
            with engine.connect() as conn:
                assert (
                    conn.exec_driver_sql("SELECT prediction_id FROM active_learning_queue").scalar_one() == "unexpected"
                )
            return

        for _ in range(2):
            with engine.begin() as conn:
                conn.exec_driver_sql("BEGIN IMMEDIATE")
                database._repair_legacy_image_view(conn)
                database._normalize_active_learning_queue(conn)
                assert [row[1] for row in conn.exec_driver_sql("PRAGMA table_info(active_learning_queue)")] == [
                    "review_id",
                    "sample",
                    "created_at",
                ]
                assert conn.exec_driver_sql("PRAGMA foreign_key_check(active_learning_queue)").all() == []
                assert conn.exec_driver_sql("SELECT duong_dan_tep FROM hinh_anh").scalar_one() == "image.png"
                assert (
                    conn.exec_driver_sql(
                        "SELECT name FROM sqlite_schema WHERE type = 'trigger' AND tbl_name = 'hinh_anh'"
                    ).scalar_one()
                    == "hinh_anh_read_only"
                )
                assert conn.exec_driver_sql("SELECT sample FROM active_learning_queue").scalar_one() == (
                    '{"model_version": "model-a"}'
                )

        with Session(engine) as session:
            queue = session.query(database.ActiveLearningQueueModel).filter_by(study_id="study").one()
            assert (queue.image_id, queue.prediction_id) == ("image", None)
            assert queue.sample == {"model_version": "model-a"}
            assert queue.created_at.isoformat() == "2026-11-19T10:30:00"
            assert session.query(database.ImageModel.duong_dan_tep).scalar() == "image.png"

        with engine.begin() as conn:
            conn.exec_driver_sql("DELETE FROM reviews WHERE id = 'review'")
            assert conn.exec_driver_sql("SELECT COUNT(*) FROM active_learning_queue").scalar_one() == 0
    finally:
        engine.dispose()


def test_legacy_patient_codes_are_uniquely_indexed_without_rewriting_values():
    from sqlalchemy.exc import IntegrityError

    engine = create_engine("sqlite://")
    try:
        database.Base.metadata.create_all(engine)
        with engine.begin() as conn:
            conn.exec_driver_sql("DROP INDEX ix_patient_directory_patient_code")
            conn.exec_driver_sql(
                "INSERT INTO facilities (id, facility_code, name, is_active) VALUES ('f', 'F', 'Facility', true)"
            )
            conn.exec_driver_sql(
                "INSERT INTO patient_directory (id, facility_id, display_name, patient_code, created_at, updated_at) "
                "VALUES ('entry', 'f', 'Name', 'CODE', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
            )
            database._ensure_operational_indexes(conn)
            database._ensure_operational_indexes(conn)
            assert conn.exec_driver_sql("SELECT patient_code FROM patient_directory").scalar_one() == "CODE"
            with pytest.raises(IntegrityError, match="patient_directory.patient_code"):
                conn.exec_driver_sql(
                    "INSERT INTO patient_directory (id, facility_id, display_name, patient_code, created_at, updated_at) "
                    "VALUES ('another', 'f', 'Other', 'CODE', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
                )
    finally:
        engine.dispose()
