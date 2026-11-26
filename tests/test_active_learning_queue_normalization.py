import pytest
from sqlalchemy import create_engine

from backend.db import database


def test_active_learning_queue_is_retired_from_orm():
    assert not hasattr(database, "ActiveLearningQueueModel")
    assert "active_learning_queue" in database.RETIRED_TABLES
    assert "active_learning_queue" not in database.Base.metadata.tables


def test_legacy_patient_codes_are_uniquely_indexed_without_rewriting_values():
    from sqlalchemy.exc import IntegrityError

    engine = create_engine("sqlite://")
    try:
        database.Base.metadata.create_all(engine)
        with engine.begin() as conn:
            conn.exec_driver_sql(
                "INSERT INTO co_so_y_te (co_so_y_te_id, ma_co_so_viet_tat, ten, kich_hoat) VALUES ('f', 'F', 'Facility', true)"
            )
            conn.exec_driver_sql(
                "INSERT INTO benh_nhan (benh_nhan_id, co_so_y_te_id, ten_hien_thi, ma_benh_nhan, tao_luc, cap_nhat_luc) "
                "VALUES ('entry', 'f', 'Name', 'CODE', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
            )
            database._ensure_operational_indexes(conn)
            database._ensure_operational_indexes(conn)
            assert conn.exec_driver_sql("SELECT ma_benh_nhan FROM benh_nhan").scalar_one() == "CODE"
            with pytest.raises(IntegrityError, match="benh_nhan.ma_benh_nhan"):
                conn.exec_driver_sql(
                    "INSERT INTO benh_nhan (benh_nhan_id, co_so_y_te_id, ten_hien_thi, ma_benh_nhan, tao_luc, cap_nhat_luc) "
                    "VALUES ('another', 'f', 'Other', 'CODE', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
                )
    finally:
        engine.dispose()
