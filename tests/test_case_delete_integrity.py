"""Deleting a case must keep database and upload cleanup recoverable."""

import importlib
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.app.routers import cases
from backend.db.database import (
    ActiveLearningQueueModel,
    AuditLogModel,
    Base,
    ImageModel,
    NotificationModel,
    PatientModel,
    PredictionModel,
    ReviewModel,
    StudyModel,
    UIEventModel,
    UserModel,
)


def _co_so_du_lieu_ca_benh(tmp_path, danh_sach_duong_dan_anh, monkeypatch):
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir(exist_ok=True)
    monkeypatch.setattr(cases, "UPLOAD_DIR", str(upload_dir), raising=False)
    from backend.services import review_service

    monkeypatch.setattr(
        review_service,
        "ACTIVE_LEARNING_QUEUE_PATH",
        tmp_path / "runtime-active-learning.jsonl",
    )
    monkeypatch.setattr(
        review_service,
        "_LEGACY_ACTIVE_LEARNING_QUEUE_PATH",
        tmp_path / "legacy-active-learning.jsonl",
    )

    engine = create_engine(f"sqlite:///{tmp_path / 'case-delete.sqlite3'}")
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine, autoflush=False)
    with sessions() as db:
        benh_nhan = PatientModel(id="patient-1", anonymized_pid="PID-1")
        study = StudyModel(id="study-1", patient=benh_nhan, study_date="2026-10-18")
        db.add(study)
        db.flush()
        for index, duong_dan in enumerate(danh_sach_duong_dan_anh):
            db.add(
                ImageModel(
                    id=f"image-{index}",
                    study_id=study.id,
                    filename=Path(duong_dan).name,
                    raw_path=str(duong_dan),
                )
            )
        db.commit()
    return engine, sessions, "study-1"


def _xoa_ca_benh(ma_ca_chup, db):
    return cases.delete_case(
        ma_ca_chup,
        current_user=SimpleNamespace(username="test-admin", role="ADMIN", is_global_admin=True, facility_id=None),
        db=db,
    )


def test_delete_rejects_locked_case(tmp_path, monkeypatch):
    engine, sessions, study_id = _co_so_du_lieu_ca_benh(tmp_path, [], monkeypatch)
    with sessions() as db:
        db.get(StudyModel, study_id).status = "LOCKED"
        db.commit()
        with pytest.raises(HTTPException) as error:
            _xoa_ca_benh(study_id, db)
        assert error.value.status_code == 409
        assert db.get(StudyModel, study_id).status == "LOCKED"
    engine.dispose()


def test_delete_draft_preserves_assignment_notification(tmp_path, monkeypatch):
    engine, sessions, study_id = _co_so_du_lieu_ca_benh(tmp_path, [], monkeypatch)
    try:
        with sessions() as db:
            db.add(UserModel(id="doctor", username="doctor", full_name="Test Doctor", role="DOCTOR"))
            db.flush()
            db.add(
                NotificationModel(
                    id="assignment-notification",
                    recipient_id="doctor",
                    study_id=study_id,
                    event_type="CASE_ASSIGNED",
                    title="Draft assignment",
                    message="Synthetic notification",
                )
            )
            db.commit()
            assert _xoa_ca_benh(study_id, db)["status"] == "SUCCESS"
            assert db.get(NotificationModel, "assignment-notification").study_id is None
    finally:
        engine.dispose()


def test_delete_preserves_case_and_upload_when_database_commit_fails(tmp_path, monkeypatch):
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir()
    anh = upload_dir / "image.png"
    anh.write_bytes(b"image")
    engine, sessions, study_id = _co_so_du_lieu_ca_benh(tmp_path, [anh], monkeypatch)
    from backend.services import review_service

    runtime_queue = tmp_path / "runtime-active-learning.jsonl"
    legacy_queue = tmp_path / "legacy-active-learning.jsonl"
    sample = '{"image_id":"image-0","actor_id":"doctor"}\n'
    runtime_queue.write_text(sample, encoding="utf-8")
    legacy_queue.write_text(sample, encoding="utf-8")
    monkeypatch.setattr(review_service, "ACTIVE_LEARNING_QUEUE_PATH", runtime_queue)
    monkeypatch.setattr(review_service, "_LEGACY_ACTIVE_LEARNING_QUEUE_PATH", legacy_queue)
    try:
        with sessions() as db:

            def fail_commit():
                raise RuntimeError("simulated commit failure")

            monkeypatch.setattr(db, "commit", fail_commit)
            with pytest.raises(RuntimeError, match="commit failure"):
                _xoa_ca_benh(study_id, db)
            db.rollback()

        with sessions() as db:
            assert db.get(StudyModel, study_id) is not None
            assert db.query(ImageModel).filter(ImageModel.study_id == study_id).count() == 1
            assert db.query(AuditLogModel).filter(AuditLogModel.action_type == "CLINICAL_CASE_DELETE").count() == 0
        assert anh.exists()
        assert runtime_queue.read_text(encoding="utf-8") == sample
        assert legacy_queue.read_text(encoding="utf-8") == sample
    finally:
        engine.dispose()


