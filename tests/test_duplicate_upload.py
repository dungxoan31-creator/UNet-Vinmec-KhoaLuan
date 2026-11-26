"""The same bytes must not be assigned to both views of one study."""

from hashlib import sha256
import hashlib
import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier, Lock
from uuid import uuid4

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from backend.db.database import (
    AuditLogModel,
    Base,
    ImageModel,
    PatientModel,
    PendingFileDeletionModel,
    StudyModel,
    UserModel,
    _migrate_idempotency_tai_len_anh_tren_ket_noi,
    lay_db,
)

pytestmark = pytest.mark.usefixtures("doctor_access")


def test_upload_replay_after_commit_returns_existing_image_without_duplicate(tmp_path, monkeypatch, active_case_lease):
    from backend.app.main import app
    from backend.app.routers import inference

    engine = create_engine(
        f"sqlite:///{tmp_path / 'upload-idempotency.db'}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add(UserModel(id="test-doctor", full_name="Test Doctor", role="DOCTOR"))
        db.add(PatientModel(id="patient", display_name="PID-UPLOAD-IDEMPOTENCY", patient_code="PID-UPLOAD-IDEMPOTENCY"))
        db.add(StudyModel(id="study", patient_id="patient", study_date="2026-10-29", ovary_side="BOTH"))
        db.commit()
    monkeypatch.setattr(inference, "UPLOAD_DIR", str(tmp_path))

    def temporary_db():
        with Session(engine) as db:
            yield db

    app.dependency_overrides[lay_db] = temporary_db
    key = uuid4()
    diem_anh = np.full((128, 180), 90, dtype=np.uint8)
    diem_anh[30:90, 50:130] = 150
    encoded, buffer = cv2.imencode(".png", diem_anh)
    assert encoded
    contents = buffer.tobytes()
    try:
        with TestClient(app) as client:
            lease = active_case_lease(client, "study")
            headers = {
                "X-Case-Lease-Token": lease["lease_token"],
                "X-Case-Page-Instance-Id": lease["page_instance_id"],
                "X-Case-Expected-Revision": "0",
                "Idempotency-Key": str(key),
            }
            unconfirmed = client.post(
                "/api/upload",
                headers=headers,
                data={"study_id": "study", "laterality": "R"},
                files={"file": ("left-scan.png", contents, "image/png")},
            )
            assert unconfirmed.status_code == 422, unconfirmed.text
            stale_confirmation = client.post(
                "/api/upload",
                headers=headers,
                data={"study_id": "study", "laterality": "R", "laterality_confirmation": f"L:{sha256(contents).hexdigest()}"},
                files={"file": ("left-scan.png", contents, "image/png")},
            )
            assert stale_confirmation.status_code == 422, stale_confirmation.text
            first = client.post(
                "/api/upload",
                headers=headers,
                data={"study_id": "study", "laterality": "R", "laterality_confirmation": f"R:{sha256(contents).hexdigest()}"},
                files={"file": ("left-scan.png", contents, "image/png")},
            )
            replay = client.post(
                "/api/upload",
                headers=headers,
                data={"study_id": "study", "laterality": "R", "laterality_confirmation": f"R:{sha256(contents).hexdigest()}"},
                files={"file": ("left-scan.png", contents, "image/png")},
            )
            mismatched = client.post(
                "/api/upload",
                headers=headers,
                data={"study_id": "study", "laterality": "L", "laterality_confirmation": f"L:{sha256(contents).hexdigest()}"},
                files={"file": ("left-scan.png", contents, "image/png")},
            )
            different_key_duplicate = client.post(
                "/api/upload",
                headers={**headers, "Idempotency-Key": str(uuid4())},
                data={"study_id": "study", "laterality": "R", "laterality_confirmation": f"R:{sha256(contents).hexdigest()}"},
                files={"file": ("left-scan.png", contents, "image/png")},
            )

        assert first.status_code == 200, first.text
        assert first.json()["idempotent_replay"] is False
        assert replay.status_code == 200, replay.text
        assert replay.json()["idempotent_replay"] is True
        assert replay.json()["image_id"] == first.json()["image_id"]
        assert replay.json()["study_id"] == first.json()["study_id"]
        assert mismatched.status_code == 409, mismatched.text
        assert different_key_duplicate.status_code == 409, different_key_duplicate.text
        with Session(engine) as db:
            danh_sach_anh = db.query(ImageModel).filter_by(study_id="study").all()
            assert len(danh_sach_anh) == 1
            assert danh_sach_anh[0].upload_idempotency_key_digest
            assert str(key) not in danh_sach_anh[0].upload_idempotency_key_digest
            assert db.query(AuditLogModel).filter_by(action_type="UPLOAD_IMAGE").count() == 1
        assert len(list(tmp_path.glob("*.png"))) == 1
    finally:
        app.dependency_overrides.pop(lay_db, None)
        engine.dispose()


def test_legacy_images_table_migrates_upload_idempotency_fields_and_index():
    connection = sqlite3.connect(":memory:")
    try:
        connection.execute("CREATE TABLE images (image_id VARCHAR(36) PRIMARY KEY)")
        _migrate_idempotency_tai_len_anh_tren_ket_noi(connection.cursor())
        columns = {row[1] for row in connection.execute("PRAGMA table_info(images)")}
        assert {"upload_idempotency_key_digest", "upload_idempotency_request_digest"} <= columns

        digest = "b" * 64
        connection.execute("INSERT INTO images (image_id, upload_idempotency_key_digest) VALUES (?, ?)", ("one", digest))
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute("INSERT INTO images (image_id, upload_idempotency_key_digest) VALUES (?, ?)", ("two", digest))
        connection.execute("INSERT INTO images (image_id, upload_idempotency_key_digest) VALUES (?, NULL)", ("legacy-one",))
        connection.execute("INSERT INTO images (image_id, upload_idempotency_key_digest) VALUES (?, NULL)", ("legacy-two",))
    finally:
        connection.close()


def test_concurrent_uploads_with_same_idempotency_key_replay_one_committed_image(
    tmp_path, monkeypatch, active_case_lease
):
    from backend.app.main import app
    from backend.app.routers import inference

    engine = create_engine(
        f"sqlite:///{tmp_path / 'upload-idempotency-race.db'}",
        connect_args={"check_same_thread": False, "timeout": 30},
    )
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add(UserModel(id="test-doctor", full_name="Test Doctor", role="DOCTOR"))
        db.add(PatientModel(id="patient", display_name="PID-UPLOAD-IDEMPOTENCY-RACE", patient_code="PID-UPLOAD-IDEMPOTENCY-RACE"))
        db.add(StudyModel(id="study", patient_id="patient", study_date="2026-10-29", ovary_side="BOTH"))
        db.commit()
    monkeypatch.setattr(inference, "UPLOAD_DIR", str(tmp_path))

    def temporary_db():
        with Session(engine) as db:
            yield db

    app.dependency_overrides[lay_db] = temporary_db
    key = str(uuid4())
    diem_anh = np.full((128, 180), 90, dtype=np.uint8)
    diem_anh[30:90, 50:130] = 150
    encoded, buffer = cv2.imencode(".png", diem_anh)
    assert encoded
    contents = buffer.tobytes()
    decode_barrier = Barrier(2)
    decode_lock = Lock()
    decode_calls = 0
    original_decode = inference.decode_ultrasound_image

    def synchronized_decode(path, *args, **kwargs):
        nonlocal decode_calls
        decoded = original_decode(path, *args, **kwargs)
        with decode_lock:
            decode_calls += 1
            wait_for_peer = decode_calls <= 2
        if wait_for_peer:
            decode_barrier.wait(timeout=10)
        return decoded

    monkeypatch.setattr(inference, "decode_ultrasound_image", synchronized_decode)
    try:
        with TestClient(app) as lease_client:
            lease = active_case_lease(lease_client, "study")
        headers = {
            "X-Case-Lease-Token": lease["lease_token"],
            "X-Case-Page-Instance-Id": lease["page_instance_id"],
            "X-Case-Expected-Revision": "0",
            "Idempotency-Key": key,
        }

        def upload_once(_index):
            with TestClient(app) as client:
                return client.post(
                    "/api/upload",
                    headers=headers,
                    data={"study_id": "study", "laterality": "R", "laterality_confirmation": f"R:{sha256(contents).hexdigest()}"},
                    files={"file": ("same-left-scan.png", contents, "image/png")},
                )

        with ThreadPoolExecutor(max_workers=2) as workers:
            responses = list(workers.map(upload_once, range(2)))

        assert [response.status_code for response in responses] == [200, 200], [response.text for response in responses]
        results = [response.json() for response in responses]
        assert len({result["image_id"] for result in results}) == 1
        assert sorted(result["idempotent_replay"] for result in results) == [False, True]
        with Session(engine) as db:
            assert db.query(ImageModel).filter_by(study_id="study").count() == 1
            assert db.query(AuditLogModel).filter_by(action_type="UPLOAD_IMAGE").count() == 1
        assert len(list(tmp_path.glob("*.png"))) == 1
    finally:
        app.dependency_overrides.pop(lay_db, None)
        engine.dispose()


@pytest.mark.parametrize("remove_first_file", [False, True])
@pytest.mark.parametrize(
    "upload_filename",
    ["../../outside.png", r"..\..\outside.png", "PRIVATE_IDENTIFIER_SENTINEL.png"],
)
def test_identical_image_rejected_within_study(
    tmp_path, monkeypatch, remove_first_file, upload_filename, active_case_lease
):
    from backend.app.main import app
    from backend.app.routers import inference

    engine = create_engine(f"sqlite:///{tmp_path / 'upload.db'}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add(UserModel(id="test-doctor", full_name="Test Doctor", role="DOCTOR"))
        db.add(PatientModel(id="patient", display_name="TEST-DUPLICATE", patient_code="TEST-DUPLICATE"))
        db.add(StudyModel(id="study", patient_id="patient", study_date="2026-10-08", ovary_side="BOTH"))
        db.commit()
    monkeypatch.setattr(inference, "UPLOAD_DIR", str(tmp_path))
    anh = np.full((300, 500), 90, dtype=np.uint8)
    anh[60:240, 100:400] = 140
    encoded, buffer = cv2.imencode(".png", anh)
    assert encoded
    contents = buffer.tobytes()

    def temporary_db():
        with Session(engine) as db:
            yield db

    app.dependency_overrides[lay_db] = temporary_db
    try:
        with TestClient(app) as client:
            lease = active_case_lease(client, "study")
            headers = {
                "X-Case-Lease-Token": lease["lease_token"],
                "X-Case-Page-Instance-Id": lease["page_instance_id"],
                "X-Case-Expected-Revision": "0",
            }
            first = client.post(
                "/api/upload",
                headers=headers,
                data={"study_id": "study", "laterality": "R", "laterality_confirmation": f"R:{sha256(contents).hexdigest()}"},
                files={"file": (upload_filename, contents, "image/png")},
            )
            assert first.status_code == 200, first.text
            assert "PRIVATE_IDENTIFIER_SENTINEL" not in first.text
            with Session(engine) as db:
                stored = db.get(ImageModel, first.json()["image_id"])
                assert Path(stored.raw_path).resolve().parent == tmp_path.resolve()
                assert "/" not in stored.filename and "\\" not in stored.filename
                assert stored.filename == f"{stored.id}.png"
                assert first.json()["filename"] == stored.filename
                audit = (
                    db.query(AuditLogModel)
                    .filter_by(entity_name="image", entity_id=stored.id, action_type="UPLOAD_IMAGE")
                    .one()
                )
                assert "filename" not in audit.details
                assert "PRIVATE_IDENTIFIER_SENTINEL" not in json.dumps(audit.details)
            if remove_first_file:
                with Session(engine) as db:
                    Path(db.get(ImageModel, first.json()["image_id"]).raw_path).unlink()
            headers["X-Case-Expected-Revision"] = "1"
            second = client.post(
                "/api/upload",
                headers=headers,
                data={"study_id": "study", "laterality": "L", "laterality_confirmation": f"L:{sha256(contents).hexdigest()}"},
                files={"file": ("same.png", contents, "image/png")},
            )
        assert second.status_code == 409
        if remove_first_file:
            assert second.json()["detail"] == "Ảnh này đã tồn tại trong ca khám."
            with Session(engine) as db:
                assert db.query(ImageModel).filter_by(study_id="study").count() == 1
            assert not list(tmp_path.glob("*.png")), "Rejected upload must remove its new file"
    finally:
        app.dependency_overrides.pop(lay_db, None)
        engine.dispose()


def test_hash_constraint_blocks_two_sessions_after_both_see_no_image(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'race.db'}")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add(PatientModel(id="patient", display_name="PID-RACE", patient_code="PID-RACE"))
        db.add(StudyModel(id="study", patient_id="patient", study_date="2026-10-11"))
        db.commit()
    with Session(engine) as first, Session(engine) as second:
        assert first.query(ImageModel).filter_by(study_id="study").count() == 0
        assert second.query(ImageModel).filter_by(study_id="study").count() == 0
        first.add(
            ImageModel(id="first", study_id="study", filename="a.png", raw_path="a.png", source_content_sha256="a" * 64)
        )
        second.add(
            ImageModel(
                id="second", study_id="study", filename="b.png", raw_path="b.png", source_content_sha256="a" * 64
            )
        )
        first.commit()
        with pytest.raises(IntegrityError):
            second.commit()
        second.rollback()
    engine.dispose()


def test_unilateral_case_accepts_multiple_frames_for_its_active_side(tmp_path, monkeypatch, active_case_lease):
    from backend.app.main import app
    from backend.app.routers import inference

    engine = create_engine(
        f"sqlite:///{tmp_path / 'unilateral-multiview.db'}", connect_args={"check_same_thread": False}
    )
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add(UserModel(id="test-doctor", full_name="Test Doctor", role="DOCTOR"))
        db.add(PatientModel(id="patient", display_name="PID-UNILATERAL-MULTIVIEW", patient_code="PID-UNILATERAL-MULTIVIEW"))
        db.add(
            StudyModel(
                id="study",
                patient_id="patient",
                study_date="2026-10-27",
                ovary_side="LEFT",
                contralateral_status="NOT_VISUALIZED",
            )
        )
        db.commit()

    monkeypatch.setattr(inference, "UPLOAD_DIR", str(tmp_path))

    def temporary_db():
        with Session(engine) as db:
            yield db

    app.dependency_overrides[lay_db] = temporary_db
    try:
        with TestClient(app) as client:
            lease = active_case_lease(client, "study")
            headers = {
                "X-Case-Lease-Token": lease["lease_token"],
                "X-Case-Page-Instance-Id": lease["page_instance_id"],
                "X-Case-Expected-Revision": "0",
            }
            responses = []
            for index, intensity in enumerate((80, 130), start=1):
                diem_anh = np.random.default_rng(index).integers(
                    intensity - 40, intensity + 60, (128, 180), dtype=np.uint8
                )
                diem_anh[30:90, 50:130] = min(intensity + 30, 255)
                ok, encoded = cv2.imencode(".png", diem_anh)
                assert ok
                responses.append(
                    client.post(
                        "/api/upload",
                        headers=headers,
                        data={"study_id": "study", "laterality": "L", "laterality_confirmation": f"L:{sha256(encoded.tobytes()).hexdigest()}"},
                        files={"file": (f"left-view-{index}.png", encoded.tobytes(), "image/png")},
                    )
                )
                if responses[-1].status_code == 200:
                    headers["X-Case-Expected-Revision"] = str(responses[-1].json()["review_revision"])
            wrong_side = client.post(
                "/api/upload",
                headers=headers,
                data={"study_id": "study", "laterality": "R", "laterality_confirmation": f"R:{sha256(encoded.tobytes()).hexdigest()}"},
                files={"file": ("right-view.png", encoded.tobytes(), "image/png")},
            )
        assert [response.status_code for response in responses] == [200, 200]
        assert wrong_side.status_code == 422
        with Session(engine) as db:
            danh_sach_anh = db.query(ImageModel).filter_by(study_id="study").all()
            assert len(danh_sach_anh) == 2
            assert {image.laterality for image in danh_sach_anh} == {"L"}
    finally:
        app.dependency_overrides.pop(lay_db, None)
        engine.dispose()


@pytest.mark.parametrize(
    ("sides", "expected_statuses"),
    [
        (("L", "R"), [200, 409]),
        (("R", "R"), [200, 409]),
    ],
)
def test_laterality_race_commits_expected_bilateral_or_conflict_state(
    tmp_path, monkeypatch, sides, expected_statuses, active_case_lease
):
    from backend.app.main import app
    from backend.app.routers import inference

    engine = create_engine(
        f"sqlite:///{tmp_path / 'laterality-race.db'}",
        connect_args={"check_same_thread": False, "timeout": 30},
    )
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add(UserModel(id="test-doctor", full_name="Test Doctor", role="DOCTOR"))
        db.add(PatientModel(id="patient", display_name="PID-LATERALITY-RACE", patient_code="PID-LATERALITY-RACE"))
        db.add(StudyModel(id="study", patient_id="patient", study_date="2026-10-21", ovary_side="BOTH"))
        db.commit()

    monkeypatch.setattr(inference, "UPLOAD_DIR", str(tmp_path))

    def temporary_db():
        with Session(engine) as db:
            yield db

    app.dependency_overrides[lay_db] = temporary_db
    decode_barrier = Barrier(2)
    original_decode = inference.decode_ultrasound_image

    def synchronized_decode(path):
        anh = original_decode(path)
        decode_barrier.wait(timeout=10)
        return anh

    monkeypatch.setattr(inference, "decode_ultrasound_image", synchronized_decode)

    left = np.full((300, 500), 90, dtype=np.uint8)
    left[60:240, 100:400] = 140
    right = left.copy()
    right[40:210, 130:370] = 170
    left_ok, left_buffer = cv2.imencode(".png", left)
    right_ok, right_buffer = cv2.imencode(".png", right)
    assert left_ok and right_ok

    with TestClient(app) as lease_client:
        lease = active_case_lease(lease_client, "study")
    headers_quyen_giu = {
        "X-Case-Lease-Token": lease["lease_token"],
        "X-Case-Page-Instance-Id": lease["page_instance_id"],
        "X-Case-Expected-Revision": "0",
    }

    def upload(side, contents):
        with TestClient(app) as client:
            return client.post(
                "/api/upload",
                headers=headers_quyen_giu,
                data={"study_id": "study", "laterality": side, "laterality_confirmation": f"{side}:{sha256(contents).hexdigest()}"},
                files={"file": (f"{side}.png", contents, "image/png")},
            )

    try:
        with ThreadPoolExecutor(max_workers=2) as workers:
            responses = list(workers.map(upload, sides, (left_buffer.tobytes(), right_buffer.tobytes())))
        assert sorted(response.status_code for response in responses) == sorted(expected_statuses), [
            (response.status_code, response.text) for response in responses
        ]
        with Session(engine) as db:
            danh_sach_anh = db.query(ImageModel).filter_by(study_id="study").all()
            assert len(danh_sach_anh) == expected_statuses.count(200)
            assert {image.laterality for image in danh_sach_anh} == {
                side for side, response in zip(sides, responses) if response.status_code == 200
            }
        assert len(list(tmp_path.glob("*.png"))) == expected_statuses.count(200)
    finally:
        app.dependency_overrides.pop(lay_db, None)
        engine.dispose()


def test_partial_upload_write_failure_removes_file_and_keeps_database_empty(tmp_path, monkeypatch):
    from backend.app.main import app
    from backend.app.routers import inference

    engine = create_engine(f"sqlite:///{tmp_path / 'upload-write-failure.db'}")
    Base.metadata.create_all(engine)

    def temporary_db():
        with Session(engine) as db:
            yield db

    app.dependency_overrides[lay_db] = temporary_db
    monkeypatch.setattr(inference, "UPLOAD_DIR", str(tmp_path))
    real_named_temporary_file = inference.tempfile.NamedTemporaryFile

    class PartialWriter:
        def __init__(self, stream):
            self.stream = stream
            self.name = stream.name

        def __enter__(self):
            return self

        def __exit__(self, *_exc_info):
            self.stream.close()
            return False

        def write(self, contents):
            self.stream.write(contents[:16])
            self.stream.flush()
            raise OSError("simulated disk-full after partial upload write")

    def fail_after_partial_write(*args, **kwargs):
        stream = real_named_temporary_file(*args, **kwargs)
        if Path(stream.name).resolve().parent == tmp_path.resolve():
            return PartialWriter(stream)
        return stream

    monkeypatch.setattr(inference.tempfile, "NamedTemporaryFile", fail_after_partial_write)
    anh = np.full((300, 500), 90, dtype=np.uint8)
    encoded, buffer = cv2.imencode(".png", anh)
    assert encoded

    try:
        with TestClient(app) as client:
            with pytest.raises(OSError, match="simulated disk-full"):
                client.post(
                    "/api/upload",
                    files={"file": ("partial.png", buffer.tobytes(), "image/png")},
                )

        with Session(engine) as db:
            assert db.query(ImageModel).count() == 0
            assert db.query(AuditLogModel).filter_by(action_type="UPLOAD_IMAGE").count() == 0
        assert not list(tmp_path.glob("*.png")), "A failed partial write must not leave an orphan upload"
    finally:
        app.dependency_overrides.pop(lay_db, None)
        engine.dispose()


def test_upload_rollback_failure_still_removes_uncommitted_file(tmp_path, monkeypatch):
    from backend.app.main import app
    from backend.app.routers import inference

    engine = create_engine(f"sqlite:///{tmp_path / 'upload-rollback-failure.db'}")
    Base.metadata.create_all(engine)

    def temporary_db():
        with Session(engine) as db:

            def fail_rollback():
                raise RuntimeError("simulated rollback failure")

            db.rollback = fail_rollback
            yield db

    app.dependency_overrides[lay_db] = temporary_db
    monkeypatch.setattr(inference, "UPLOAD_DIR", str(tmp_path))
    monkeypatch.setattr(inference, "decode_ultrasound_image", lambda _path: None)
    encoded, buffer = cv2.imencode(".png", np.full((300, 500), 90, dtype=np.uint8))
    assert encoded

    try:
        with TestClient(app, raise_server_exceptions=False) as client:
            phan_hoi = client.post(
                "/api/upload",
                files={"file": ("decode-failure.png", buffer.tobytes(), "image/png")},
            )

        assert phan_hoi.status_code == 400, phan_hoi.text
        with Session(engine) as db:
            assert db.query(ImageModel).count() == 0
        assert not list(tmp_path.glob("*.png"))
    finally:
        app.dependency_overrides.pop(lay_db, None)
        engine.dispose()


def test_upload_commit_acknowledgement_failure_preserves_committed_file(tmp_path, monkeypatch):
    from backend.app.main import app
    from backend.app.routers import inference

    engine = create_engine(f"sqlite:///{tmp_path / 'upload-commit-ack-failure.db'}")
    Base.metadata.create_all(engine)
    with Session(engine) as seed_db:
        seed_db.add(UserModel(id="test-doctor", full_name="Test Doctor", role="DOCTOR"))
        seed_db.commit()

    def temporary_db():
        with Session(engine) as db:
            original_commit = db.commit

            def commit_then_lose_acknowledgement():
                original_commit()
                raise RuntimeError("simulated lost commit acknowledgement")

            def fail_rollback():
                raise RuntimeError("simulated rollback failure")

            db.commit = commit_then_lose_acknowledgement
            db.rollback = fail_rollback
            yield db

    app.dependency_overrides[lay_db] = temporary_db
    monkeypatch.setattr(inference, "UPLOAD_DIR", str(tmp_path))
    anh = np.full((300, 500), 90, dtype=np.uint8)
    anh[60:240, 100:400] = 140
    encoded, buffer = cv2.imencode(".png", anh)
    assert encoded

    try:
        with TestClient(app, raise_server_exceptions=False) as client:
            phan_hoi = client.post(
                "/api/upload",
                files={"file": ("commit-ack.png", buffer.tobytes(), "image/png")},
            )

        assert phan_hoi.status_code == 200, phan_hoi.text
        with Session(engine) as db:
            ban_ghi = db.query(ImageModel).one()
            assert Path(ban_ghi.raw_path).exists()
            assert ban_ghi.source_content_sha256 == hashlib.sha256(buffer.tobytes()).hexdigest()
        assert len(list(tmp_path.glob("*.png"))) == 1
    finally:
        app.dependency_overrides.pop(lay_db, None)
        engine.dispose()


def test_upload_file_cleanup_failure_is_queued_for_retry(tmp_path, monkeypatch):
    from backend.app.main import app
    from backend.app.routers import inference
    from backend.services import file_deletion_service

    engine = create_engine(f"sqlite:///{tmp_path / 'upload-cleanup-outbox.db'}")
    Base.metadata.create_all(engine)

    def temporary_db():
        with Session(engine) as db:
            yield db

    app.dependency_overrides[lay_db] = temporary_db
    monkeypatch.setattr(inference, "UPLOAD_DIR", str(tmp_path))
    monkeypatch.setattr(inference, "decode_ultrasound_image", lambda _path: None)
    real_remove = inference.os.remove

    def fail_upload_remove(path):
        candidate = Path(path)
        if candidate.resolve().parent == tmp_path.resolve() and candidate.exists():
            raise PermissionError("simulated upload file lock")
        real_remove(path)

    monkeypatch.setattr(inference.os, "remove", fail_upload_remove)
    real_unlink = Path.unlink

    def fail_upload_unlink(path, *args, **kwargs):
        if path.resolve().parent == tmp_path.resolve() and path.suffix == ".png":
            raise PermissionError("simulated persistent upload file lock")
        return real_unlink(path, *args, **kwargs)

    monkeypatch.setattr(file_deletion_service.Path, "unlink", fail_upload_unlink)
    anh = np.full((300, 500), 90, dtype=np.uint8)
    encoded, buffer = cv2.imencode(".png", anh)
    assert encoded

    try:
        with TestClient(app) as client:
            phan_hoi = client.post(
                "/api/upload",
                files={"file": ("locked.png", buffer.tobytes(), "image/png")},
            )

        assert phan_hoi.status_code == 400
        with Session(engine) as db:
            assert db.query(ImageModel).count() == 0
            pending = db.query(PendingFileDeletionModel).one()
            deletion_id = pending.id
            relative_path = pending.relative_path
        staged_path = tmp_path / relative_path
        assert staged_path.exists()

        monkeypatch.setattr(file_deletion_service.Path, "unlink", real_unlink)
        with Session(engine) as db:
            assert file_deletion_service.retry_pending_file_deletions(db, tmp_path, [deletion_id]) is False
            assert db.query(PendingFileDeletionModel).count() == 0
        assert not staged_path.exists()
    finally:
        app.dependency_overrides.pop(lay_db, None)
        engine.dispose()


def test_double_upload_cleanup_failure_emits_critical_log_without_file_path(tmp_path, monkeypatch, caplog):
    import logging

    from backend.app.main import app
    from backend.app.routers import inference

    engine = create_engine(f"sqlite:///{tmp_path / 'upload-double-cleanup-failure.db'}")
    Base.metadata.create_all(engine)

    def temporary_db():
        with Session(engine) as db:
            yield db

    app.dependency_overrides[lay_db] = temporary_db
    monkeypatch.setattr(inference, "UPLOAD_DIR", str(tmp_path))
    monkeypatch.setattr(inference, "decode_ultrasound_image", lambda _path: None)
    real_remove = inference.os.remove

    def fail_remove(path):
        if Path(path).resolve().parent == tmp_path.resolve() and Path(path).suffix == ".png":
            raise PermissionError("simulated upload file lock")
        real_remove(path)

    monkeypatch.setattr(inference.os, "remove", fail_remove)

    def fail_outbox(*_args, **_kwargs):
        raise RuntimeError("simulated database unavailable")

    monkeypatch.setattr(inference, "enqueue_upload_deletions", fail_outbox)
    anh = np.full((300, 500), 90, dtype=np.uint8)
    encoded, buffer = cv2.imencode(".png", anh)
    assert encoded

    try:
        with caplog.at_level(logging.CRITICAL, logger="backend.app.routers.inference"):
            with TestClient(app) as client:
                phan_hoi = client.post(
                    "/api/upload",
                    files={"file": ("double-failure.png", buffer.tobytes(), "image/png")},
                )

        assert phan_hoi.status_code == 400
        ban_ghi = next(
            (item for item in caplog.records if getattr(item, "upload_cleanup_double_failure", False)),
            None,
        )
        assert ban_ghi is not None
        assert "double-failure.png" not in ban_ghi.getMessage()
        assert len(list(tmp_path.glob("*.png"))) == 1
    finally:
        for path in tmp_path.glob("*.png"):
            real_remove(path)
        app.dependency_overrides.pop(lay_db, None)
        engine.dispose()


def test_upload_rejects_lease_expired_during_decode_and_cleans_staged_file(tmp_path, monkeypatch, active_case_lease):
    from datetime import UTC, datetime

    from backend.app.main import app
    from backend.app.routers import inference
    from backend.services import case_lease_service

    engine = create_engine(
        f"sqlite:///{tmp_path / 'lease-expiry-upload.db'}",
        connect_args={"check_same_thread": False, "timeout": 30},
    )
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add(UserModel(id="test-doctor", full_name="Test Doctor", role="DOCTOR"))
        db.add(PatientModel(id="patient", display_name="PID-LEASE-EXPIRY-UPLOAD", patient_code="PID-LEASE-EXPIRY-UPLOAD"))
        db.add(StudyModel(id="study", patient_id="patient", study_date="2026-10-21", ovary_side="BOTH"))
        db.commit()

    monkeypatch.setattr(inference, "UPLOAD_DIR", str(tmp_path))

    def temporary_db():
        with Session(engine) as db:
            yield db

    app.dependency_overrides[lay_db] = temporary_db
    try:
        with TestClient(app) as client:
            lease = active_case_lease(client, "study")
            original_decode = inference.decode_ultrasound_image

            def expire_lease_after_decode(path):
                anh = original_decode(path)
                future = datetime(2099, 1, 1, tzinfo=UTC).replace(tzinfo=None)
                monkeypatch.setattr(case_lease_service, "_now", lambda: future)
                return anh

            monkeypatch.setattr(inference, "decode_ultrasound_image", expire_lease_after_decode)
            image = np.full((300, 500), 90, dtype=np.uint8)
            image[60:240, 100:400] = 140
            encoded, buffer = cv2.imencode(".png", image)
            assert encoded
            phan_hoi = client.post(
                "/api/upload",
                headers={
                    "X-Case-Lease-Token": lease["lease_token"],
                    "X-Case-Page-Instance-Id": lease["page_instance_id"],
                    "X-Case-Expected-Revision": "0",
                },
                data={"study_id": "study", "laterality": "R", "laterality_confirmation": f"R:{sha256(buffer.tobytes()).hexdigest()}"},
                files={"file": ("lease-expiry.png", buffer.tobytes(), "image/png")},
            )

        assert phan_hoi.status_code == 423
        with Session(engine) as db:
            assert db.query(ImageModel).filter_by(study_id="study").count() == 0
            assert db.query(AuditLogModel).filter_by(action_type="UPLOAD_IMAGE").count() == 0
        assert not list(tmp_path.glob("*.png"))
    finally:
        app.dependency_overrides.pop(lay_db, None)
        engine.dispose()


def test_legacy_images_without_hashes_are_kept_and_no_file_hash_is_added(tmp_path, monkeypatch):
    from backend.db import database

    duong_dan = tmp_path / "legacy.db"
    first = tmp_path / "first.png"
    second = tmp_path / "second.png"
    first.write_bytes(b"same image bytes")
    second.write_bytes(first.read_bytes())
    with sqlite3.connect(duong_dan) as db:
        db.execute("CREATE TABLE hinh_anh(hinh_anh_id TEXT PRIMARY KEY, ca_kham_id TEXT, ten_tep TEXT DEFAULT 'legacy.png', duong_dan_goc TEXT, ma_bam_noi_dung_sha256 TEXT, nguon_hieu_chuan TEXT)")
        db.executemany(
            "INSERT INTO hinh_anh(hinh_anh_id, ca_kham_id, duong_dan_goc) VALUES (?, 'study', ?)",
            [("first", str(first)), ("second", str(second))],
        )
    engine = create_engine(f"sqlite:///{duong_dan}")
    monkeypatch.setattr(database, "DB_PATH", str(duong_dan))
    monkeypatch.setattr(database, "engine", engine)
    monkeypatch.setattr(database, "SessionLocal", sessionmaker(bind=engine))
    try:
        database.init_db()
        database.init_db()
        with sqlite3.connect(duong_dan) as db:
            rows = db.execute("SELECT hinh_anh_id FROM hinh_anh ORDER BY hinh_anh_id").fetchall()
            # A stored (possibly sanitized) legacy file cannot recover the original upload hash.
            assert db.execute("SELECT ma_bam_noi_dung_sha256 FROM hinh_anh ORDER BY hinh_anh_id").fetchall() == [(None,), (None,)]
            assert db.execute("SELECT nguon_hieu_chuan FROM hinh_anh ORDER BY hinh_anh_id").fetchall() == [(None,), (None,)]
            assert rows == [("first",), ("second",)]
            assert "file_hash" not in {row[1] for row in db.execute("PRAGMA table_info(hinh_anh)")}
    finally:
        engine.dispose()


def test_duplicate_detected_for_legacy_row_without_source_sha(tmp_path):
    """A legacy image row without source_content_sha256 still blocks a re-upload of the same bytes."""
    from types import SimpleNamespace

    from fastapi import HTTPException

    from backend.app.routers import inference

    data = b"legacy-stored-image-bytes"
    stored = tmp_path / "legacy.png"
    stored.write_bytes(data)
    digest = hashlib.sha256(data).hexdigest()
    engine = create_engine(f"sqlite:///{tmp_path / 'legacy-dup.db'}")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add(PatientModel(id="patient", display_name="PID-LEGACY-DUP", patient_code="PID-LEGACY-DUP"))
        db.add(StudyModel(id="study", patient_id="patient", study_date="2026-11-15"))
        db.add(ImageModel(id="legacy", study_id="study", filename="legacy.png", raw_path=str(stored)))
        db.commit()
        study = SimpleNamespace(id="study")
        with pytest.raises(HTTPException) as exc:
            inference._reject_duplicate_in_study(db, study, digest, digest)
        assert exc.value.status_code == 409
        other = hashlib.sha256(b"different-bytes").hexdigest()
        inference._reject_duplicate_in_study(db, study, other, other)
    engine.dispose()
