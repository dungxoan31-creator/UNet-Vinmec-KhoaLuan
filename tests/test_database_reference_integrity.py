import sqlite3
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from backend.db.database import Base


def _co_so_du_lieu_moi(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'reference-integrity.sqlite3'}")
    Base.metadata.create_all(engine)
    with engine.begin() as connection:
        connection.execute(
            text("INSERT INTO co_so_y_te (co_so_y_te_id, ma_co_so_viet_tat, ten, kich_hoat) VALUES ('fac-1', 'FAC-1', 'Facility', 1)")
        )
        connection.execute(
            text("INSERT INTO benh_nhan (benh_nhan_id, ten_hien_thi, ma_benh_nhan, co_so_y_te_id) VALUES ('patient-1', 'pid-1', 'pid-1', 'fac-1')")
        )
        connection.execute(
            text(
                "INSERT INTO ca_kham "
                "(ca_kham_id, benh_nhan_id, ngay_kham, trang_thai_kham, ben_buong_trung, trang_thai_doi_ben, phien_ban_danh_gia, co_so_y_te_id) "
                "VALUES ('study-1', 'patient-1', '2026-10-21', 'WAITING', 'BOTH', 'NOT_VISUALIZED', 0, 'fac-1')"
            )
        )
        connection.execute(
            text(
                "INSERT INTO hinh_anh (hinh_anh_id, ca_kham_id, ten_tep, duong_dan_goc) VALUES "
                "('image-1', 'study-1', 'right.png', 'right.png'), "
                "('image-2', 'study-1', 'left.png', 'left.png')"
            )
        )
        connection.execute(
            text(
                "INSERT INTO ket_qua_ai (ket_qua_ai_id, hinh_anh_id, mat_na_rle_goc, thong_so_do_dac_json) "
                "VALUES ('prediction-1', 'image-1', '[]', '{}')"
            )
        )
        connection.execute(
            text(
                "INSERT INTO phien_tuong_tac "
                "(phien_tuong_tac_id, ca_kham_id, nguoi_thao_tac_id, vai_tro_nguoi_tham_gia, nguon_goc_du_lieu, trang_thai) "
                "VALUES ('session-1', 'study-1', 'doctor-1', 'clinician', 'live', 'IN_PROGRESS')"
            )
        )
    return engine


def _khang_dinh_loi_toan_ven(engine, sql, parameters):
    with pytest.raises(IntegrityError):
        with engine.begin() as connection:
            connection.execute(text(sql), parameters)


def test_region_caliper_removal_leaves_no_dangling_references(tmp_path):
    engine = _co_so_du_lieu_moi(tmp_path)
    try:
        with engine.begin() as connection:
            connection.exec_driver_sql(
                "INSERT INTO danh_gia (danh_gia_id, hinh_anh_id, hanh_dong_bac_si, mat_na_rle_xac_nhan) "
                "VALUES ('review-1', 'image-1', 'MODIFIED', '{}')"
            )
            connection.exec_driver_sql(
                "INSERT INTO nguoi_dung (nguoi_dung_id, ho_va_ten, kich_hoat, phien_ban_token) "
                "VALUES ('actor', 'Actor', 1, 1)"
            )
            connection.exec_driver_sql("""
                INSERT INTO dot_gan_vung
                    (dot_gan_vung_id, danh_gia_id, nguoi_thao_tac_id, ma_bam_yeu_cau, phien_ban_danh_gia, du_lieu_phan_hoi_json, tao_luc)
                VALUES ('assignment', 'review-1', 'actor', 'hash', 1, '{}', CURRENT_TIMESTAMP)
            """)
            connection.exec_driver_sql("""
                INSERT INTO su_kien_do_vung
                    (su_kien_do_vung_id, dot_gan_vung_id, vung_id,
                     ma_bam_mat_na_sha256, nhan, phien_ban_do, toa_do_diem_json,
                     duong_kinh_pixel, nguon_hieu_chuan, ma_bam_hieu_chuan, nguoi_thao_tac_id, ma_bam_yeu_cau, tao_luc)
                VALUES ('caliper', 'assignment', 'region', 'mask', 'D1', 1,
                        '[]', 42, 'NONE', 'spacing', 'actor', 'hash', CURRENT_TIMESTAMP)
            """)
            connection.exec_driver_sql("DELETE FROM su_kien_do_vung WHERE su_kien_do_vung_id = 'caliper'")
            assert connection.exec_driver_sql("PRAGMA foreign_key_check").all() == []
    finally:
        engine.dispose()


