"""Deterministic image quality and replacement lifecycle contracts."""

from hashlib import sha256
import sqlite3
from pathlib import Path
from uuid import uuid4

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from backend.db.database import (
    AuditLogModel,
    Base,
    CaseLeaseModel,
    FacilityModel,
    ImageModel,
    StudyModel,
    UserModel,
    _migrate_vong_doi_chat_luong_anh_tren_ket_noi,
    lay_db,
)

pytestmark = pytest.mark.usefixtures("doctor_access")


@pytest.fixture
def image_lifecycle_env(tmp_path, monkeypatch):
    from backend.app.main import app
    from backend.app.routers import inference

    upload_root = tmp_path / "uploads"
    upload_root.mkdir()
    engine = create_engine(
        f"sqlite:///{tmp_path / 'image-lifecycle.db'}",
        connect_args={"check_same_thread": False, "timeout": 10},
    )
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add(
            FacilityModel(
                id="FAC-DEFAULT-TEST",
                facility_code="FAC-DEF-TEST",
                name="Default Test Facility",
                is_active=True,
            )
        )
        db.add(
            UserModel(
                id="test-doctor",
                full_name="Test Doctor",
                role="DOCTOR",
                facility_id="FAC-DEFAULT-TEST",
                is_active=True,
            )
        )
        db.flush()
        db.add(
            StudyModel(
                id="study",
                assignee_id="test-doctor",
                study_date="2026-11-09",
                status="PENDING",
                ovary_side="BOTH",
                facility_id="FAC-DEFAULT-TEST",
            )
        )
        db.commit()

    def temporary_db():
        with Session(engine) as db:
            yield db

    previous_db_override = app.dependency_overrides.get(lay_db)
    app.dependency_overrides[lay_db] = temporary_db
    monkeypatch.setattr(inference, "UPLOAD_DIR", str(upload_root))
    client = TestClient(app, raise_server_exceptions=False)
    try:
        yield {"app": app, "client": client, "engine": engine, "upload_root": upload_root}
    finally:
        app.dependency_overrides.pop(lay_db, None)
        if previous_db_override is not None:
            app.dependency_overrides[lay_db] = previous_db_override
        client.close()
        engine.dispose()


def _png(seed: int = 90) -> bytes:
    pixels = np.full((300, 500), seed, dtype=np.uint8)
    pixels[60:240, 100:400] = min(250, seed + 50)
    pixels[0, 0] = (seed + 1) % 255
    encoded, buffer = cv2.imencode(".png", pixels)
    assert encoded
    return buffer.tobytes()


def _headers_quyen_giu(client, quyen_giu_ca_benh_dang_hoat_dong):
    lease = quyen_giu_ca_benh_dang_hoat_dong(client, "study")
    return {
        "X-Case-Lease-Token": lease["lease_token"],
        "X-Case-Page-Instance-Id": lease["page_instance_id"],
    }


def _upload(
    client,
    contents: bytes,
    *,
    headers=None,
    khoa_idempotency=None,
    replaces_image_id=None,
    ban_sua_doi_ky_vong=None,
):
    request_headers = dict(headers or {})
    if khoa_idempotency:
        request_headers["Idempotency-Key"] = str(khoa_idempotency)
    if replaces_image_id is not None:
        request_headers["X-Replaces-Image-Id"] = replaces_image_id
    if ban_sua_doi_ky_vong is not None:
        request_headers["X-Case-Expected-Revision"] = str(ban_sua_doi_ky_vong)
    return client.post(
        "/api/upload",
        headers=request_headers,
        data={"study_id": "study", "laterality": "R", "laterality_confirmation": f"R:{sha256(contents).hexdigest()}"},
        files={"file": ("scan.png", contents, "image/png")},
    )


def _mark_for_reupload(client, ma_anh, headers, ban_sua_doi_ky_vong, reason="blurred edge"):
    return client.post(
        "/api/validate-image",
        params={
            "image_id": ma_anh,
            "quality_status": "NEEDS_REUPLOAD",
            "quality_reason": reason,
            "expected_revision": ban_sua_doi_ky_vong,
        },
        headers=headers,
    )