def test_delete_rollback_failure_does_not_mask_uncommitted_commit_error(tmp_path, monkeypatch):
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir()
    anh = upload_dir / "image.png"
    anh.write_bytes(b"image")
    engine, sessions, study_id = _co_so_du_lieu_ca_benh(tmp_path, [anh], monkeypatch)
    try:
        with sessions() as db:

            def fail_commit():
                raise RuntimeError("simulated commit failure")

            def fail_rollback():
                raise RuntimeError("simulated rollback failure")

            monkeypatch.setattr(db, "commit", fail_commit)
            monkeypatch.setattr(db, "rollback", fail_rollback)
            with pytest.raises(RuntimeError, match="simulated commit failure"):
                _xoa_ca_benh(study_id, db)

        with sessions() as db:
            assert db.get(StudyModel, study_id) is not None
            assert db.query(ImageModel).filter_by(study_id=study_id).count() == 1
            assert db.query(AuditLogModel).filter_by(action_type="CLINICAL_CASE_DELETE").count() == 0
        assert anh.exists()
    finally:
        engine.dispose()


def test_delete_commit_acknowledgement_failure_reconciles_persisted_delete(tmp_path, monkeypatch):
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir()
    anh = upload_dir / "image.png"
    anh.write_bytes(b"image")
    engine, sessions, study_id = _co_so_du_lieu_ca_benh(tmp_path, [anh], monkeypatch)
    from backend.services import review_service

    runtime_queue = tmp_path / "runtime-active-learning.jsonl"
    legacy_queue = tmp_path / "legacy-active-learning.jsonl"
    sample = '{"image_id":"image-0","actor_id":"doctor"}\n'
    runtime_queue.write_text(sample, encoding="utf-8")
    legacy_queue.write_text(sample, encoding="utf-8")
    monkeypatch.setattr(review_service, "ACTIVE_LEARNING_QUEUE_PATH", runtime_queue)
    monkeypatch.setattr(review_service, "_LEGACY_ACTIVE_LEARNING_QUEUE_PATH", legacy_queue)
    try:
        with sessions() as db:
            real_commit = db.commit

            def commit_then_lose_acknowledgement():
                real_commit()
                raise RuntimeError("simulated lost commit acknowledgement")

            def fail_rollback():
                raise RuntimeError("simulated rollback failure")

            monkeypatch.setattr(db, "commit", commit_then_lose_acknowledgement)
            monkeypatch.setattr(db, "rollback", fail_rollback)
            result = _xoa_ca_benh(study_id, db)

        assert result["status"] == "SUCCESS"
        assert result["active_learning_cleanup"] == "COMPLETE"
        assert result["file_cleanup"] == "COMPLETE"
        assert result["active_learning_cleanup"] == "COMPLETE"
        assert not anh.exists()
        assert runtime_queue.read_text(encoding="utf-8") == ""
        assert legacy_queue.read_text(encoding="utf-8") == ""
        assert not list(tmp_path.glob("*active-learning.jsonl.*.bak"))
        assert not list(tmp_path.glob("*active-learning.jsonl.*.tmp"))
        with sessions() as db:
            assert db.get(StudyModel, study_id) is None
            assert (
                db.query(AuditLogModel).filter_by(entity_id=study_id, action_type="CLINICAL_CASE_DELETE").count() == 1
            )
    finally:
        engine.dispose()