def test_image_quality_status_defaults_at_the_database_boundary(tmp_path):
    engine = _co_so_du_lieu_moi(tmp_path)
    try:
        with engine.connect() as connection:
            statuses = connection.execute(text("SELECT trang_thai_chat_luong FROM hinh_anh ORDER BY hinh_anh_id")).scalars().all()
        assert statuses == ["PENDING_REVIEW", "PENDING_REVIEW"]
    finally:
        engine.dispose()


@pytest.mark.parametrize(
    ("image_id", "prediction_id"),
    [("image-1", "missing-prediction"), ("image-2", "prediction-1")],
    ids=["missing-prediction", "prediction-from-other-image"],
)
def test_review_prediction_reference_must_match_image(tmp_path, image_id, prediction_id):
    engine = _co_so_du_lieu_moi(tmp_path)
    try:
        _khang_dinh_loi_toan_ven(
            engine,
            "INSERT INTO danh_gia (danh_gia_id, hinh_anh_id, ket_qua_ai_id, hanh_dong_bac_si, mat_na_rle_xac_nhan) "
            "VALUES (:id, :image_id, :prediction_id, 'ACCEPTED_RAW', '[]')",
            {"id": str(uuid4()), "image_id": image_id, "prediction_id": prediction_id},
        )
    finally:
        engine.dispose()


def test_review_may_have_no_prediction_reference(tmp_path):
    engine = _co_so_du_lieu_moi(tmp_path)
    try:
        with engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO danh_gia (danh_gia_id, hinh_anh_id, ket_qua_ai_id, hanh_dong_bac_si, mat_na_rle_xac_nhan) "
                    "VALUES (:id, 'image-1', NULL, 'ACCEPTED_RAW', '[]')"
                ),
                {"id": str(uuid4())},
            )
    finally:
        engine.dispose()


@pytest.mark.parametrize("invalid_action", ["CONFIRMED", "REJECTED", "", None])
def test_review_action_database_constraint_matches_api_contract(tmp_path, invalid_action):
    engine = _co_so_du_lieu_moi(tmp_path)
    try:
        with engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO danh_gia (danh_gia_id, hinh_anh_id, hanh_dong_bac_si, mat_na_rle_xac_nhan) "
                    "VALUES ('review-action', 'image-1', 'ACCEPTED_RAW', '[]')"
                )
            )

        _khang_dinh_loi_toan_ven(
            engine,
            "UPDATE danh_gia SET hanh_dong_bac_si = :action WHERE danh_gia_id = 'review-action'",
            {"action": invalid_action},
        )

        with engine.connect() as connection:
            action = connection.execute(
                text("SELECT hanh_dong_bac_si FROM danh_gia WHERE danh_gia_id = 'review-action'")
            ).scalar_one()
        assert action == "ACCEPTED_RAW"
    finally:
        engine.dispose()


def test_image_laterality_database_constraint_allows_only_right_left_or_null(tmp_path):
    engine = _co_so_du_lieu_moi(tmp_path)
    try:
        with engine.begin() as connection:
            connection.execute(text("UPDATE hinh_anh SET ben_ton_thuong = 'R' WHERE hinh_anh_id = 'image-1'"))
            connection.execute(text("UPDATE hinh_anh SET ben_ton_thuong = 'L' WHERE hinh_anh_id = 'image-2'"))

        _khang_dinh_loi_toan_ven(
            engine,
            "UPDATE hinh_anh SET ben_ton_thuong = 'B' WHERE hinh_anh_id = 'image-1'",
            {},
        )

        with engine.connect() as connection:
            laterality = connection.execute(text("SELECT ben_ton_thuong FROM hinh_anh ORDER BY hinh_anh_id")).scalars().all()
        assert laterality == ["R", "L"]
    finally:
        engine.dispose()


@pytest.mark.parametrize(
    ("field", "invalid_value"),
    [
        ("trang_thai_kham", "SIGNED"),
        ("ben_buong_trung", "UNKNOWN_SIDE"),
        ("trang_thai_doi_ben", "MALIGNANT"),
    ],
)
def test_study_clinical_context_database_constraints_match_api_and_workflow(tmp_path, field, invalid_value):
    engine = _co_so_du_lieu_moi(tmp_path)
    try:
        _khang_dinh_loi_toan_ven(
            engine,
            f"UPDATE ca_kham SET {field} = :value WHERE ca_kham_id = 'study-1'",
            {"value": invalid_value},
        )

        with engine.connect() as connection:
            study = connection.execute(
                text("SELECT trang_thai_kham, ben_buong_trung, trang_thai_doi_ben FROM ca_kham WHERE ca_kham_id = 'study-1'")
            ).one()
        assert tuple(study) == ("WAITING", "BOTH", "NOT_VISUALIZED")
    finally:
        engine.dispose()


