"""Pending file deletions recorded before retirement remain recoverable."""

import importlib

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.db.database import Base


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
