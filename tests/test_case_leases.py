import uuid
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from backend.app import security
from backend.app.main import app
from backend.db.database import (
    AuditLogModel,
    Base,
    CaseLeaseModel,
    HITLEventModel,
    HITLSessionModel,
    ImageModel,
    PatientModel,
    PredictionModel,
    StudyModel,
    UserModel,
)

OWNER = {"tab_id": "tab-owner-00000001", "page_instance_id": "page-owner-00000001"}
OTHER = {"tab_id": "tab-other-00000002", "page_instance_id": "page-other-00000002"}


def payload_phat_hanh(identity, token_quyen_giu):
    return {"page_instance_id": identity["page_instance_id"], "lease_token": token_quyen_giu}


@pytest.fixture
def lease_api(tmp_path):
    db_engine = create_engine(
        f"sqlite:///{tmp_path / 'case-leases.sqlite3'}",
        connect_args={"check_same_thread": False, "timeout": 10},
    )
    Base.metadata.create_all(db_engine)
    test_session = sessionmaker(bind=db_engine, autoflush=False)
    with test_session() as db:
        db.add_all(
            [
                UserModel(id="lease-doctor", full_name="Doctor", role="DOCTOR"),
                UserModel(id="lease-admin", full_name="Admin", role="ADMIN"),
            ]
        )
        db.add(PatientModel(id="lease-patient", display_name="SYN-LEASE", patient_code="SYN-LEASE"))
        db.add(
            StudyModel(
                id="lease-study",
                assignee_id="lease-doctor",
                patient_id="lease-patient",
                study_date="2026-10-21",
                status="PENDING",
            )
        )
        db.commit()

    nguoi_dung_dang_hoat_dong = {
        "value": UserModel(id="lease-doctor", full_name="Doctor", role="DOCTOR")
    }

    def get_test_db():
        with test_session() as db:
            yield db

    app.dependency_overrides[security.get_current_user] = lambda: nguoi_dung_dang_hoat_dong["value"]
    from backend.db.database import lay_db

    app.dependency_overrides[lay_db] = get_test_db
    try:
        with TestClient(app) as client:
            yield client, nguoi_dung_dang_hoat_dong, test_session
    finally:
        app.dependency_overrides.pop(security.get_current_user, None)
        app.dependency_overrides.pop(lay_db, None)
        db_engine.dispose()


def duong_dan_quyen_giu(ma_ca_chup="lease-study"):
    return f"/api/workspace/cases/{ma_ca_chup}/lease"


def test_initial_intake_commits_case_and_selected_images_together(lease_api, monkeypatch, tmp_path):
    import json

    import cv2
    import numpy as np

    from backend.app.routers import inference

    client, _, test_session = lease_api
    uploads = tmp_path / "intake-uploads"
    monkeypatch.setattr(inference, "UPLOAD_DIR", str(uploads))
    pixels = np.full((192, 192), 90, dtype=np.uint8)
    pixels[16:176:2, 32:160] = 190
    left = cv2.imencode(".png", pixels)[1].tobytes()
    right = cv2.imencode(".png", np.rot90(pixels))[1].tobytes()
    data = {
        "case": json.dumps({"study_date": "2026-10-21", "active_ovary_side": "BOTH"}),
        "lateralities": ["L", "R"],
    }
    headers = {"Idempotency-Key": str(uuid.uuid4())}
    left_part = ("files", ("left.png", left, "image/png"))
    bad_image = b"invalid image" * 20
    broken = client.post(
        "/api/intake/cases",
        data={**data, "laterality_confirmations": [f"L:{sha256(left).hexdigest()}", f"R:{sha256(bad_image).hexdigest()}"]},
        headers=headers,
        files=[left_part, ("files", ("bad.png", bad_image, "image/png"))],
    )
    assert broken.status_code == 400, broken.text
    with test_session() as db:
        assert db.query(StudyModel).count() == 1
        assert db.query(ImageModel).count() == 0
    assert not list(uploads.glob("*"))

    files = [left_part, ("files", ("right.png", right, "image/png"))]
    data["laterality_confirmations"] = [f"L:{sha256(left).hexdigest()}", f"R:{sha256(right).hexdigest()}"]
    replace = inference.os.replace
    publish_count = 0

    def fail_second_publish(source, destination):
        nonlocal publish_count
        publish_count += 1
        if publish_count == 2:
            raise OSError("cannot publish the second attachment")
        return replace(source, destination)

    with monkeypatch.context() as patch:
        patch.setattr(inference.os, "replace", fail_second_publish)
        with pytest.raises(OSError, match="cannot publish the second attachment"):
            client.post("/api/intake/cases", data=data, headers=headers, files=files)
    with test_session() as db:
        assert db.query(StudyModel).count() == 1
        assert db.query(ImageModel).count() == 0
    assert not list(uploads.glob("*"))

    success = client.post("/api/intake/cases", data=data, headers=headers, files=files)
    assert success.status_code == 200, success.text
    replay = client.post("/api/intake/cases", data=data, headers=headers, files=files)
    assert replay.status_code == 200, replay.text
    assert replay.json()["study_id"] == success.json()["study_id"]
    assert [row["image_id"] for row in replay.json()["images"]] == [row["image_id"] for row in success.json()["images"]]
    with test_session() as db:
        assert db.query(StudyModel).count() == 2
        assert db.query(ImageModel).count() == 2
    assert len(list(uploads.iterdir())) == 2


