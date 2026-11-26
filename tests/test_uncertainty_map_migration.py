from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker


def test_legacy_predictions_preserve_existing_heatmap_idempotently(tmp_path, monkeypatch):
    from backend.db import database

    db_path = tmp_path / "legacy-uncertainty-map.sqlite3"
    engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
    monkeypatch.setattr(database, "DB_PATH", str(db_path))
    monkeypatch.setattr(database, "engine", engine)
    monkeypatch.setattr(database, "SessionLocal", sessionmaker(bind=engine))
    monkeypatch.setenv("APP_PATIENT_PID_HMAC_SECRET", "uncertainty-map-migration-test-secret-2026")
    monkeypatch.delenv("APP_DOCTOR_PASSWORD", raising=False)
    monkeypatch.delenv("APP_ADMIN_PASSWORD", raising=False)

    database.Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add(database.PatientModel(id="patient-map", display_name="SYN-MAP-001", patient_code="SYN-MAP-001"))
        study = database.StudyModel(
            id="study-map",
            patient_id="patient-map",
            study_date="2026-10-24",
        )
        anh = database.ImageModel(
            id="image-map",
            study_id="study-map",
            filename="image-map.png",
            raw_path=str(tmp_path / "image-map.png"),
            laterality="L",
        )
        du_doan = database.PredictionModel(
            id="prediction-map",
            image_id="image-map",
            raw_mask_rle={"shape": [512, 512], "first_val": 0, "counts": [262144]},
            measurements={"has_lesion": False},
        )
        db.add_all([study, anh, du_doan])
        db.commit()

    with engine.begin() as connection:
        columns = {row[1] for row in connection.exec_driver_sql("PRAGMA table_info(ket_qua_ai)")}
        if "uncertainty_map_png" not in columns:
            connection.exec_driver_sql("ALTER TABLE ket_qua_ai ADD COLUMN uncertainty_map_png BLOB")
        connection.exec_driver_sql("UPDATE ket_qua_ai SET uncertainty_map_png=X'1234'")

    try:
        database.init_db()
        database.init_db()

        with engine.connect() as connection:
            assert connection.exec_driver_sql(
                "SELECT uncertainty_map_png FROM ket_qua_ai WHERE ket_qua_ai_id = 'prediction-map'"
            ).scalar_one() == bytes.fromhex("1234")
        with Session(engine) as db:
            stored = db.get(database.PredictionModel, "prediction-map")
            assert stored is not None
            assert "uncertainty_map_png" not in database.PredictionModel.__table__.columns
    finally:
        engine.dispose()