def test_study_clinical_context_database_allows_explicit_unknown_side(tmp_path):
    engine = _co_so_du_lieu_moi(tmp_path)
    try:
        with engine.begin() as connection:
            connection.execute(text("UPDATE ca_kham SET ben_buong_trung = 'UNKNOWN' WHERE ca_kham_id = 'study-1'"))
            connection.execute(text("UPDATE ca_kham SET trang_thai_doi_ben = 'UNKNOWN' WHERE ca_kham_id = 'study-1'"))
        with engine.connect() as connection:
            context = connection.execute(
                text("SELECT ben_buong_trung, trang_thai_doi_ben FROM ca_kham WHERE ca_kham_id = 'study-1'")
            ).one()
        assert tuple(context) == ("UNKNOWN", "UNKNOWN")
    finally:
        engine.dispose()


def test_study_clinical_context_domains_match_api_contract():
    from backend.core.study_domains import (
        DANH_SACH_BEN_BUONG_TRUNG_CA_CHUP,
        DANH_SACH_TRANG_THAI_DOI_BEN,
    )
    from backend.schemas.schemas import CreateCaseRequest

    properties = CreateCaseRequest.model_json_schema()["properties"]
    assert set(properties["active_ovary_side"]["enum"]) == DANH_SACH_BEN_BUONG_TRUNG_CA_CHUP
    assert set(properties["contralateral_status"]["enum"]) == DANH_SACH_TRANG_THAI_DOI_BEN


def test_migration_extends_surgical_absence_check_without_losing_study_references(tmp_path):
    from backend.db.database import _migrate_study_contralateral_constraint

    connection = sqlite3.connect(tmp_path / "legacy-contralateral-check.sqlite3")
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("CREATE TABLE patients (id TEXT PRIMARY KEY)")
    connection.execute(
        "CREATE TABLE studies ("
        "id TEXT PRIMARY KEY, patient_id TEXT NOT NULL REFERENCES patients(id), "
        "status TEXT NOT NULL, ovary_side TEXT NOT NULL, contralateral_status TEXT NOT NULL, "
        "CONSTRAINT ck_studies_contralateral_status CHECK "
        "(contralateral_status IS NOT NULL AND contralateral_status IN "
        "('NOT_VISUALIZED', 'NORMAL', 'SUSPECTED', 'UNKNOWN')))"
    )
    connection.execute("CREATE TABLE images (id TEXT PRIMARY KEY, study_id TEXT NOT NULL REFERENCES studies(id))")
    connection.execute("CREATE INDEX idx_studies_patient_id ON studies(patient_id)")
    connection.execute("INSERT INTO patients VALUES ('patient-1')")
    connection.execute("INSERT INTO studies VALUES ('study-1', 'patient-1', 'PENDING', 'LEFT', 'UNKNOWN')")
    connection.execute("INSERT INTO images VALUES ('image-1', 'study-1')")
    connection.commit()

    try:
        assert _migrate_study_contralateral_constraint(connection) is True
        connection.execute("UPDATE studies SET contralateral_status = 'SURGICALLY_ABSENT' WHERE id = 'study-1'")
        assert connection.execute("SELECT id, patient_id, contralateral_status FROM studies").fetchall() == [
            ("study-1", "patient-1", "SURGICALLY_ABSENT")
        ]
        assert connection.execute("SELECT study_id FROM images").fetchall() == [("study-1",)]
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
        assert connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type='index' AND name='idx_studies_patient_id'"
        ).fetchone() == (1,)
    finally:
        connection.close()