def test_iqa_warning_override_records_reason_and_advances_revision_once(lease_api, monkeypatch, tmp_path):
    import numpy as np

    from backend.app.routers import inference

    client, _, test_session = lease_api
    path = tmp_path / "stored-image.png"
    path.touch()
    with test_session() as db:
        db.add(ImageModel(id="warn-image", study_id="lease-study", filename=path.name, raw_path=str(path)))
        db.commit()
    monkeypatch.setattr(inference, "decode_ultrasound_image", lambda *_: np.full((192, 192), 90, np.uint8))
    monkeypatch.setattr(
        inference.preprocessor,
        "validate_ultrasound_suitability",
        lambda _: {"is_suitable": True, "iqa_score": 0.64, "checklist": [{"status": "WARN"}]},
    )
    lease = client.post(duong_dan_quyen_giu(), json=OWNER).json()
    headers = {
        "X-Case-Lease-Token": lease["lease_token"],
        "X-Case-Page-Instance-Id": OWNER["page_instance_id"],
        "X-Case-Expected-Revision": "0",
    }
    url = "/api/images/warn-image/iqa-override"
    payload = {"reason": "Đã kiểm tra vùng quan tâm."}
    denied = client.post(url, headers={"X-Case-Expected-Revision": "0"}, json=payload)
    assert denied.status_code == 423, denied.text
    with monkeypatch.context() as patch:
        patch.setattr(inference.preprocessor, "validate_ultrasound_suitability", lambda _: {"is_suitable": False})
        rejected = client.post(url, headers=headers, json=payload)
        assert rejected.status_code == 422, rejected.text
    response = client.post(url, headers=headers, json=payload)
    assert response.status_code == 200, response.text
    assert response.json()["review_revision"] == 1
    replay = client.post(url, headers=headers, json=payload)
    assert replay.status_code == 200, replay.text
    assert replay.json()["review_revision"] == 1
    with test_session() as db:
        audit = db.query(AuditLogModel).filter_by(action_type="IMAGE_IQA_WARNING_OVERRIDE").one()
        assert audit.details["reason"] == "Đã kiểm tra vùng quan tâm."
        assert db.get(StudyModel, "lease-study").review_revision == 1


def test_case_lease_is_exclusive_token_bound_and_releasable(lease_api):
    client, _, _ = lease_api
    duong_dan = duong_dan_quyen_giu()
    first = client.post(duong_dan, json=OWNER)
    assert first.status_code == 200
    owner = first.json()
    assert owner["granted"] is True
    assert owner["owner_is_self"] is True
    assert len(owner["lease_token"]) >= 32

    contender = client.post(duong_dan, json=OTHER)
    assert contender.status_code == 200
    assert contender.json()["granted"] is False
    assert contender.json()["owner_is_self"] is True

    bad_token = client.post(
        duong_dan,
        json={**OWNER, "lease_token": "x" * 40},
    )
    assert bad_token.json()["granted"] is False
    cloned_page = client.post(
        duong_dan,
        json={**OWNER, "page_instance_id": "page-clone-00000001", "lease_token": owner["lease_token"]},
    )
    assert cloned_page.json()["granted"] is False

    renewed = client.post(
        duong_dan,
        json={**OWNER, "lease_token": owner["lease_token"]},
    )
    assert renewed.json()["granted"] is True
    assert renewed.json()["lease_token"] == owner["lease_token"]

    denied_release = client.request("DELETE", duong_dan, json=payload_phat_hanh(OTHER, owner["lease_token"]))
    assert denied_release.status_code == 200
    assert denied_release.json()["released"] is False

    released = client.request("DELETE", duong_dan, json=payload_phat_hanh(OWNER, owner["lease_token"]))
    assert released.json()["released"] is True
    assert client.post(duong_dan, json=OTHER).json()["granted"] is True