def test_first_pending_upload_is_lease_free_and_retry_replays_same_image(image_lifecycle_env):
    client = image_lifecycle_env["client"]
    key = uuid4()
    contents = _png()

    first = _upload(client, contents, khoa_idempotency=key)
    replay = _upload(client, contents, khoa_idempotency=key)
    case_detail = client.get("/api/cases/study")

    assert first.status_code == 200, first.text
    assert first.json()["quality_status"] == "PENDING_REVIEW"
    assert first.json()["idempotent_replay"] is False
    assert replay.status_code == 200, replay.text
    assert replay.json()["idempotent_replay"] is True
    assert replay.json()["image_id"] == first.json()["image_id"]
    assert case_detail.status_code == 200, case_detail.text
    assert case_detail.json()["images"][0]["quality_status"] == "PENDING_REVIEW"
    assert case_detail.json()["images"][0]["quality_reason"] is None
    with Session(image_lifecycle_env["engine"]) as db:
        study = db.get(StudyModel, "study")
        images = db.query(ImageModel).filter_by(study_id="study").all()
        assert study.status == "PENDING"
        assert len(images) == 1
        assert images[0].quality_status == "PENDING_REVIEW"
        assert images[0].quality_reason is None
    assert len(list(image_lifecycle_env["upload_root"].glob("*.png"))) == 1


def test_first_pending_upload_without_lease_is_rejected_when_workstation_lease_exists(
    image_lifecycle_env, active_case_lease
):
    client = image_lifecycle_env["client"]
    active_case_lease(client, "study")

    response = _upload(client, _png(), khoa_idempotency=uuid4())

    assert response.status_code == 409, response.text
    with Session(image_lifecycle_env["engine"]) as db:
        study = db.get(StudyModel, "study")
        assert study.review_revision == 0
        assert db.query(ImageModel).filter_by(study_id="study").count() == 0
        assert db.query(AuditLogModel).filter_by(action_type="UPLOAD_IMAGE").count() == 0
        assert db.query(CaseLeaseModel).filter_by(study_id="study").count() == 1
    assert list(image_lifecycle_env["upload_root"].iterdir()) == []


def test_existing_case_additional_upload_uses_case_revision_cas(image_lifecycle_env, active_case_lease):
    client = image_lifecycle_env["client"]
    engine = image_lifecycle_env["engine"]
    with Session(engine) as db:
        db.get(StudyModel, "study").status = "ANALYZED"
        db.commit()
    headers = _headers_quyen_giu(client, active_case_lease)

    missing_revision = _upload(client, _png(101), headers=headers)
    assert missing_revision.status_code == 422, missing_revision.text
    with Session(engine) as db:
        study = db.get(StudyModel, "study")
        assert study.review_revision == 0
        assert db.query(ImageModel).filter_by(study_id="study").count() == 0
        assert db.query(AuditLogModel).filter_by(action_type="UPLOAD_IMAGE").count() == 0
    assert list(image_lifecycle_env["upload_root"].iterdir()) == []

    current = _upload(client, _png(102), headers=headers, khoa_idempotency=uuid4(), ban_sua_doi_ky_vong=0)
    assert current.status_code == 200, current.text
    assert current.json()["review_revision"] == 1

    stale = _upload(client, _png(103), headers=headers, khoa_idempotency=uuid4(), ban_sua_doi_ky_vong=0)
    assert stale.status_code == 409, stale.text
    with Session(engine) as db:
        study = db.get(StudyModel, "study")
        assert study.review_revision == 1
        assert db.query(ImageModel).filter_by(study_id="study").count() == 1
        assert db.query(AuditLogModel).filter_by(action_type="UPLOAD_IMAGE").count() == 1
    assert len(list(image_lifecycle_env["upload_root"].glob("*.png"))) == 1


