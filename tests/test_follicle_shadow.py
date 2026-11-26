import hashlib
import json
import logging
import time
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from uuid import uuid4

import cv2
import numpy as np
import torch
from fastapi.testclient import TestClient

from backend.services.follicle_shadow import FollicleShadow
from backend.services.inference_engine import InferenceEngine


def test_shadow_copies_input_drops_concurrency_and_recovers_from_worker_failure(caplog):
    entered, release = Event(), Event()
    tensor = torch.ones((1, 1, 16, 16))
    gray = np.ones((16, 16), dtype=np.uint8)
    mask = InferenceEngine.mask_to_rle(gray)
    primary = {"rle_mask": mask, "measurements": {"follicles": {"count": 1}}}

    class Candidate:
        def run_inference(self, shadow_tensor, shadow_gray, **kwargs):
            if not entered.is_set():
                entered.set()
                assert release.wait(5)
                assert torch.all(shadow_tensor == 1) and np.all(shadow_gray == 1)
                raise RuntimeError("Injected shadow failure")
            return primary

    worker = FollicleShadow(["a" * 64], Candidate)
    with caplog.at_level(logging.INFO, logger="backend.services.follicle_shadow"):
        assert not worker.submit("b" * 64, tensor, gray, 1, primary, 0)
        assert worker.submit("a" * 64, tensor, gray, 1, primary, 0)
        try:
            assert entered.wait(5)
            tensor.zero_()
            gray.fill(0)
            assert not worker.submit("a" * 64, tensor, gray, 1, primary, 0)
        finally:
            release.set()
        assert worker._slot.acquire(timeout=5)
        worker._slot.release()
        assert worker.submit("a" * 64, tensor, gray, 1, primary, 0)
        assert worker._slot.acquire(timeout=5)
        worker._slot.release()
    assert "outcome=busy" in caplog.text
    assert "outcome=failed" in caplog.text
    assert "outcome=compared" in caplog.text


def test_load_failure_memory_pressure_and_stop_file_release_slot(tmp_path, caplog):
    source_hash = "f" * 64
    stop_file = tmp_path / "shadow.stop"
    tensor = torch.ones((1, 1, 4, 4))
    gray = np.ones((4, 4), dtype=np.uint8)
    primary = {"rle_mask": InferenceEngine.mask_to_rle(gray), "measurements": {"follicles": {"count": 1}}}
    started, release = Event(), Event()
    load_count = 0

    class Candidate:
        def run_inference(self, *_args, **_kwargs):
            if load_count == 2:
                raise MemoryError("private exception detail")
            started.set()
            assert release.wait(5)
            return primary

    def load():
        nonlocal load_count
        load_count += 1
        if load_count == 1:
            raise OSError("private file path")
        return Candidate()

    worker = FollicleShadow([source_hash], load, stop_file)
    caplog.set_level(logging.INFO, logger="backend.services.follicle_shadow")
    for outcome in ("reason=load", "reason=memory"):
        assert worker.submit(source_hash, tensor, gray, 1, primary, 0)
        assert worker._slot.acquire(timeout=5)
        worker._slot.release()
        assert outcome in caplog.text
    assert worker.submit(source_hash, tensor, gray, 1, primary, 0)
    try:
        assert started.wait(5)
        stop_file.touch()
        assert not worker.submit(source_hash, tensor, gray, 1, primary, 0)
    finally:
        release.set()
    assert worker._slot.acquire(timeout=5)
    worker._slot.release()
    assert "outcome=canceled" in caplog.text and "outcome=paused" in caplog.text
    assert "private" not in caplog.text


def test_restart_configuration_remains_opt_in_and_invalid_manifest_fails_closed(tmp_path):
    config = tmp_path / "allowlist.json"
    config.write_text('{"purpose": "INTERNAL_FOLLICLE_SHADOW", "allowed_upload_sha256": ["invalid"]}')
    assert not FollicleShadow.from_manifest(config).source_hashes
    config.write_text(json.dumps({"purpose": "INTERNAL_FOLLICLE_SHADOW", "allowed_upload_sha256": ["a" * 64]}))
    assert FollicleShadow.from_manifest(config).source_hashes == {"a" * 64}
    assert not FollicleShadow.from_manifest(None).source_hashes