def test_case_lease_owner_is_self_distinguishes_other_users(lease_api):
    client, current_user_holder, test_session = lease_api
    with test_session() as db:
        db.add(UserModel(id="other-doctor", full_name="Other Doctor", role="DOCTOR"))
        db.commit()
    duong_dan = duong_dan_quyen_giu()
    first = client.post(duong_dan, json=OWNER).json()
    assert first["granted"] is True
    assert first["owner_is_self"] is True

    # Same doctor, different tab
    contender_self = client.post(duong_dan, json=OTHER).json()
    assert contender_self["granted"] is False
    assert contender_self["owner_is_self"] is True

    # Switch current doctor to other-doctor
    current_user_holder["value"] = UserModel(
        id="other-doctor", full_name="Other Doctor", role="DOCTOR"
    )
    # Give other-doctor permission on case
    with test_session() as db:
        study = db.query(StudyModel).filter_by(id="lease-study").one()
        study.assignee_id = "other-doctor"
        db.commit()
    contender_other = client.post(duong_dan, json=OTHER).json()
    assert contender_other["granted"] is False
    assert contender_other["owner_is_self"] is False


def test_delayed_heartbeat_cannot_recreate_a_released_lease(lease_api):
    client, _, _ = lease_api
    owner = client.post(duong_dan_quyen_giu(), json=OWNER).json()
    assert client.request("DELETE", duong_dan_quyen_giu(), json=payload_phat_hanh(OWNER, owner["lease_token"])).json()[
        "released"
    ]
    late = client.post(duong_dan_quyen_giu(), json={**OWNER, "lease_token": owner["lease_token"]}).json()
    assert late["granted"] is False
    assert client.post(duong_dan_quyen_giu(), json=OTHER).json()["granted"] is True


def test_expired_heartbeat_cannot_renew_without_reacquiring(lease_api):
    client, _, test_session = lease_api
    owner = client.post(duong_dan_quyen_giu(), json=OWNER).json()
    with test_session() as db:
        db.execute(text("UPDATE khoa_ca_kham SET khoa_luc = '1999-12-31 23:59:00', het_han_luc = '2000-01-01 00:00:00' WHERE ca_kham_id = 'lease-study'"))
        db.commit()
    late = client.post(duong_dan_quyen_giu(), json={**OWNER, "lease_token": owner["lease_token"]}).json()
    assert late["granted"] is False
    assert client.post(duong_dan_quyen_giu(), json=OTHER).json()["granted"] is True


def test_lease_commit_acknowledgement_failure_returns_persisted_token(lease_api, monkeypatch):
    _, nguoi_dung_dang_hoat_dong, test_session = lease_api
    from backend.services.case_lease_service import bam_token_quyen_giu, chiem_giu_quyen_giu_ca_benh

    with test_session() as db:
        real_commit = db.commit

        def commit_then_lose_acknowledgement():
            real_commit()
            raise RuntimeError("simulated lost lease commit acknowledgement")

        def fail_rollback():
            raise RuntimeError("simulated lease rollback failure")

        monkeypatch.setattr(db, "commit", commit_then_lose_acknowledgement)
        monkeypatch.setattr(db, "rollback", fail_rollback)
        result = chiem_giu_quyen_giu_ca_benh(
            db,
            "lease-study",
            nguoi_dung_dang_hoat_dong["value"],
            OWNER["tab_id"],
            OWNER["page_instance_id"],
            None,
        )

    assert result["granted"] is True
    assert len(result["lease_token"]) >= 32
    with test_session() as db:
        lease = db.get(CaseLeaseModel, "lease-study")
        assert lease is not None
        assert lease.token_hash == bam_token_quyen_giu(result["lease_token"])


def test_lease_release_commit_acknowledgement_failure_reports_persisted_release(lease_api, monkeypatch):
    client, nguoi_dung_dang_hoat_dong, test_session = lease_api
    from backend.services.case_lease_service import giai_phong_quyen_giu_ca_benh

    lease_response = client.post(duong_dan_quyen_giu(), json=OWNER)
    assert lease_response.status_code == 200
    token = lease_response.json()["lease_token"]

    with test_session() as db:
        real_commit = db.commit

        def commit_then_lose_acknowledgement():
            real_commit()
            raise RuntimeError("simulated lost release acknowledgement")

        def fail_rollback():
            raise RuntimeError("simulated release rollback failure")

        monkeypatch.setattr(db, "commit", commit_then_lose_acknowledgement)
        monkeypatch.setattr(db, "rollback", fail_rollback)
        result = giai_phong_quyen_giu_ca_benh(
            db,
            "lease-study",
            nguoi_dung_dang_hoat_dong["value"],
            token,
            OWNER["page_instance_id"],
        )

    assert result["released"] is True
    with test_session() as db:
        assert db.get(CaseLeaseModel, "lease-study") is None