@pytest.mark.parametrize("status", ["REVIEWED", "SIGNED_PRELIM", "APPROVED", "LOCKED"])
def test_examined_case_rejects_additional_upload(image_lifecycle_env, active_case_lease, status):
    client = image_lifecycle_env["client"]
    engine = image_lifecycle_env["engine"]
    with Session(engine) as db:
        db.get(StudyModel, "study").status = "ANALYZED"
        db.commit()
    headers = _headers_quyen_giu(client, active_case_lease)
    with Session(engine) as db:
        db.get(StudyModel, "study").status = status
        db.commit()

    response = _upload(client, _png(), headers=headers, khoa_idempotency=uuid4(), ban_sua_doi_ky_vong=0)

    assert response.status_code == 409, response.text
    with Session(engine) as db:
        assert db.get(StudyModel, "study").review_revision == 0
        assert db.query(ImageModel).filter_by(study_id="study").count() == 0
    assert list(image_lifecycle_env["upload_root"].iterdir()) == []


def test_first_pending_upload_rechecks_lease_acquired_during_decode(
    image_lifecycle_env, active_case_lease, monkeypatch
):
    from backend.app.main import app
    from backend.app.routers import inference

    original_decode = inference.decode_ultrasound_image
    acquired_lease = {}

    def acquire_lease_during_decode(path):
        decoded = original_decode(path)
        with TestClient(app) as workstation:
            acquired_lease.update(active_case_lease(workstation, "study"))
        return decoded

    monkeypatch.setattr(inference, "decode_ultrasound_image", acquire_lease_during_decode)

    response = _upload(image_lifecycle_env["client"], _png())

    assert acquired_lease["lease_token"]
    assert response.status_code == 409, response.text
    with Session(image_lifecycle_env["engine"]) as db:
        study = db.get(StudyModel, "study")
        assert study.review_revision == 0
        assert db.query(CaseLeaseModel).filter_by(study_id="study").count() == 1
        assert db.query(ImageModel).filter_by(study_id="study").count() == 0
        assert db.query(AuditLogModel).filter_by(action_type="UPLOAD_IMAGE").count() == 0
    assert list(image_lifecycle_env["upload_root"].iterdir()) == []