def test_delete_never_removes_file_outside_upload_directory(tmp_path, monkeypatch):
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir()
    external = tmp_path / "source.png"
    external.write_bytes(b"source")
    engine, sessions, study_id = _co_so_du_lieu_ca_benh(tmp_path, [external], monkeypatch)
    try:
        with sessions() as db:
            result = _xoa_ca_benh(study_id, db)
        assert result["status"] == "SUCCESS"
        assert external.exists()
        with sessions() as db:
            pending_model = getattr(importlib.import_module("backend.db.database"), "PendingFileDeletionModel")
            assert db.query(pending_model).count() == 0
    finally:
        engine.dispose()


def test_delete_removes_owned_upload_after_database_commit(tmp_path, monkeypatch):
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir()
    anh = upload_dir / "image.png"
    anh.write_bytes(b"image")
    engine, sessions, study_id = _co_so_du_lieu_ca_benh(tmp_path, [anh], monkeypatch)
    try:
        with sessions() as db:
            result = _xoa_ca_benh(study_id, db)
        assert result["status"] == "SUCCESS"
        assert result["file_cleanup"] == "COMPLETE"
        assert not anh.exists()
        with sessions() as db:
            pending_model = getattr(importlib.import_module("backend.db.database"), "PendingFileDeletionModel")
            assert db.query(pending_model).count() == 0
    finally:
        engine.dispose()


def test_delete_preserves_active_learning_samples_for_reviewed_case(tmp_path, monkeypatch):
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir()
    anh = upload_dir / "reviewed.png"
    anh.write_bytes(b"reviewed image")
    engine, sessions, study_id = _co_so_du_lieu_ca_benh(tmp_path, [anh], monkeypatch)
    from backend.services import review_service

    runtime_queue = tmp_path / "runtime-active-learning.jsonl"
    legacy_queue = tmp_path / "legacy-active-learning.jsonl"
    runtime_queue.write_text(
        '{"image_id":"image-0","actor_id":"doctor"}\n{"image_id":"runtime-another-case-image","actor_id":"doctor"}\n',
        encoding="utf-8",
    )
    legacy_queue.write_text(
        '{"image_id":"image-0","actor_id":"doctor"}\n{"image_id":"another-case-image","actor_id":"doctor"}\n',
        encoding="utf-8",
    )
    monkeypatch.setattr(review_service, "ACTIVE_LEARNING_QUEUE_PATH", runtime_queue)
    monkeypatch.setattr(
        review_service,
        "_LEGACY_ACTIVE_LEARNING_QUEUE_PATH",
        legacy_queue,
    )
    try:
        with sessions() as db:
            ban_xem_xet = ReviewModel(
                id="review-0",
                image_id="image-0",
                prediction_id=None,
                doctor_action="MODIFIED",
                verified_mask_rle={"shape": [512, 512], "first_val": 0, "counts": [262144]},
            )
            db.add(ban_xem_xet)
            db.flush()
            db.add(
                ActiveLearningQueueModel(
                    review_id=ban_xem_xet.id,
                    study_id=study_id,
                    image_id="image-0",
                    prediction_id=None,
                    sample={"image_id": "image-0", "actor_id": "doctor"},
                )
            )
            db.commit()
            assert db.query(ActiveLearningQueueModel).count() == 1

        with sessions() as db:
            with pytest.raises(HTTPException) as error:
                _xoa_ca_benh(study_id, db)
            assert error.value.status_code == 409

        with sessions() as db:
            assert db.query(ActiveLearningQueueModel).count() == 1
            assert db.query(ReviewModel).count() == 1
        assert legacy_queue.read_text(encoding="utf-8").splitlines() == [
            '{"image_id":"image-0","actor_id":"doctor"}',
            '{"image_id":"another-case-image","actor_id":"doctor"}',
        ]
        assert runtime_queue.read_text(encoding="utf-8").splitlines() == [
            '{"image_id":"image-0","actor_id":"doctor"}',
            '{"image_id":"runtime-another-case-image","actor_id":"doctor"}',
        ]
        assert anh.exists()
    finally:
        engine.dispose()