def test_case_lease_validates_identity_case_state_and_role(lease_api):
    client, nguoi_dung_dang_hoat_dong, test_session = lease_api
    duong_dan = duong_dan_quyen_giu()
    assert client.post(duong_dan, json={**OWNER, "tab_id": "  "}).status_code == 422
    assert client.post(duong_dan_quyen_giu("absent"), json=OWNER).status_code == 404

    with test_session() as db:
        study = db.get(StudyModel, "lease-study")
        study.status = "APPROVED"
        db.commit()
    assert client.post(duong_dan, json=OWNER).status_code == 409

    nguoi_dung_dang_hoat_dong["value"] = UserModel(
        id="lease-admin", full_name="Admin", role="ADMIN"
    )
    assert client.post(duong_dan, json=OWNER).status_code == 403


def test_expired_lease_can_be_taken_over_atomically(lease_api):
    client, _, test_session = lease_api
    duong_dan = duong_dan_quyen_giu()
    first = client.post(duong_dan, json=OWNER).json()
    with test_session() as db:
        lease = db.execute(text("SELECT ca_kham_id FROM khoa_ca_kham WHERE ca_kham_id = 'lease-study'")).first()
        assert lease is not None
        db.execute(text("UPDATE khoa_ca_kham SET khoa_luc = '1999-12-31 23:59:00', het_han_luc = '2000-01-01 00:00:00' WHERE ca_kham_id = 'lease-study'"))
        db.commit()

    contenders = [
        {"tab_id": "tab-other-00000002", "page_instance_id": "page-other-00000002"},
        {"tab_id": "tab-other-00000003", "page_instance_id": "page-other-00000003"},
    ]

    def acquire(identity):
        return client.post(duong_dan, json=identity).json()

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(acquire, contenders))
    assert sum(result["granted"] for result in results) == 1
    assert (
        client.request("DELETE", duong_dan, json=payload_phat_hanh(OWNER, first["lease_token"])).json()["released"]
        is False
    )


def test_active_lease_is_required_for_review_writes(lease_api):
    client, _, _ = lease_api
    duong_dan = duong_dan_quyen_giu()
    lease = client.post(duong_dan, json=OWNER).json()
    body = {
        "study_id": "lease-study",
        "expected_revision": 0,
        "request_id": "lease-review-attempt",
        "reviews": [],
        "page_instance_id": OWNER["page_instance_id"],
    }

    assert client.post("/api/reviews/batch", json=body).status_code == 423
    wrong_token = {**body, "lease_token": "x" * 40}
    assert client.post("/api/reviews/batch", json=wrong_token).status_code == 423
    wrong_page = {
        **body,
        "lease_token": lease["lease_token"],
        "page_instance_id": "page-clone-00000001",
    }
    assert client.post("/api/reviews/batch", json=wrong_page).status_code == 423

    owner_attempt = {**body, "lease_token": lease["lease_token"]}
    # The owner passes the lease guard and reaches the normal empty-review validation.
    assert client.post("/api/reviews/batch", json=owner_attempt).status_code == 422


def test_review_writes_require_a_lease_after_expiry_or_release(lease_api):
    client, _, test_session = lease_api
    body = {
        "study_id": "lease-study",
        "expected_revision": 0,
        "request_id": "lease-required-after-revoke",
        "reviews": [],
        "page_instance_id": OWNER["page_instance_id"],
    }

    assert client.post("/api/reviews/batch", json=body).status_code == 423
    lease = client.post(duong_dan_quyen_giu(), json=OWNER).json()
    assert lease["granted"] is True

    with test_session() as db:
        db.execute(text("UPDATE khoa_ca_kham SET khoa_luc = '1999-12-31 23:59:00', het_han_luc = '2000-01-01 00:00:00' WHERE ca_kham_id = 'lease-study'"))
        db.commit()

    expired_attempt = {
        **body,
        "lease_token": lease["lease_token"],
        "page_instance_id": OWNER["page_instance_id"],
    }
    assert client.post("/api/reviews/batch", json=expired_attempt).status_code == 423

    client.request("DELETE", duong_dan_quyen_giu(), json=payload_phat_hanh(OWNER, lease["lease_token"]))
    assert client.post("/api/reviews/batch", json=body).status_code == 423


