"""Workstream J: failures must be distinguishable, leave data untouched, and keep patient data out of logs."""

from types import SimpleNamespace

import numpy as np
import pytest
from sqlalchemy import text

from backend.db.database import AuditLogModel, ImageModel, PredictionModel, SessionLocal, StudyModel
from backend.services.inference_engine import InvalidModelOutputError
from backend.services.model_service import InferenceBusyError
from tests.test_case_leases import OWNER, duong_dan_quyen_giu, lease_api  # noqa: F401  (fixture)


def test_database_errors_do_not_echo_sql_parameters():
    with SessionLocal() as db, pytest.raises(Exception) as caught:
        db.execute(text("SELECT * FROM no_such_table WHERE pid = :pid"), {"pid": "PID-SENTINEL-123456789"})
    assert "PID-SENTINEL-123456789" not in str(caught.value)


@pytest.mark.parametrize(
    ("failure", "status", "reason"),
    [
        (InvalidModelOutputError("Model inference produced non-finite probabilities."), 502, "INVALID_MODEL_OUTPUT"),
        (RuntimeError("CUDA error: out of memory"), 503, "INFERENCE_RUNTIME_FAILURE"),
        (InferenceBusyError("Inference queue is full"), 503, "INFERENCE_BUSY"),
    ],
)
def test_inference_failure_is_classified_and_writes_nothing(lease_api, monkeypatch, tmp_path, failure, status, reason):  # noqa: F811
    from backend.app.routers import inference

    client, _, test_session = lease_api
    anh = tmp_path / "source.png"
    anh.write_bytes(b"not decoded; decoder is stubbed")
    with test_session() as db:
        db.get(StudyModel, "lease-study").status = "ANALYZED"
        db.get(StudyModel, "lease-study").review_revision = 1
        db.add(ImageModel(id="err-image", study_id="lease-study", filename="s.png", laterality="L", raw_path=str(anh)))
        db.commit()

    monkeypatch.setattr(inference, "decode_ultrasound_image", lambda *_a, **_k: np.full((128, 128), 127, np.uint8))
    monkeypatch.setattr(inference.preprocessor, "validate_ultrasound_suitability", lambda _i: {"is_suitable": True})
    monkeypatch.setattr(
        inference.preprocessor,
        "preprocess_for_inference",
        lambda *_a, **_k: (None, np.zeros((512, 512), np.uint8), {"scale": 1.0}, {"iqa_score": 0.9}),
    )

    def failing_predict(*_a, **_k):
        raise failure

    monkeypatch.setattr(
        inference,
        "model_registry",
        SimpleNamespace(
            lay_bo_chuyen_doi_chinh=lambda: SimpleNamespace(is_loaded=True),
            get_adapter=lambda _key: None,  # no follicle co-routing in this contract test
            predict=failing_predict,
        ),
    )
    lease = client.post(duong_dan_quyen_giu(), json=OWNER).json()
    headers = {
        "X-Case-Lease-Token": lease["lease_token"],
        "X-Case-Page-Instance-Id": OWNER["page_instance_id"],
        "X-Case-Expected-Revision": "1",
    }

    phan_hoi = client.post("/api/predict/err-image", headers=headers)

    assert phan_hoi.status_code == status, phan_hoi.text
    assert phan_hoi.headers["X-Model-Unavailability-Reason"] == reason
    assert isinstance(phan_hoi.json()["detail"], str) and phan_hoi.json()["detail"]
    with test_session() as db:
        assert db.query(PredictionModel).filter_by(image_id="err-image").count() == 0
        assert db.query(AuditLogModel).filter_by(action_type="RUN_PREDICTION").count() == 0
        assert db.get(StudyModel, "lease-study").review_revision == 1