def test_delete_rolls_back_if_active_learning_export_cleanup_fails(tmp_path, monkeypatch):
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir()
    anh = upload_dir / "reviewed.png"
    anh.write_bytes(b"reviewed image")
    engine, sessions, study_id = _co_so_du_lieu_ca_benh(tmp_path, [anh], monkeypatch)
    from backend.services import review_service

    runtime_queue = tmp_path / "runtime-active-learning.jsonl"
    legacy_queue = tmp_path / "legacy-active-learning.jsonl"
    sample = '{"image_id":"image-0","actor_id":"doctor"}\n'
    runtime_queue.write_text(sample, encoding="utf-8")
    legacy_queue.write_text(sample, encoding="utf-8")
    monkeypatch.setattr(review_service, "ACTIVE_LEARNING_QUEUE_PATH", runtime_queue)
    monkeypatch.setattr(
        review_service,
        "_LEGACY_ACTIVE_LEARNING_QUEUE_PATH",
        legacy_queue,
    )
    real_replace = review_service.os.replace

    def fail_legacy_replace(source, destination):
        if Path(destination) == legacy_queue:
            raise PermissionError("simulated legacy export lock")
        return real_replace(source, destination)

    try:
        monkeypatch.setattr(review_service.os, "replace", fail_legacy_replace)
        with sessions() as db:
            with pytest.raises(HTTPException) as error:
                _xoa_ca_benh(study_id, db)
            assert error.value.status_code == 503
            assert "linked review export cleanup" in error.value.detail

        with sessions() as db:
            assert db.get(StudyModel, study_id) is not None
            assert db.query(ImageModel).filter_by(study_id=study_id).count() == 1
            assert db.query(AuditLogModel).filter_by(action_type="CLINICAL_CASE_DELETE").count() == 0
        assert anh.exists()
        assert runtime_queue.read_text(encoding="utf-8") == sample
        assert legacy_queue.read_text(encoding="utf-8") == sample
    finally:
        engine.dispose()


def test_delete_records_retry_when_owned_upload_cannot_be_removed(tmp_path, monkeypatch):
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir()
    anh = upload_dir / "locked-image.png"
    anh.write_bytes(b"image")
    engine, sessions, study_id = _co_so_du_lieu_ca_benh(tmp_path, [anh], monkeypatch)
    real_unlink = Path.unlink

    def deny_image_unlink(path, *args, **kwargs):
        if path == anh.resolve():
            raise PermissionError("file is locked")
        return real_unlink(path, *args, **kwargs)

    try:
        monkeypatch.setattr(Path, "unlink", deny_image_unlink)
        with sessions() as db:
            result = _xoa_ca_benh(study_id, db)

        assert result["status"] == "SUCCESS"
        assert result["file_cleanup"] == "PENDING"
        assert anh.exists()
        with sessions() as db:
            assert db.get(StudyModel, study_id) is None
            pending_model = getattr(importlib.import_module("backend.db.database"), "PendingFileDeletionModel")
            pending = db.query(pending_model).one()
            assert pending.relative_path == anh.relative_to(upload_dir).as_posix()

        monkeypatch.setattr(Path, "unlink", real_unlink)
        deletion_service = importlib.import_module("backend.services.file_deletion_service")
        with sessions() as db:
            deletion_service.retry_pending_file_deletions(db, upload_dir)

        assert not anh.exists()
        with sessions() as db:
            assert db.query(pending_model).count() == 0
    finally:
        engine.dispose()


def test_retry_rejects_database_paths_outside_upload_root(tmp_path):
    database = importlib.import_module("backend.db.database")
    deletion_service = importlib.import_module("backend.services.file_deletion_service")
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir()
    external = tmp_path / "source.png"
    external.write_bytes(b"source")
    engine = create_engine(f"sqlite:///{tmp_path / 'retry-path.sqlite3'}")
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine, autoflush=False)
    try:
        with sessions() as db:
            db.add(database.PendingFileDeletionModel(id="bad-path", relative_path="../source.png"))
            db.commit()
            deletion_service.retry_pending_file_deletions(db, upload_dir)
            assert db.query(database.PendingFileDeletionModel).count() == 1
        assert external.exists()
    finally:
        engine.dispose()