@pytest.mark.parametrize(
    ("hinh_anh_id", "ket_qua_ai_id"),
    [
        ("missing-image", None),
        ("image-1", "missing-prediction"),
        ("image-2", "prediction-1"),
    ],
    ids=["missing-image", "missing-prediction", "prediction-from-other-image"],
)
def test_hitl_event_references_must_exist_and_match(tmp_path, hinh_anh_id, ket_qua_ai_id):
    engine = _co_so_du_lieu_moi(tmp_path)
    try:
        _khang_dinh_loi_toan_ven(
            engine,
            "INSERT INTO su_kien_tuong_tac "
            "(su_kien_tuong_tac_id, phien_tuong_tac_id, nhiem_vu_id, hinh_anh_id, ket_qua_ai_id, so_thu_tu, loai_su_kien, "
            "thoi_gian_client_utc, thoi_gian_troi_qua_ms, thoi_gian_phien_ms, ma_bam_payload, nguoi_thao_tac_id) "
            "VALUES (:id, 'session-1', :nhiem_vu_id, :hinh_anh_id, :ket_qua_ai_id, 1, "
            "'SESSION_START', '2026-10-21T00:00:00Z', 0, 0, 'hash', 'doctor-1')",
            {
                "id": str(uuid4()),
                "nhiem_vu_id": str(uuid4()),
                "hinh_anh_id": hinh_anh_id,
                "ket_qua_ai_id": ket_qua_ai_id,
            },
        )
    finally:
        engine.dispose()


def test_hitl_event_may_have_no_prediction_reference(tmp_path):
    engine = _co_so_du_lieu_moi(tmp_path)
    try:
        with engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO su_kien_tuong_tac "
                    "(su_kien_tuong_tac_id, phien_tuong_tac_id, nhiem_vu_id, hinh_anh_id, ket_qua_ai_id, so_thu_tu, loai_su_kien, "
                    "thoi_gian_client_utc, thoi_gian_troi_qua_ms, thoi_gian_phien_ms, ma_bam_payload, nguoi_thao_tac_id) "
                    "VALUES (:id, 'session-1', :nhiem_vu_id, 'image-1', NULL, 1, 'SESSION_START', "
                    "'2026-10-21T00:00:00Z', 0, 0, 'hash', 'doctor-1')"
                ),
                {"id": str(uuid4()), "nhiem_vu_id": str(uuid4())},
            )
    finally:
        engine.dispose()


@pytest.mark.parametrize(
    ("field", "invalid_value"),
    [
        ("vai_tro_nguoi_tham_gia", "administrator"),
        ("nguon_goc_du_lieu", "verified_clinical"),
        ("trang_thai", "SIGNED"),
    ],
)
def test_hitl_session_domain_database_constraints_match_api_and_state_machine(tmp_path, field, invalid_value):
    engine = _co_so_du_lieu_moi(tmp_path)
    try:
        _khang_dinh_loi_toan_ven(
            engine,
            f"UPDATE phien_tuong_tac SET {field} = :value WHERE phien_tuong_tac_id = 'session-1'",
            {"value": invalid_value},
        )

        with engine.connect() as connection:
            session = connection.execute(
                text("SELECT vai_tro_nguoi_tham_gia, nguon_goc_du_lieu, trang_thai FROM phien_tuong_tac WHERE phien_tuong_tac_id = 'session-1'")
            ).one()
        assert tuple(session) == ("clinician", "live", "IN_PROGRESS")
    finally:
        engine.dispose()


def test_hitl_session_domain_preserves_legacy_active_status(tmp_path):
    engine = _co_so_du_lieu_moi(tmp_path)
    try:
        with engine.begin() as connection:
            connection.execute(text("UPDATE phien_tuong_tac SET trang_thai = 'ACTIVE' WHERE phien_tuong_tac_id = 'session-1'"))
        with engine.connect() as connection:
            trang_thai = connection.execute(text("SELECT trang_thai FROM phien_tuong_tac WHERE phien_tuong_tac_id = 'session-1'")).scalar_one()
        assert trang_thai == "ACTIVE"
    finally:
        engine.dispose()


def test_hitl_session_domains_match_api_literal_contract():
    from backend.core.hitl_session_domains import (
        HITL_SESSION_DATA_ORIGINS,
        HITL_SESSION_ROLES,
    )
    from backend.schemas.schemas import HITLSessionRequest

    properties = HITLSessionRequest.model_json_schema()["properties"]
    assert set(properties["participant_role"]["enum"]) == HITL_SESSION_ROLES
    assert set(properties["data_origin"]["enum"]) == HITL_SESSION_DATA_ORIGINS