def test_shadow_pilot_real_models_leave_api_db_pdf_and_zip_primary_only(
    doctor_access, active_case_lease, monkeypatch, tmp_path, caplog
):
    from backend.app.main import app
    from backend.app.routers import inference
    from backend.db.database import PredictionModel, SessionLocal
    from tests.helpers.fixture_factory import create_test_image, create_test_study

    source = tmp_path / "synthetic.png"
    assert cv2.imwrite(str(source), np.random.default_rng(44).integers(20, 180, (256, 320), dtype=np.uint8))
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    config = tmp_path / "allowlist.json"
    config.write_text(json.dumps({"purpose": "INTERNAL_FOLLICLE_SHADOW", "allowed_upload_sha256": [digest]}))
    worker = FollicleShadow.from_manifest(config)
    monkeypatch.setattr(inference, "follicle_shadow", worker)
    caplog.set_level(logging.INFO, logger="backend.services.follicle_shadow")
    cases = []
    with SessionLocal() as db:
        for _ in range(3):
            study = create_test_study(db, ma_co_so="FAC-DEFAULT-TEST", ma_nguoi_duoc_giao="test-doctor")
            image = create_test_image(db, study.id, duong_dan_tho=str(source))
            image.source_content_sha256 = digest
            cases.append((study.id, image.id))
        db.commit()

    with TestClient(app) as client:
        requests = []
        for study_id, image_id in cases:
            lease = active_case_lease(client, study_id)
            requests.append((image_id, {
                "X-Case-Lease-Token": lease["lease_token"],
                "X-Case-Page-Instance-Id": lease["page_instance_id"],
                "X-Case-Expected-Revision": "0",
                "Idempotency-Key": str(uuid4()),
            }))

        def predict(request):
            image_id, headers = request
            start = time.perf_counter()
            response = client.post(f"/api/predict/{image_id}?pixel_spacing_mm=0.2", headers=headers)
            return response, (time.perf_counter() - start) * 1000

        with ThreadPoolExecutor(max_workers=3) as pool:
            responses = list(pool.map(predict, requests))
        assert worker._slot.acquire(timeout=30)
        worker._slot.release()
        replay, _ = predict(requests[0])
        assert replay.status_code == 200 and replay.json()["idempotent_replay"] is True
        assert "outcome=compared" in caplog.text
        for (study_id, image_id), (response, _) in zip(cases, responses, strict=True):
            assert response.status_code == 200, response.text
            prediction = response.json()
            assert "shadow" not in prediction
            assert prediction["measurements"]["calibrated"] is True
            assert prediction["provenance"]["pixel_spacing_mm"] == 0.2
            assert prediction["provenance"]["checkpoint_sha256"] != worker._engine.model_checksum
            prediction_id = prediction["prediction_id"]
            with SessionLocal() as db:
                saved = db.get(PredictionModel, prediction_id)
                assert saved.raw_mask_rle == prediction["rle_mask"]
                assert "shadow" not in saved.response_extras_json
            reopened = client.get(f"/api/cases/{study_id}").json()["images"][0]
            assert reopened["prediction"]["rle_mask"] == prediction["rle_mask"]
            assert reopened["review"] is None
            pdf = client.get(f"/api/cases/{study_id}/report-preview")
            assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF-")
            bundle = client.get(f"/api/images/{image_id}/follicles.zip?kind=ai&prediction_id={prediction_id}")
            assert bundle.status_code == 200 and bundle.content.startswith(b"PK")
        def unavailable_checkpoint():
            raise OSError("private checkpoint detail")

        failed_worker = FollicleShadow([digest], unavailable_checkpoint)
        monkeypatch.setattr(inference, "follicle_shadow", failed_worker)
        image_id, original_headers = requests[0]
        new_headers = {**original_headers, "X-Case-Expected-Revision": "1", "Idempotency-Key": str(uuid4())}
        after_failure, _ = predict((image_id, new_headers))
        assert after_failure.status_code == 200, after_failure.text
        assert after_failure.json()["review_revision"] == 2
        assert "shadow" not in after_failure.json()
        assert failed_worker._slot.acquire(timeout=5)
        failed_worker._slot.release()
        assert "outcome=failed reason=load" in caplog.text
        assert "private checkpoint detail" not in caplog.text
        print("Concurrent primary response ms:", [round(elapsed, 1) for _, elapsed in responses])
        print(next(record.message for record in caplog.records if "outcome=compared" in record.message))
