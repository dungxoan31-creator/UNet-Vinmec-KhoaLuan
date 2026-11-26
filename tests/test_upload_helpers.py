"""Characterization tests for helpers extracted from inference.upload_image."""

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from backend.app.routers import inference
from backend.db.database import Base, ImageModel, StudyModel


@pytest.fixture()
def db(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'helpers.db'}")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        session.add(StudyModel(id="study", study_date="2026-11-13", ovary_side="BOTH"))
        session.commit()
        yield session


def _image(i, laterality="L", **kw):
    kw.setdefault("source_content_sha256", f"hash-{laterality}-{i}")
    return ImageModel(
        id=f"img-{laterality}-{i}",
        study_id="study",
        filename=f"{i}.png",
        raw_path=f"/nonexistent/{laterality}-{i}.png",
        laterality=laterality,
        **kw,
    )


def test_case_image_limit_enforces_maximum_two_active_images(db):
    study = db.get(StudyModel, "study")
    db.add(_image(0))
    db.commit()
    inference._enforce_case_image_limit(db, study, None)
    db.add(_image(1))
    db.commit()
    with pytest.raises(HTTPException) as exc:
        inference._enforce_case_image_limit(db, study, None)
    assert exc.value.status_code == 413
    assert exc.value.detail == "Mỗi ca khám chỉ được lưu tối đa 2 ảnh."
    # A replacement upload for an existing image is permitted even at 2 images.
    inference._enforce_case_image_limit(db, study, "img-L-0")


def test_find_upload_replay_matches_and_rejects_reused_key(db):
    db.add(_image(0, upload_idempotency_key_digest="key", upload_idempotency_request_digest="req"))
    db.commit()
    assert inference._find_upload_replay(db, "missing", "req") is None
    assert inference._find_upload_replay(db, "key", "req").id == "img-L-0"
    with pytest.raises(HTTPException) as exc:
        inference._find_upload_replay(db, "key", "other-req")
    assert exc.value.status_code == 409


def test_reject_duplicate_in_study_by_original_upload_hash(db):
    """source_content_sha256 (original upload bytes) is the only duplicate key for hashed rows."""
    study = db.get(StudyModel, "study")
    db.add(_image(0, source_content_sha256="src-0"))
    db.commit()
    with pytest.raises(HTTPException) as exc:
        inference._reject_duplicate_in_study(db, study, "src-0", "new")
    assert exc.value.status_code == 409
    # Same sanitized bytes but a different original upload is a distinct image.
    inference._reject_duplicate_in_study(db, study, "new", "src-0")
    inference._reject_duplicate_in_study(db, study, "new", "new")