def test_retry_is_idempotent_when_outbox_commit_fails_after_unlink(tmp_path):
    database = importlib.import_module("backend.db.database")
    deletion_service = importlib.import_module("backend.services.file_deletion_service")
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir()
    anh = upload_dir / "retry-image.png"
    anh.write_bytes(b"image")
    engine = create_engine(f"sqlite:///{tmp_path / 'retry-commit.sqlite3'}")
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine, autoflush=False)
    try:
        with sessions() as db:
            db.add(database.PendingFileDeletionModel(id="retry-image", relative_path=anh.name))
            db.commit()

        with sessions() as db:
            real_commit = db.commit

            def fail_commit():
                raise RuntimeError("simulated outbox commit failure")

            db.commit = fail_commit
            assert deletion_service.retry_pending_file_deletions(db, upload_dir) is True
            assert not anh.exists()
            db.commit = real_commit

        with sessions() as db:
            assert deletion_service.retry_pending_file_deletions(db, upload_dir) is False
            assert db.query(database.PendingFileDeletionModel).count() == 0
        assert not anh.exists()
    finally:
        engine.dispose()


def test_delete_case_preserves_review_batches_referenced_by_hitl_sessions(tmp_path, monkeypatch):
    from backend.db.database import HITLSessionModel, ReviewBatchModel

    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir()
    engine, sessions, study_id = _co_so_du_lieu_ca_benh(tmp_path, [], monkeypatch)
    try:
        with sessions() as db:
            batch = ReviewBatchModel(
                id="batch-1",
                request_id="request-1",
                actor_id="doctor-1",
                study_id=study_id,
                request_hash="a" * 64,
                response_json={"reviews": []},
            )
            session = HITLSessionModel(
                id="session-1",
                study_id=study_id,
                actor_id="doctor-1",
                participant_code="tester-1",
                participant_role="clinician",
                data_origin="technical_fixture",
                review_batch_id=batch.id,
            )
            db.add(batch)
            db.flush()
            db.add(session)
            db.commit()
            session_id, batch_id = session.id, batch.id

            with pytest.raises(HTTPException) as error:
                _xoa_ca_benh(study_id, db)
            assert error.value.status_code == 409
            assert db.get(StudyModel, study_id) is not None
            assert db.get(HITLSessionModel, session_id) is not None
            assert db.get(ReviewBatchModel, batch_id) is not None
    finally:
        engine.dispose()


def test_delete_case_preserves_reviews_and_referenced_predictions(tmp_path, monkeypatch):
    upload_dir = tmp_path / "uploads"
    duong_dan_anh = upload_dir / "image.png"
    engine, sessions, study_id = _co_so_du_lieu_ca_benh(tmp_path, [duong_dan_anh], monkeypatch)
    duong_dan_anh.write_bytes(b"test image")
    try:
        with sessions() as db:
            du_doan = PredictionModel(
                id="prediction-1",
                image_id="image-0",
                raw_mask_rle={"size": [1, 1], "counts": [1]},
                measurements={},
            )
            db.add(du_doan)
            db.flush()
            ban_xem_xet = ReviewModel(
                id="review-1",
                image_id="image-0",
                prediction_id=du_doan.id,
                verified_mask_rle={"size": [1, 1], "counts": [1]},
            )
            db.add(ban_xem_xet)
            db.commit()
            ma_du_doan = du_doan.id
            ma_ban_xem_xet = ban_xem_xet.id

            with pytest.raises(HTTPException) as error:
                _xoa_ca_benh(study_id, db)
            assert error.value.status_code == 409
            assert db.get(StudyModel, study_id) is not None
            assert db.get(ImageModel, "image-0") is not None
            assert db.get(PredictionModel, ma_du_doan) is not None
            assert db.get(ReviewModel, ma_ban_xem_xet) is not None
        assert duong_dan_anh.exists()
    finally:
        engine.dispose()


def test_delete_case_removes_case_linked_ui_telemetry_before_study(tmp_path, monkeypatch):
    engine, sessions, study_id = _co_so_du_lieu_ca_benh(tmp_path, [], monkeypatch)
    try:
        with sessions() as db:
            db.add(
                UIEventModel(
                    id="event-1",
                    case_id=study_id,
                    user_id="test-admin",
                    event_type="case_open",
                    payload_json={"source": "synthetic-test"},
                    t_ms=1.0,
                )
            )
            db.commit()

            result = _xoa_ca_benh(study_id, db)

            assert result["status"] == "SUCCESS"
            assert db.get(StudyModel, study_id) is None
            assert db.query(UIEventModel).filter_by(case_id=study_id).count() == 0
            assert db.query(UIEventModel).filter_by(id="event-1").count() == 0
    finally:
        engine.dispose()