def test_image_calibration_requires_the_active_case_lease(lease_api):
    client, _, test_session = lease_api
    with test_session() as db:
        db.add(
            ImageModel(
                id="lease-image",
                study_id="lease-study",
                filename="lease.png",
                raw_path="lease.png",
                width=100,
                height=100,
                pixel_spacing_mm=0.2,
            )
        )
        db.commit()

    calibration_url = "/api/images/lease-image/calibrate?pixel_spacing_mm=0.4"
    expected_revision = {"X-Case-Expected-Revision": "0"}
    assert client.post(calibration_url, headers=expected_revision).status_code == 423
    with test_session() as db:
        assert db.get(ImageModel, "lease-image").pixel_spacing_mm == 0.2

    lease = client.post(duong_dan_quyen_giu(), json=OWNER).json()
    headers = {
        "X-Case-Lease-Token": lease["lease_token"],
        "X-Case-Page-Instance-Id": OWNER["page_instance_id"],
        "X-Case-Expected-Revision": "0",
    }
    phan_hoi = client.post(calibration_url, headers=headers)
    assert phan_hoi.status_code == 200, phan_hoi.text
    assert phan_hoi.json()["review_revision"] == 1
    headers["X-Case-Expected-Revision"] = "1"

    with test_session() as db:
        db.execute(text("UPDATE khoa_ca_kham SET khoa_luc = '1999-12-31 23:59:00', het_han_luc = '2000-01-01 00:00:00' WHERE ca_kham_id = 'lease-study'"))
        db.commit()
    assert client.post(calibration_url, headers=headers).status_code == 423
    with test_session() as db:
        assert db.get(ImageModel, "lease-image").pixel_spacing_mm == 0.4
    released = client.request("DELETE", duong_dan_quyen_giu(), json=payload_phat_hanh(OWNER, lease["lease_token"]))
    assert released.json()["released"] is True
    assert client.post(calibration_url, headers=headers).status_code == 423
    with test_session() as db:
        assert db.get(ImageModel, "lease-image").pixel_spacing_mm == 0.4