@pytest.mark.parametrize("invalid_event_type", ["OPENED", "", "session_start"])
def test_hitl_event_type_database_constraint_matches_api_contract(tmp_path, invalid_event_type):
    engine = _co_so_du_lieu_moi(tmp_path)
    try:
        with engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO su_kien_tuong_tac "
                    "(su_kien_tuong_tac_id, phien_tuong_tac_id, nhiem_vu_id, hinh_anh_id, ket_qua_ai_id, so_thu_tu, loai_su_kien, "
                    "thoi_gian_client_utc, thoi_gian_troi_qua_ms, thoi_gian_phien_ms, ma_bam_payload, nguoi_thao_tac_id) "
                    "VALUES ('event-type', 'session-1', 'task-1', 'image-1', NULL, "
                    "1, 'SESSION_START', '2026-10-21T00:00:00Z', 0, 0, 'hash', 'doctor-1')"
                )
            )

        _khang_dinh_loi_toan_ven(
            engine,
            "UPDATE su_kien_tuong_tac SET loai_su_kien = :loai_su_kien WHERE su_kien_tuong_tac_id = 'event-type'",
            {"loai_su_kien": invalid_event_type},
        )

        with engine.connect() as connection:
            loai_su_kien = connection.execute(
                text("SELECT loai_su_kien FROM su_kien_tuong_tac WHERE su_kien_tuong_tac_id = 'event-type'")
            ).scalar_one()
        assert loai_su_kien == "SESSION_START"
    finally:
        engine.dispose()


def test_hitl_event_cannot_link_image_from_another_study(tmp_path, monkeypatch):
    engine = _co_so_du_lieu_moi(tmp_path)
    database = _khoi_tao_engine(engine, tmp_path, monkeypatch, ten_tep_co_so_du_lieu="reference-integrity.sqlite3")
    try:
        database.init_db()
        _add_other_study_image(engine)

        _khang_dinh_loi_toan_ven(
            engine,
            "INSERT INTO su_kien_tuong_tac "
            "(su_kien_tuong_tac_id, phien_tuong_tac_id, nhiem_vu_id, hinh_anh_id, ket_qua_ai_id, so_thu_tu, loai_su_kien, "
            "thoi_gian_client_utc, thoi_gian_troi_qua_ms, thoi_gian_phien_ms, ma_bam_payload, nguoi_thao_tac_id) "
            "VALUES (:id, 'session-1', :nhiem_vu_id, 'image-3', NULL, 1, 'SESSION_START', "
            "'2026-10-21T00:00:00Z', 0, 0, 'hash', 'doctor-1')",
            {"id": str(uuid4()), "nhiem_vu_id": str(uuid4())},
        )
    finally:
        engine.dispose()


@pytest.mark.parametrize("target", ["event", "session", "image"])
def test_hitl_study_guard_prevents_invalidating_existing_events(tmp_path, monkeypatch, target):
    engine = _co_so_du_lieu_moi(tmp_path)
    database = _khoi_tao_engine(engine, tmp_path, monkeypatch, ten_tep_co_so_du_lieu="reference-integrity.sqlite3")
    try:
        with database.SessionLocal() as db:
            db.add(database.UserModel(
                id="doctor-1", email="guard-doctor@example.test", full_name="Synthetic Doctor",
                facility_id="fac-1", is_active=True,
            ))
            db.flush()
            db.add(database.UserRoleGrantModel(user_id="doctor-1", role="DOCTOR"))
            db.commit()
        database.init_db()
        _add_other_study_image(engine)
        with engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO su_kien_tuong_tac "
                    "(su_kien_tuong_tac_id, phien_tuong_tac_id, nhiem_vu_id, hinh_anh_id, ket_qua_ai_id, so_thu_tu, loai_su_kien, "
                    "thoi_gian_client_utc, thoi_gian_troi_qua_ms, thoi_gian_phien_ms, ma_bam_payload, nguoi_thao_tac_id) "
                    "VALUES ('guard-event', 'session-1', 'guard-task', 'image-1', NULL, "
                    "1, 'SESSION_START', '2026-10-21T00:00:00Z', 0, 0, 'hash', 'doctor-1')"
                )
            )

        updates = {
            "event": "UPDATE su_kien_tuong_tac SET hinh_anh_id = 'image-3' WHERE su_kien_tuong_tac_id = 'guard-event'",
            "session": "UPDATE phien_tuong_tac SET ca_kham_id = 'study-2' WHERE phien_tuong_tac_id = 'session-1'",
            "image": "UPDATE hinh_anh SET ca_kham_id = 'study-2' WHERE hinh_anh_id = 'image-1'",
        }
        _khang_dinh_loi_toan_ven(engine, updates[target], {})
    finally:
        engine.dispose()