def test_first_upload_serializes_with_concurrent_lease_acquisition(image_lifecycle_env, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    from backend.app.routers import inference
    from backend.services.case_lease_service import chiem_giu_quyen_giu_ca_benh

    engine = image_lifecycle_env["engine"]
    lease_attempt_started = Event()
    lease_granted = Event()
    lease_completed_before_upload_commit = []
    lease_future = {}
    original_replace = inference.os.replace

    def acquire_lease():
        with Session(engine) as lease_db:
            user = lease_db.get(UserModel, "test-doctor")
            assert user is not None
            lease_attempt_started.set()
            result = chiem_giu_quyen_giu_ca_benh(
                lease_db,
                "study",
                user,
                tab_id="race-tab",
                page_instance_id="race-page-instance-12345678",
                token_quyen_giu=None,
            )
            if result["granted"]:
                lease_granted.set()
            return result

    def start_lease_during_final_file_rename(source, destination):
        lease_future["future"] = workers.submit(acquire_lease)
        assert lease_attempt_started.wait(timeout=2)
        lease_completed_before_upload_commit.append(lease_granted.wait(timeout=1))
        return original_replace(source, destination)

    with ThreadPoolExecutor(max_workers=1) as workers:
        monkeypatch.setattr(inference.os, "replace", start_lease_during_final_file_rename)
        response = _upload(image_lifecycle_env["client"], _png())

        assert response.status_code == 200, response.text
        assert lease_completed_before_upload_commit == [False]
        assert lease_future["future"].result(timeout=5)["granted"] is True
    with Session(image_lifecycle_env["engine"]) as db:
        assert db.query(CaseLeaseModel).filter_by(study_id="study").count() == 1
        assert db.query(ImageModel).filter_by(study_id="study").count() == 1
        assert db.query(AuditLogModel).filter_by(action_type="UPLOAD_IMAGE").count() == 1
    assert len(list(image_lifecycle_env["upload_root"].glob("*.png"))) == 1


def test_case_detail_exposes_image_quality_state_and_replacement_link(image_lifecycle_env):
    client = image_lifecycle_env["client"]
    uploaded = _upload(client, _png())
    assert uploaded.status_code == 200, uploaded.text

    detail = client.get("/api/cases/study")

    assert detail.status_code == 200, detail.text
    image = detail.json()["images"][0]
    assert image["image_id"] == uploaded.json()["image_id"]
    assert image["quality_status"] == "PENDING_REVIEW"
    assert image["quality_reason"] is None
    assert image["replaces_image_id"] is None


def test_needs_reupload_requires_reason_and_compare_and_swap_revision(image_lifecycle_env, active_case_lease):
    client = image_lifecycle_env["client"]
    first = _upload(client, _png())
    assert first.status_code == 200, first.text
    headers = _headers_quyen_giu(client, active_case_lease)
    image_id = first.json()["image_id"]

    missing_reason = client.post(
        "/api/validate-image",
        params={
            "image_id": image_id,
            "quality_status": "NEEDS_REUPLOAD",
            "expected_revision": 0,
        },
        headers=headers,
    )
    assert missing_reason.status_code == 422, missing_reason.text

    marked = _mark_for_reupload(client, image_id, headers, ban_sua_doi_ky_vong=0)
    assert marked.status_code == 200, marked.text
    assert marked.json()["quality_status"] == "NEEDS_REUPLOAD"
    assert marked.json()["quality_reason"] == "blurred edge"
    assert marked.json()["review_revision"] == 1
    case_detail = client.get("/api/cases/study")
    assert case_detail.status_code == 200, case_detail.text
    assert case_detail.json()["images"][0]["quality_status"] == "NEEDS_REUPLOAD"
    assert case_detail.json()["images"][0]["quality_reason"] == "blurred edge"

    stale = _mark_for_reupload(client, image_id, headers, ban_sua_doi_ky_vong=0)
    assert stale.status_code == 409, stale.text
    with Session(image_lifecycle_env["engine"]) as db:
        study = db.get(StudyModel, "study")
        image = db.get(ImageModel, image_id)
        assert study.review_revision == 1
        assert image.quality_status == "NEEDS_REUPLOAD"
        assert image.quality_reason == "blurred edge"


def test_replacement_keeps_old_image_and_replays_with_quality_history(image_lifecycle_env, active_case_lease):
    client = image_lifecycle_env["client"]
    first = _upload(client, _png())
    assert first.status_code == 200, first.text
    old_id = first.json()["image_id"]
    headers = _headers_quyen_giu(client, active_case_lease)
    marked = _mark_for_reupload(client, old_id, headers, ban_sua_doi_ky_vong=0)
    assert marked.status_code == 200, marked.text
    replacement_key = uuid4()

    replacement = _upload(
        client,
        _png(110),
        headers=headers,
        khoa_idempotency=replacement_key,
        replaces_image_id=old_id,
        ban_sua_doi_ky_vong=1,
    )
    replay = _upload(
        client,
        _png(110),
        headers=headers,
        khoa_idempotency=replacement_key,
        replaces_image_id=old_id,
        ban_sua_doi_ky_vong=1,
    )

    assert replacement.status_code == 200, replacement.text
    assert replacement.json()["quality_status"] == "PENDING_REVIEW"
    assert replacement.json()["replaces_image_id"] == old_id
    assert replacement.json()["review_revision"] == 2
    assert replay.status_code == 200, replay.text
    assert replay.json()["idempotent_replay"] is True
    assert replay.json()["image_id"] == replacement.json()["image_id"]
    with Session(image_lifecycle_env["engine"]) as db:
        old = db.get(ImageModel, old_id)
        new = db.get(ImageModel, replacement.json()["image_id"])
        study = db.get(StudyModel, "study")
        assert old.quality_status == "NEEDS_REUPLOAD"
        assert old.quality_reason == "blurred edge"
        assert Path(old.raw_path).is_file()
        assert new.replaces_image_id == old_id
        assert new.quality_status == "PENDING_REVIEW"
        assert study.review_revision == 2
        assert db.query(ImageModel).filter_by(study_id="study").count() == 2
    assert len(list(image_lifecycle_env["upload_root"].glob("*.png"))) == 2


def test_concurrent_replacement_with_same_idempotency_key_replays_committed_image(
    image_lifecycle_env, active_case_lease, monkeypatch
):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier, Lock

    from sqlalchemy import event

    from backend.app.main import app
    from backend.app.routers import inference

    client = image_lifecycle_env["client"]
    initial = _upload(client, _png())
    assert initial.status_code == 200, initial.text
    old_image_id = initial.json()["image_id"]
    headers_quyen_giu = _headers_quyen_giu(client, active_case_lease)
    marked = _mark_for_reupload(client, old_image_id, headers_quyen_giu, ban_sua_doi_ky_vong=0)
    assert marked.status_code == 200, marked.text

    key = uuid4()
    contents = _png(120)
    original_decode = inference.decode_ultrasound_image
    decode_barrier = Barrier(2)
    decode_lock = Lock()
    decode_calls = 0

    def synchronized_decode(path):
        nonlocal decode_calls
        decoded = original_decode(path)
        with decode_lock:
            decode_calls += 1
            synchronize = decode_calls <= 2
        if synchronize:
            decode_barrier.wait(timeout=10)
        return decoded

    lookup_barrier = Barrier(2)
    lookup_lock = Lock()
    lookup_count = 0

    def synchronize_idempotency_lookups(_connection, _cursor, statement, _parameters, _context, _executemany):
        nonlocal lookup_count
        if "upload_idempotency_key_digest" not in statement or not statement.lstrip().upper().startswith("SELECT"):
            return
        with lookup_lock:
            lookup_count += 1
            should_synchronize = lookup_count <= 4
        if should_synchronize:
            lookup_barrier.wait(timeout=10)

    monkeypatch.setattr(inference, "decode_ultrasound_image", synchronized_decode)
    event.listen(image_lifecycle_env["engine"], "after_cursor_execute", synchronize_idempotency_lookups)
    request_headers = {**headers_quyen_giu, "Idempotency-Key": str(key)}

    def replace_once(_index):
        with TestClient(app, raise_server_exceptions=False) as concurrent_client:
            return _upload(
                concurrent_client,
                contents,
                headers=request_headers,
                replaces_image_id=old_image_id,
                ban_sua_doi_ky_vong=1,
            )

    try:
        with ThreadPoolExecutor(max_workers=2) as workers:
            responses = list(workers.map(replace_once, range(2)))

        assert [response.status_code for response in responses] == [200, 200], [response.text for response in responses]
        results = [response.json() for response in responses]
        assert len({result["image_id"] for result in results}) == 1
        assert sorted(result["idempotent_replay"] for result in results) == [False, True]
        with Session(image_lifecycle_env["engine"]) as db:
            assert db.query(ImageModel).filter_by(study_id="study").count() == 2
            assert db.query(AuditLogModel).filter_by(action_type="UPLOAD_IMAGE").count() == 2
            assert db.get(StudyModel, "study").review_revision == 2
        assert len(list(image_lifecycle_env["upload_root"].glob("*.png"))) == 2
    finally:
        event.remove(image_lifecycle_env["engine"], "after_cursor_execute", synchronize_idempotency_lookups)


def test_stale_replacement_has_no_row_audit_or_final_file(image_lifecycle_env, active_case_lease):
    client = image_lifecycle_env["client"]
    first = _upload(client, _png())
    assert first.status_code == 200, first.text
    old_id = first.json()["image_id"]
    headers = _headers_quyen_giu(client, active_case_lease)
    marked = _mark_for_reupload(client, old_id, headers, ban_sua_doi_ky_vong=0)
    assert marked.status_code == 200, marked.text

    missing_lease = _upload(
        client,
        _png(115),
        replaces_image_id=old_id,
        ban_sua_doi_ky_vong=1,
    )
    assert missing_lease.status_code == 409, missing_lease.text

    stale = _upload(
        client,
        _png(120),
        headers=headers,
        khoa_idempotency=uuid4(),
        replaces_image_id=old_id,
        ban_sua_doi_ky_vong=0,
    )

    assert stale.status_code == 409, stale.text
    with Session(image_lifecycle_env["engine"]) as db:
        assert db.query(ImageModel).filter_by(study_id="study").count() == 1
        assert db.query(AuditLogModel).filter_by(action_type="UPLOAD_IMAGE").count() == 1
        assert db.query(StudyModel).filter_by(id="study").one().review_revision == 1
    assert len(list(image_lifecycle_env["upload_root"].glob("*.png"))) == 1
    assert not list(image_lifecycle_env["upload_root"].glob("*.staging"))


def test_legacy_images_table_migrates_quality_and_replacement_fields():
    connection = sqlite3.connect(":memory:")
    try:
        connection.execute("CREATE TABLE images (id VARCHAR(36) PRIMARY KEY)")
        connection.execute("INSERT INTO images (id) VALUES ('legacy-image')")

        _migrate_vong_doi_chat_luong_anh_tren_ket_noi(connection.cursor())

        columns = {row[1] for row in connection.execute("PRAGMA table_info(images)")}
        assert {"quality_status", "quality_reason", "replaces_image_id"} <= columns
        assert connection.execute(
            "SELECT quality_status, quality_reason, replaces_image_id FROM images WHERE id = 'legacy-image'"
        ).fetchone() == ("PENDING_REVIEW", None, None)
        connection.execute("INSERT INTO images (id) VALUES ('new-image')")
        assert connection.execute("SELECT quality_status FROM images WHERE id = 'new-image'").fetchone() == (
            "PENDING_REVIEW",
        )
    finally:
        connection.close()


def test_atomic_stage_rename_failure_leaves_no_file_row_or_audit(image_lifecycle_env, monkeypatch):
    from backend.app.routers import inference

    upload_root = image_lifecycle_env["upload_root"]

    def fail_atomic_rename(source, destination):
        assert Path(source).parent == upload_root
        assert Path(source).is_file()
        assert not Path(destination).exists()
        raise OSError("simulated atomic rename failure")

    monkeypatch.setattr(inference.os, "replace", fail_atomic_rename)
    response = _upload(image_lifecycle_env["client"], _png())

    assert response.status_code == 500, response.text
    with Session(image_lifecycle_env["engine"]) as db:
        assert db.query(ImageModel).count() == 0
        assert db.query(AuditLogModel).filter_by(action_type="UPLOAD_IMAGE").count() == 0
    assert list(upload_root.iterdir()) == []


def test_active_upload_rename_failure_rolls_back_case_revision(image_lifecycle_env, active_case_lease, monkeypatch):
    from backend.app.routers import inference

    engine = image_lifecycle_env["engine"]
    with Session(engine) as db:
        db.get(StudyModel, "study").status = "ANALYZED"
        db.commit()
    headers = _headers_quyen_giu(image_lifecycle_env["client"], active_case_lease)
    headers["X-Case-Expected-Revision"] = "0"

    def fail_atomic_rename(_source, _destination):
        raise OSError("simulated atomic rename failure")

    monkeypatch.setattr(inference.os, "replace", fail_atomic_rename)
    response = _upload(
        image_lifecycle_env["client"],
        _png(130),
        headers=headers,
        khoa_idempotency=uuid4(),
    )

    assert response.status_code == 500, response.text
    with Session(engine) as db:
        assert db.get(StudyModel, "study").review_revision == 0
        assert db.query(ImageModel).filter_by(study_id="study").count() == 0
        assert db.query(AuditLogModel).filter_by(action_type="UPLOAD_IMAGE").count() == 0
    assert list(image_lifecycle_env["upload_root"].iterdir()) == []