def test_upload_iqa_and_prediction_writes_require_the_active_lease(lease_api, monkeypatch, tmp_path):
    from types import SimpleNamespace

    import cv2
    import numpy as np

    from backend.app.routers import inference

    client, _, test_session = lease_api
    with test_session() as db:
        study = db.get(StudyModel, "lease-study")
        study.ovary_side = "BOTH"
        # The first upload to a new PENDING case is lease-free by contract.
        # This test covers writes to an already active case.
        study.status = "ANALYZED"
        db.commit()
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir()
    monkeypatch.setattr(inference, "UPLOAD_DIR", str(upload_dir))
    decode_calls = []

    def tracked_decode(*_args, **_kwargs):
        decode_calls.append(True)
        return np.full((128, 128), 127, dtype=np.uint8)

    monkeypatch.setattr(
        inference,
        "decode_ultrasound_image",
        tracked_decode,
    )
    monkeypatch.setattr(
        inference.preprocessor,
        "validate_ultrasound_suitability",
        lambda _image: {
            "is_suitable": True,
            "iqa_score": 0.95,
            "checklist": [],
            "error_message": "",
            "laplacian_variance": 1.0,
            "contrast_std": 2.0,
        },
    )

    encoded, byte_anh = cv2.imencode(".png", np.full((128, 128), 127, dtype=np.uint8))
    assert encoded
    map_encoded, map_buffer = cv2.imencode(".png", np.zeros((512, 512, 4), dtype=np.uint8))
    assert map_encoded
    uncertainty_map_png = map_buffer.tobytes()
    upload_args = {
        "data": {"study_id": "lease-study", "laterality": "R", "laterality_confirmation": f"R:{sha256(byte_anh.tobytes()).hexdigest()}"},
        "files": {"file": ("right.png", byte_anh.tobytes(), "image/png")},
    }
    assert client.post("/api/upload", **upload_args).status_code == 423
    assert decode_calls == []
    with test_session() as db:
        assert db.query(ImageModel).filter_by(study_id="lease-study").count() == 0
    assert list(upload_dir.iterdir()) == []

    lease = client.post(duong_dan_quyen_giu(), json=OWNER).json()
    headers = {
        "X-Case-Lease-Token": lease["lease_token"],
        "X-Case-Page-Instance-Id": OWNER["page_instance_id"],
        "X-Case-Expected-Revision": "0",
    }
    uploaded = client.post("/api/upload", headers=headers, **upload_args)
    assert uploaded.status_code == 200, uploaded.text
    assert uploaded.json()["review_revision"] == 1
    headers["X-Case-Expected-Revision"] = "1"
    assert len(decode_calls) == 1
    ma_anh = uploaded.json()["image_id"]

    validate_url = f"/api/validate-image?image_id={ma_anh}"
    decode_calls.clear()
    assert client.post(validate_url).status_code == 423
    assert decode_calls == []
    assert client.post(validate_url, headers=headers).status_code == 200
    assert len(decode_calls) == 1
    with test_session() as db:
        assert db.query(AuditLogModel).filter_by(action_type="VALIDATE_IQA").count() == 1

    adapter = SimpleNamespace(
        is_loaded=True,
        architecture="Test U-Net",
        engine=SimpleNamespace(
            model_checksum="a" * 64,
            threshold=0.5,
            rle_to_mask=lambda _rle: np.zeros((512, 512), dtype=np.uint8),
            trich_xuat_danh_sach_caliper_va_danh_sach_phep_do=lambda _mask, pixel_spacing_mm: {
                "calibrated": True,
                "pixel_spacing_mm": pixel_spacing_mm,
            },
        ),
    )
    inference_result = {
        "confidence_score": 0.95,
        "provenance": {"model_checksum": "a" * 64, "model_version": "test"},
        "rle_mask": {"shape": [512, 512], "first_val": 0, "counts": [262144]},
        "measurements": {
            "has_lesion": False,
            "total_lesions": 0,
            "lesions": [],
            "max_diameter_mm": None,
            "ortho_diameter_mm": None,
            "total_area_cm2": None,
        },
        "overlay_base64": "data:image/png;base64,",
        "uncertainty_map_png": uncertainty_map_png,
        "quality_gate": {},
        "uncertainty": {},
        "timings": {},
    }
    monkeypatch.setattr(
        inference.preprocessor,
        "preprocess_for_inference",
        lambda _image, *args, **kwargs: (
            None,
            np.zeros((512, 512), dtype=np.uint8),
            {"scale": 4.0, "pad_w": 0, "pad_h": 0, "new_w": 512, "new_h": 512},
            {
                "iqa_score": 0.95,
                "laplacian_variance": 1.0,
                "contrast_std": 2.0,
                "shadow_ratio": 0.0,
                "flags": [],
                "is_acceptable": True,
                "message": "",
            },
        ),
    )
    prediction_calls = []

    def tracked_predict(*_args, **_kwargs):
        prediction_calls.append(True)
        return inference_result

    monkeypatch.setattr(
        inference,
        "model_registry",
        SimpleNamespace(
            lay_bo_chuyen_doi_chinh=lambda: adapter,
            get_adapter=lambda _key: None,
            lua_chon_mo_hinh={},
            predict=tracked_predict,
        ),
    )

    prediction_url = f"/api/predict/{ma_anh}?pixel_spacing_mm=0.4"
    assert client.post(prediction_url).status_code == 423
    assert prediction_calls == []
    missing_revision_headers = {key: value for key, value in headers.items() if key != "X-Case-Expected-Revision"}
    missing_revision = client.post(prediction_url, headers=missing_revision_headers)
    with test_session() as db:
        missing_revision_state = {
            "predictions": db.query(PredictionModel).filter_by(image_id=ma_anh).count(),
            "review_revision": db.get(StudyModel, "lease-study").review_revision,
            "audit_logs": db.query(AuditLogModel).filter_by(action_type="RUN_PREDICTION").count(),
        }
    assert missing_revision.status_code == 422 and missing_revision_state == {
        "predictions": 0,
        "review_revision": 1,
        "audit_logs": 0,
    }, (
        f"expected a revision rejection with no writes; got status={missing_revision.status_code}, state={missing_revision_state}"
    )
    assert prediction_calls == []

    stale_headers = {**headers, "X-Case-Expected-Revision": "0"}
    stale_revision = client.post(prediction_url, headers=stale_headers)
    with test_session() as db:
        stale_revision_state = {
            "predictions": db.query(PredictionModel).filter_by(image_id=ma_anh).count(),
            "review_revision": db.get(StudyModel, "lease-study").review_revision,
            "audit_logs": db.query(AuditLogModel).filter_by(action_type="RUN_PREDICTION").count(),
        }
    assert stale_revision.status_code == 409 and stale_revision_state == {
        "predictions": 0,
        "review_revision": 1,
        "audit_logs": 0,
    }, (
        f"expected a stale revision rejection with no writes; got status={stale_revision.status_code}, state={stale_revision_state}"
    )
    assert prediction_calls == []

    current_headers = {
        **headers,
        "X-Case-Expected-Revision": "1",
        "Idempotency-Key": str(uuid.uuid4()),
    }
    predicted = client.post(prediction_url, headers=current_headers)
    assert predicted.status_code == 200, predicted.text
    assert predicted.json()["review_revision"] == 2
    assert len(prediction_calls) == 1
    assert predicted.json()["ai_diagnosis"]["status"] in {"PREDICTED", "ABSTAIN", "UNAVAILABLE"}
    assert predicted.json()["ai_diagnosis"]["research_use_only"] is True
    # Since c4ab355 every prediction carries the 7-tier summary; it must stay an
    # unconfirmed AI suggestion until a physician confirms it.
    unified = predicted.json()["unified_findings"]
    assert unified["physician_confirmed"] is False
    assert unified["requires_clinician_confirmation"] is True
    assert "uncertainty_map_base64" not in predicted.json()
    with test_session() as db:
        du_doan = db.query(PredictionModel).filter_by(image_id=ma_anh).one()
        assert du_doan.id == predicted.json()["prediction_id"]
        assert "uncertainty_map_png" not in PredictionModel.__table__.columns
        assert db.get(StudyModel, "lease-study").status == "ANALYZED"
        assert db.get(StudyModel, "lease-study").review_revision == 2

    replayed = client.post(prediction_url, headers=current_headers)
    assert replayed.status_code == 200, replayed.text
    assert replayed.json()["idempotent_replay"] is True
    assert replayed.json()["prediction_id"] == predicted.json()["prediction_id"]
    assert replayed.json()["review_revision"] == 2
    assert len(prediction_calls) == 1
    with test_session() as db:
        assert db.query(PredictionModel).filter_by(image_id=ma_anh).count() == 1
        assert db.query(AuditLogModel).filter_by(action_type="RUN_PREDICTION").count() == 1

    calibration_headers = {**current_headers, "X-Case-Expected-Revision": "2"}
    # Only clinician-entered sources may be asserted by the client; automatic or DICOM provenance cannot.
    for claimed_source in ("auto_scalebar", "DICOM", "ruler_detection"):
        claimed = client.post(
            f"/api/images/{ma_anh}/calibrate?pixel_spacing_mm=0.4&calibration_source={claimed_source}",
            headers=calibration_headers,
        )
        assert claimed.status_code == 422, claimed.text
    with test_session() as db:
        assert db.get(StudyModel, "lease-study").review_revision == 2
    calibrated = client.post(
        f"/api/images/{ma_anh}/calibrate?pixel_spacing_mm=0.4&calibration_source=MANUAL",
        headers=calibration_headers,
    )
    assert calibrated.status_code == 200, calibrated.text
    assert calibrated.json()["review_revision"] == 3

    stale_replay = client.post(prediction_url, headers=current_headers)
    assert stale_replay.status_code == 409, stale_replay.text
    assert "review_revision" not in stale_replay.json()
    assert len(prediction_calls) == 1
    with test_session() as db:
        assert db.query(PredictionModel).filter_by(image_id=ma_anh).count() == 1
        assert db.get(StudyModel, "lease-study").review_revision == 3
        assert db.query(AuditLogModel).filter_by(action_type="RUN_PREDICTION").count() == 1

    # The writer lock is released while models run; a revision committed by another
    # writer during inference must still make the final CAS reject the result.
    def competing_write_during_inference(*_args, **_kwargs):
        prediction_calls.append(True)
        with test_session() as db:
            db.get(StudyModel, "lease-study").review_revision = 4
            db.commit()
        return inference_result

    monkeypatch.setattr(inference.model_registry, "predict", competing_write_during_inference)
    raced = client.post(
        prediction_url,
        headers={**current_headers, "X-Case-Expected-Revision": "3", "Idempotency-Key": str(uuid.uuid4())},
    )
    assert raced.status_code == 409, raced.text
    assert len(prediction_calls) == 2
    with test_session() as db:
        assert db.query(PredictionModel).filter_by(image_id=ma_anh).count() == 1
        assert db.get(StudyModel, "lease-study").review_revision == 4
        assert db.query(AuditLogModel).filter_by(action_type="RUN_PREDICTION").count() == 1

    case_detail = client.get("/api/cases/lease-study")
    assert case_detail.status_code == 200, case_detail.text
    assert "uncertainty_map_base64" not in case_detail.json()["images"][0]["prediction"]