def _add_other_study_image(engine):
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO benh_nhan (benh_nhan_id, ten_hien_thi, ma_benh_nhan, co_so_y_te_id) VALUES ('patient-2', 'pid-2', 'pid-2', 'fac-1')"
        ))
        connection.execute(
            text(
                "INSERT INTO ca_kham "
                "(ca_kham_id, benh_nhan_id, ngay_kham, trang_thai_kham, ben_buong_trung, trang_thai_doi_ben, phien_ban_danh_gia, co_so_y_te_id) "
                "VALUES ('study-2', 'patient-2', '2026-10-21', 'WAITING', 'BOTH', 'NOT_VISUALIZED', 0, 'fac-1')"
            )
        )
        connection.execute(
            text(
                "INSERT INTO hinh_anh (hinh_anh_id, ca_kham_id, ten_tep, duong_dan_goc) "
                "VALUES ('image-3', 'study-2', 'other.png', 'other.png')"
            )
        )


def test_partial_prediction_index_does_not_satisfy_composite_reference_key(tmp_path):
    from backend.db.database import _dam_bao_khoa_tham_chieu_du_doan

    engine = create_engine(f"sqlite:///{tmp_path / 'partial-prediction-key.sqlite3'}")
    try:
        with engine.begin() as connection:
            connection.exec_driver_sql("CREATE TABLE predictions (id VARCHAR(36) PRIMARY KEY, image_id VARCHAR(36))")
            connection.exec_driver_sql(
                "CREATE UNIQUE INDEX old_partial_prediction_key ON predictions(id, image_id) WHERE image_id IS NOT NULL"
            )
            _dam_bao_khoa_tham_chieu_du_doan(connection)

            indexes = connection.exec_driver_sql("PRAGMA index_list(predictions)").all()
            assert any(
                row[2]
                and not row[4]
                and [column[2] for column in connection.exec_driver_sql(f'PRAGMA index_info("{row[1]}")')]
                == ["id", "image_id"]
                for row in indexes
            )
    finally:
        engine.dispose()


def _co_so_du_lieu_cu(tmp_path, *, mismatched_review=False, cross_study_event=False):
    database_path = tmp_path / "legacy-reference-integrity.sqlite3"
    engine = create_engine(f"sqlite:///{database_path}")
    with sqlite3.connect(database_path) as raw_connection:
        legacy_schema = Path(__file__).parent / "fixtures" / "schema_pre_20261124.sql"
        raw_connection.executescript(legacy_schema.read_text(encoding="utf-8"))
        raw_connection.executescript(
            "DROP TABLE hitl_events; DROP TABLE reviews; DROP TABLE predictions;"
        )

    with engine.begin() as connection:
        connection.exec_driver_sql(
            "CREATE TABLE predictions ("
            "id VARCHAR(36) NOT NULL PRIMARY KEY, image_id VARCHAR(36) NOT NULL, "
            "model_version VARCHAR(100), inference_time_ms INTEGER, confidence_score FLOAT, iqa_score FLOAT, "
            "raw_mask_rle JSON NOT NULL, measurements JSON NOT NULL, provenance_json JSON, "
            "created_at DATETIME, uncertainty_map_png BLOB)"
        )
        connection.exec_driver_sql(
            "CREATE TABLE reviews ("
            "id VARCHAR(36) NOT NULL PRIMARY KEY, image_id VARCHAR(36) NOT NULL REFERENCES images(id), "
            "prediction_id VARCHAR(36), doctor_id VARCHAR(64), doctor_action VARCHAR(30), "
            "verified_mask_rle JSON NOT NULL, max_diameter_mm FLOAT, ortho_diameter_mm FLOAT, "
            "total_area_cm2 FLOAT, lesion_type VARCHAR(100), clinical_notes TEXT, "
            "time_spent_seconds INTEGER, hitl_feedback JSON, is_official_ground_truth BOOLEAN, created_at DATETIME)"
        )
        connection.exec_driver_sql(
            "CREATE TABLE hitl_events ("
            "id VARCHAR(36) NOT NULL PRIMARY KEY, event_id VARCHAR(36) NOT NULL UNIQUE, "
            "session_id VARCHAR(36) NOT NULL REFERENCES hitl_sessions(id), task_id VARCHAR(36) NOT NULL, "
            "image_id VARCHAR(36) NOT NULL, prediction_id VARCHAR(36), seq INTEGER NOT NULL, "
            "event_type VARCHAR(50) NOT NULL, client_utc VARCHAR(50) NOT NULL, elapsed_ms FLOAT NOT NULL, "
            "session_elapsed_ms FLOAT NOT NULL, payload_hash VARCHAR(64) NOT NULL, payload JSON, "
            "actor_id VARCHAR(64) NOT NULL, received_at DATETIME, UNIQUE(session_id, task_id, seq))"
        )
        connection.exec_driver_sql("CREATE INDEX ix_hitl_events_session_id ON hitl_events(session_id)")
        connection.exec_driver_sql("CREATE INDEX ix_hitl_events_task_id ON hitl_events(task_id)")
        connection.exec_driver_sql("CREATE UNIQUE INDEX ix_hitl_events_event_id ON hitl_events(event_id)")
        connection.exec_driver_sql(
            "INSERT INTO facilities (id, facility_code, name, is_active) VALUES ('fac-1', 'FAC-1', 'Facility', 1)"
        )
        connection.exec_driver_sql(
            "INSERT INTO patients (id, anonymized_pid, facility_id) VALUES ('patient-legacy-1', 'pid-1', 'fac-1')"
        )
        connection.exec_driver_sql(
            "INSERT INTO patient_directory (id, facility_id, display_name, version, is_active, patient_code, created_at, updated_at) "
            "VALUES ('patient-1', 'fac-1', 'pid-1', 1, 1, 'pid-1', '2026-10-21 00:00:00', '2026-10-21 00:00:00')"
        )
        connection.exec_driver_sql(
            "INSERT INTO studies "
            "(id, patient_id, patient_directory_id, study_date, status, report_status, ovary_side, contralateral_status, review_revision, facility_id) "
            "VALUES ('study-1', 'patient-legacy-1', 'patient-1', '2026-10-21', 'WAITING', 'PENDING', 'BOTH', 'NOT_VISUALIZED', 0, 'fac-1')"
        )
        connection.exec_driver_sql(
            "INSERT INTO images (id, study_id, filename, raw_path) VALUES "
            "('image-1', 'study-1', 'right.png', 'right.png'), "
            "('image-2', 'study-1', 'left.png', 'left.png')"
        )
        connection.exec_driver_sql(
            "INSERT INTO predictions (id, image_id, raw_mask_rle, measurements, uncertainty_map_png) "
            "VALUES ('prediction-1', 'image-1', '[]', '{}', X'1234')"
        )
        connection.exec_driver_sql(
            "INSERT INTO users (id, username, full_name, facility_id, is_active, email_verified, must_change_password, token_version) "
            "VALUES ('doctor-user', 'doctor-user', 'Synthetic doctor', 'fac-1', 1, 1, 0, 1)"
        )
        connection.exec_driver_sql(
            "INSERT INTO hitl_sessions "
            "(id, study_id, actor_id, participant_code, participant_role, data_origin, status) "
            "VALUES ('session-1', 'study-1', 'doctor-user', 'doctor-user', 'clinician', 'live', 'IN_PROGRESS')"
        )
        if cross_study_event:
            connection.exec_driver_sql(
                "INSERT INTO patients (id, anonymized_pid, facility_id) VALUES ('patient-legacy-2', 'pid-2', 'fac-1')"
            )
            connection.exec_driver_sql(
                "INSERT INTO patient_directory (id, facility_id, display_name, version, is_active, patient_code, created_at, updated_at) "
                "VALUES ('patient-2', 'fac-1', 'pid-2', 1, 1, 'pid-2', '2026-10-21 00:00:00', '2026-10-21 00:00:00')"
            )
            connection.exec_driver_sql(
                "INSERT INTO studies "
                "(id, patient_id, patient_directory_id, study_date, status, report_status, ovary_side, contralateral_status, review_revision, facility_id) "
                "VALUES ('study-2', 'patient-legacy-2', 'patient-2', '2026-10-21', 'WAITING', 'PENDING', 'BOTH', 'NOT_VISUALIZED', 0, 'fac-1')"
            )
            connection.exec_driver_sql(
                "INSERT INTO images (id, study_id, filename, raw_path) "
                "VALUES ('image-3', 'study-2', 'other.png', 'other.png')"
            )
        connection.exec_driver_sql(
            "INSERT INTO reviews (id, image_id, prediction_id, doctor_id, doctor_action, verified_mask_rle) "
            "VALUES ('review-1', ?, 'prediction-1', 'doctor-user', 'ACCEPTED_RAW', '[]')",
            ("image-2" if mismatched_review else "image-1",),
        )
        connection.exec_driver_sql(
            "INSERT INTO hitl_events "
            "(id, event_id, session_id, task_id, image_id, prediction_id, seq, event_type, "
            "client_utc, elapsed_ms, session_elapsed_ms, payload_hash, actor_id) "
            "VALUES ('event-1', 'event-key-1', 'session-1', 'task-1', ?, ?, "
            "1, 'SESSION_START', '2026-10-21T00:00:00Z', 0, 0, 'hash', 'doctor-user')",
            ("image-3" if cross_study_event else "image-1", None if cross_study_event else "prediction-1"),
        )
    return engine