def test_prediction_is_rejected_for_reviewed_study_before_model_or_lease_checks(lease_api, monkeypatch):
    from types import SimpleNamespace

    from backend.app.routers import inference

    client, _, test_session = lease_api
    with test_session() as db:
        db.add(
            ImageModel(
                id="sample_reviewed-image",
                study_id="lease-study",
                filename="sample_reviewed.png",
                laterality="L",
                raw_path="missing-synthetic-image.png",
            )
        )
        db.get(StudyModel, "lease-study").status = "REVIEWED"
        db.commit()

    monkeypatch.setattr(
        inference,
        "model_registry",
        SimpleNamespace(lay_bo_chuyen_doi_chinh=lambda: SimpleNamespace(is_loaded=False)),
    )
    phan_hoi = client.post("/api/predict/sample_reviewed-image")
    assert phan_hoi.status_code == 409
    assert phan_hoi.json()["detail"] == "Ca khám đã hoàn tất rà soát hoặc đã khóa, không thể chạy lại dự đoán AI."


@pytest.mark.parametrize(
    ("status", "expected_http"),
    [("REVIEWED", 200), ("SIGNED_PRELIM", 409), ("APPROVED", 409), ("LOCKED", 409)],
)
def test_clinical_correction_lease_respects_case_status(lease_api, status, expected_http):
    client, _, test_session = lease_api
    with test_session() as db:
        db.get(StudyModel, "lease-study").status = status
        db.commit()

    response = client.post(duong_dan_quyen_giu(), json=OWNER)
    assert response.status_code == expected_http, response.text
    if status == "REVIEWED":
        assert response.json()["granted"] is True
        assert response.json()["lease_token"]
    else:
        with test_session() as db:
            assert db.query(CaseLeaseModel).filter_by(study_id="lease-study").count() == 0