def _khoi_tao_engine(engine, tmp_path, monkeypatch, ten_tep_co_so_du_lieu="legacy-reference-integrity.sqlite3"):
    from backend.db import database

    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / ten_tep_co_so_du_lieu))
    monkeypatch.setattr(database, "engine", engine)
    monkeypatch.setattr(database, "SessionLocal", sessionmaker(bind=engine))
    monkeypatch.delenv("APP_DOCTOR_PASSWORD", raising=False)
    monkeypatch.delenv("APP_ADMIN_PASSWORD", raising=False)
    return database


def test_init_db_refuses_pre_20261124_schema_without_changing_rows(tmp_path, monkeypatch):
    from backend.db.schema_normalization import LoiChuanHoa

    engine = _co_so_du_lieu_cu(tmp_path)
    database = _khoi_tao_engine(engine, tmp_path, monkeypatch)
    try:
        with pytest.raises(LoiChuanHoa, match="predates the 2026-11-24 normalization"):
            database.init_db()

        with engine.connect() as connection:
            assert connection.execute(text("SELECT id FROM reviews")).scalar_one() == "review-1"
            assert connection.execute(text("SELECT id FROM hitl_events")).scalar_one() == "event-1"
            assert connection.execute(text("SELECT id FROM predictions")).scalar_one() == "prediction-1"
            assert connection.execute(text("PRAGMA foreign_key_check")).all() == []

    finally:
        engine.dispose()


def test_init_db_refuses_pre_20261124_schema_with_cross_image_review_unchanged(tmp_path, monkeypatch):
    from backend.db.schema_normalization import LoiChuanHoa

    engine = _co_so_du_lieu_cu(tmp_path, mismatched_review=True)
    database = _khoi_tao_engine(engine, tmp_path, monkeypatch)
    try:
        with pytest.raises(LoiChuanHoa, match="predates the 2026-11-24 normalization"):
            database.init_db()

        with engine.connect() as connection:
            assert (
                connection.execute(text("SELECT image_id FROM reviews WHERE id = 'review-1'")).scalar_one() == "image-2"
            )
            assert connection.execute(text("PRAGMA foreign_key_check")).all() == []
    finally:
        engine.dispose()


def test_init_db_refuses_pre_20261124_schema_with_cross_study_event_unchanged(tmp_path, monkeypatch):
    from backend.db.schema_normalization import LoiChuanHoa

    engine = _co_so_du_lieu_cu(tmp_path, cross_study_event=True)
    database = _khoi_tao_engine(engine, tmp_path, monkeypatch)
    try:
        with pytest.raises(LoiChuanHoa, match="predates the 2026-11-24 normalization"):
            database.init_db()

        with engine.connect() as connection:
            assert (
                connection.execute(text("SELECT image_id FROM hitl_events WHERE id = 'event-1'")).scalar_one()
                == "image-3"
            )
            assert connection.execute(text("PRAGMA foreign_key_check")).all() == []
    finally:
        engine.dispose()


def test_init_db_rejects_existing_rows_that_violate_declared_foreign_keys(tmp_path, monkeypatch):
    engine = _co_so_du_lieu_moi(tmp_path)
    db_path = tmp_path / "reference-integrity.sqlite3"
    raw_connection = sqlite3.connect(db_path)
    try:
        raw_connection.execute("PRAGMA foreign_keys=OFF")
        raw_connection.execute(
            "INSERT INTO danh_gia (danh_gia_id, hinh_anh_id, ket_qua_ai_id, hanh_dong_bac_si, mat_na_rle_xac_nhan) "
            "VALUES ('legacy-bad-review', 'image-2', 'prediction-1', 'ACCEPTED_RAW', '[]')"
        )
        raw_connection.commit()
    finally:
        raw_connection.close()

    database = _khoi_tao_engine(engine, tmp_path, monkeypatch)
    try:
        with pytest.raises(RuntimeError, match="SQLite schema migration failed"):
            database.init_db()

        with engine.connect() as connection:
            assert (
                connection.execute(text("SELECT danh_gia_id FROM danh_gia WHERE danh_gia_id = 'legacy-bad-review'")).scalar_one()
                == "legacy-bad-review"
            )
            assert connection.execute(text("PRAGMA foreign_key_check(danh_gia)")).all()
    finally:
        engine.dispose()