def test_retired_case_delete_preserves_study_and_lease(lease_api):
    client, nguoi_dung_dang_hoat_dong, test_session = lease_api
    lease = client.post(duong_dan_quyen_giu(), json=OWNER).json()
    assert lease["granted"] is True

    nguoi_dung_dang_hoat_dong["value"] = UserModel(
        id="lease-admin", full_name="Admin", role="ADMIN"
    )
    phan_hoi = client.delete("/api/cases/lease-study")
    assert phan_hoi.status_code == 405

    with test_session() as db:
        db.execute(text("UPDATE khoa_ca_kham SET khoa_luc = '1999-12-31 23:59:00', het_han_luc = '2000-01-01 00:00:00'"))
        db.commit()
    assert client.delete("/api/cases/lease-study").status_code == 405
    with test_session() as db:
        assert db.get(StudyModel, "lease-study") is not None
        assert db.get(CaseLeaseModel, "lease-study") is not None


def test_hitl_session_and_event_writes_require_the_active_lease(lease_api):
    client, _, test_session = lease_api
    with test_session() as db:
        db.add(
            ImageModel(
                id="lease-hitl-image",
                study_id="lease-study",
                filename="lease.png",
                raw_path="lease.png",
                width=100,
                height=100,
            )
        )
        db.commit()

    session_body = {"study_id": "lease-study", "participant_code": "LEASE-HITL"}
    assert client.post("/api/hitl/sessions", json=session_body).status_code == 423
    with test_session() as db:
        assert db.query(HITLSessionModel).filter_by(study_id="lease-study").count() == 0

    lease = client.post(duong_dan_quyen_giu(), json=OWNER).json()
    headers = {
        "X-Case-Lease-Token": lease["lease_token"],
        "X-Case-Page-Instance-Id": OWNER["page_instance_id"],
    }
    created = client.post("/api/hitl/sessions", json=session_body, headers=headers)
    assert created.status_code == 200, created.text
    session_id = created.json()["id"]
    event = {
        "events": [
            {
                "event_id": str(uuid.uuid4()),
                "task_id": str(uuid.uuid4()),
                "image_id": "lease-hitl-image",
                "seq": 1,
                "event_type": "PREDICTION_VIEWED",
                "client_utc": "2026-10-21T12:00:00Z",
                "elapsed_ms": 1.0,
                "session_elapsed_ms": 1.0,
            }
        ]
    }

    event_url = f"/api/hitl/sessions/{session_id}/events"
    assert client.post(event_url, json=event).status_code == 423
    with test_session() as db:
        assert db.query(HITLEventModel).filter_by(session_id=session_id).count() == 0

    saved = client.post(event_url, json=event, headers=headers)
    assert saved.status_code == 200, saved.text
    assert saved.json()["accepted_count"] == 1
