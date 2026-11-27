"""Research integration must never imply serving or clinical validation."""

import hashlib
import json
from pathlib import Path

import numpy as np
import pytest
import torch
from safetensors.torch import save

from backend.services.model_service import NNUNetAdapter, SoDangKyMoHinh, _ReferenceModelAdapter


def test_registry_describes_unimplemented_and_research_native_models():
    info = _ReferenceModelAdapter("s4m").get_info()
    assert info["integration_status"] == "NATIVE_NOT_IMPLEMENTED"
    assert info["native_loader_available"] is False
    assert info["serving_eligible"] is False
    native = NNUNetAdapter(device="cpu").get_info()
    assert native["integration_status"] == "NOT_LOADED"
    assert native["native_loader_available"] is True
    assert native["research_only"] is True
    assert native["serving_eligible"] is False


def test_loaded_research_adapter_cannot_run_through_serving_registry():
    adapter = NNUNetAdapter(device="cpu")
    adapter.is_loaded = True
    adapter.CHE_DO_BO_CHUYEN_DOI = "NATIVE"
    registry = SoDangKyMoHinh.__new__(SoDangKyMoHinh)
    registry.adapters = {"nnunet": adapter}
    with pytest.raises(ValueError, match="research-only"):
        registry.predict(None, None, model_key="nnunet")
    assert adapter.get_info()["integration_status"] == "LOADED_RESEARCH"


@pytest.mark.parametrize("with_prior_prediction", [False, True])
@pytest.mark.parametrize("model_key", ["nnunet", "follicle_unet"])
def test_clinical_route_rejects_unavailable_adapter_even_on_replay(
    doctor_access,
    active_case_lease,
    tmp_path,
    monkeypatch,
    with_prior_prediction,
    model_key,
):
    from uuid import uuid4

    import cv2
    from fastapi.testclient import TestClient

    from backend.app.config import model_registry
    from backend.app.main import app
    from backend.db.database import PredictionModel, SessionLocal
    from backend.services.pcos_classifier import pcos_classifier
    from tests.helpers.fixture_factory import create_test_image, create_test_study
    from tests.helpers.synthetic_inference import bat_suy_luan_tong_hop

    bat_suy_luan_tong_hop(monkeypatch, model_registry)
    if model_key == "nnunet":
        research = NNUNetAdapter(device="cpu")
        research.is_loaded = True
        research.CHE_DO_BO_CHUYEN_DOI = "NATIVE"
        monkeypatch.setitem(model_registry.adapters, "nnunet", research)
        # Even if the automatic router finds a loaded candidate, it must apply
        # the same research-only exclusion as explicit selection.
        monkeypatch.setitem(model_registry.adapters, "follicle_unet", research)
    else:
        # The hash-verified follicle checkpoint may be installed; force the
        # unavailable state under test instead of depending on the workstation.
        follicle = model_registry.get_adapter("follicle_unet")
        monkeypatch.setattr(follicle, "is_loaded", False)
        monkeypatch.setattr(follicle, "engine", None)
        assert model_registry.get_adapter("follicle_unet").is_loaded is False
    monkeypatch.setattr(
        pcos_classifier, "predict",
        lambda _: {"suggested_label": "PCOS", "pcos_probability": 1.0},
    )
    calls = []
    predict = model_registry.predict

    def record_prediction(*args, **kwargs):
        calls.append(kwargs["model_key"])
        return predict(*args, **kwargs)

    monkeypatch.setattr(model_registry, "predict", record_prediction)
    pixels = np.random.default_rng(314).integers(30, 190, (180, 360, 3), dtype=np.uint8)
    image_path = tmp_path / "synthetic.png"
    assert cv2.imwrite(str(image_path), pixels)
    with SessionLocal() as db:
        study = create_test_study(db, ma_co_so="FAC-DEFAULT-TEST")
        image = create_test_image(db, study.id, duong_dan_tho=str(image_path))
        study_id, image_id = study.id, image.id
    with TestClient(app) as client:
        lease = active_case_lease(client, study_id)
        headers = {
            "X-Case-Lease-Token": lease["lease_token"],
            "X-Case-Page-Instance-Id": lease["page_instance_id"],
            "X-Case-Expected-Revision": "0",
            "Idempotency-Key": str(uuid4()),
        }
        if with_prior_prediction:
            response = client.post(f"/api/predict/{image_id}", headers=headers)
            assert response.status_code == 200, response.text
            headers["X-Case-Expected-Revision"] = str(response.json()["review_revision"])
        with SessionLocal() as db:
            before = db.query(PredictionModel).count()
        response = client.post(f"/api/predict/{image_id}?model_key={model_key}", headers=headers)
        assert response.status_code == 503, response.json().get("detail", response.status_code)
        assert calls == ([None] if with_prior_prediction else [])
        with SessionLocal() as db:
            assert db.query(PredictionModel).count() == before


@pytest.fixture
def native_manifest(tmp_path):
    from dynamic_network_architectures.architectures.unet import PlainConvUNet

    kwargs = dict(
        n_stages=2,
        features_per_stage=[2, 4],
        kernel_sizes=[[3, 3]] * 2,
        strides=[[1, 1], [2, 2]],
        n_conv_per_stage=[1, 1],
        n_conv_per_stage_decoder=[1],
        conv_bias=True,
        norm_op_kwargs={"eps": 1e-5, "affine": True},
        nonlin_kwargs={"inplace": True},
        dropout_op_kwargs=None,
    )
    net = PlainConvUNet(
        **kwargs,
        input_channels=1,
        num_classes=2,
        conv_op=torch.nn.Conv2d,
        norm_op=torch.nn.InstanceNorm2d,
        dropout_op=None,
        nonlin=torch.nn.LeakyReLU,
        deep_supervision=True,
    )
    architecture = {
        "network_class_name": "dynamic_network_architectures.architectures.unet.PlainConvUNet",
        "arch_kwargs": dict(
            kwargs,
            conv_op="torch.nn.modules.conv.Conv2d",
            norm_op="torch.nn.modules.instancenorm.InstanceNorm2d",
            nonlin="torch.nn.LeakyReLU",
            dropout_op=None,
        ),
    }
    plans = {
        "configurations": {
            "2d": {
                "normalization_schemes": ["ZScoreNormalization"],
                "use_mask_for_norm": [False],
                "architecture": architecture,
            }
        }
    }
    (tmp_path / "plans.json").write_text(json.dumps(plans), encoding="utf-8")
    (tmp_path / "weights.safetensors").write_bytes(save({k: v.clone() for k, v in net.state_dict().items()}))
    manifest = {
        "model_id": "nnunet",
        "model_version": "synthetic-test-v1",
        "checkpoint": "weights.safetensors",
        "plans": "plans.json",
        "checkpoint_sha256": hashlib.sha256((tmp_path / "weights.safetensors").read_bytes()).hexdigest(),
        "plans_sha256": hashlib.sha256((tmp_path / "plans.json").read_bytes()).hexdigest(),
        "input_profile": "letterbox_512_zscore_research_v1",
        "research_only": True,
    }
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(manifest), encoding="utf-8")
    return path, manifest, net


def test_native_load_is_strict_hash_verified_and_reload_clears_state(native_manifest):
    path, manifest, _ = native_manifest
    adapter = NNUNetAdapter(device="cpu", manifest_path=str(path))
    assert adapter.tai_trong_so(device="cpu")
    assert adapter.checksum == manifest["checkpoint_sha256"]
    assert adapter.get_info()["serving_eligible"] is False
    (path.parent / "weights.safetensors").write_bytes(b"changed after successful load")
    assert adapter.tai_trong_so(device="cpu") is False
    assert not adapter.is_loaded
    assert adapter.model is None and adapter.checksum is None and adapter.checkpoint is None
    assert "SHA-256" in adapter.last_load_error


@pytest.mark.parametrize("part", ["plans", "checkpoint"])
def test_bad_hash_is_rejected_before_model_construction(native_manifest, monkeypatch, part):
    from backend.services import nnunet_runtime

    path, manifest, _ = native_manifest
    manifest[f"{part}_sha256"] = "0" * 64
    path.write_text(json.dumps(manifest), encoding="utf-8")
    monkeypatch.setattr(nnunet_runtime, "_build_nnunet", lambda _: pytest.fail("must check hashes first"))
    adapter = NNUNetAdapter(device="cpu", manifest_path=str(path))
    assert not adapter.tai_trong_so()
    assert "SHA-256" in adapter.last_load_error


def test_hash_matched_incomplete_weights_are_rejected(native_manifest):
    path, manifest, net = native_manifest
    parameters = net.state_dict(keep_vars=True)
    missing_parameter = next(iter(parameters.values()))
    state = {k: v.clone() for k, v in parameters.items() if v is not missing_parameter}
    blob = save(state)
    (path.parent / "weights.safetensors").write_bytes(blob)
    manifest["checkpoint_sha256"] = hashlib.sha256(blob).hexdigest()
    path.write_text(json.dumps(manifest), encoding="utf-8")
    adapter = NNUNetAdapter(device="cpu", manifest_path=str(path))
    assert adapter.tai_trong_so() is False
    assert adapter.model is None
    assert "RuntimeError" in adapter.last_load_error


def test_native_safetensors_shared_alias_export_loads_strictly(native_manifest):
    path, manifest, net = native_manifest
    # nnU-Net exports only one tensor per shared parameter; reconstruct aliases,
    # never missing independent parameters or randomly initialized weights.
    state = {}
    seen = set()
    for key, value in net.state_dict(keep_vars=True).items():
        if id(value) not in seen:
            state[key] = value.detach().clone()
            seen.add(id(value))
    blob = save(state)
    (path.parent / "weights.safetensors").write_bytes(blob)
    manifest["checkpoint_sha256"] = hashlib.sha256(blob).hexdigest()
    path.write_text(json.dumps(manifest), encoding="utf-8")
    adapter = NNUNetAdapter(device="cpu", manifest_path=str(path))
    assert adapter.tai_trong_so()
    assert adapter.model is not None
    for key, value in net.state_dict().items():
        assert torch.equal(value, adapter.model.state_dict()[key])


def test_native_conflicting_aliases_fail_closed(native_manifest):
    path, manifest, net = native_manifest
    state = {key: value.clone() for key, value in net.state_dict().items()}
    state[next(iter(state))].add_(1)
    blob = save(state)
    (path.parent / "weights.safetensors").write_bytes(blob)
    manifest["checkpoint_sha256"] = hashlib.sha256(blob).hexdigest()
    path.write_text(json.dumps(manifest), encoding="utf-8")
    adapter = NNUNetAdapter(device="cpu", manifest_path=str(path))
    assert not adapter.tai_trong_so()
    assert "conflicting" in adapter.last_load_error


def test_native_input_uses_gray_zscore_not_primary_tensor(native_manifest):
    path, _, _ = native_manifest
    adapter = NNUNetAdapter(device="cpu", manifest_path=str(path))
    assert adapter.tai_trong_so()
    observed = []

    class Spy(torch.nn.Module):
        def forward(self, tensor):
            observed.append(tensor.detach().cpu())
            return torch.zeros((1, 2, 512, 512))

    adapter.model = Spy()
    gray = np.tile(np.arange(512, dtype=np.float32) % 256, (512, 1)).astype(np.uint8)
    result = adapter.predict(torch.full((1, 1, 512, 512), 999.0), gray)
    assert observed[0].mean().item() == pytest.approx(0, abs=1e-5)
    assert observed[0].std(correction=0).item() == pytest.approx(1, abs=1e-5)
    assert result["provenance"]["input_profile"] == "letterbox_512_zscore_research_v1"
    assert result["provenance"]["research_only"] is True
    assert result["provenance"]["checkpoint_sha256"] == adapter.checksum
    assert result["mask"].shape == (512, 512)
    adapter.unload()
    assert adapter.model is None and not adapter.is_loaded


@pytest.mark.parametrize("value", [float("nan"), float("inf")])
def test_native_nonfinite_prediction_is_rejected(native_manifest, value):
    path, _, _ = native_manifest
    adapter = NNUNetAdapter(device="cpu", manifest_path=str(path))
    assert adapter.tai_trong_so()

    class BadOutput(torch.nn.Module):
        def forward(self, tensor):
            return torch.full((1, 2, 512, 512), value)

    adapter.model = BadOutput()
    with pytest.raises(RuntimeError, match="finite"):
        adapter.predict(torch.zeros(1, 1, 512, 512), np.zeros((512, 512), np.uint8))


def test_nnunet_normalization_handles_constant_image_and_rejects_bad_geometry():
    from backend.services.nnunet_runtime import prepare_nnunet_input

    assert torch.count_nonzero(prepare_nnunet_input(np.full((512, 512), 128, np.uint8))) == 0
    with pytest.raises(ValueError, match="512"):
        prepare_nnunet_input(np.zeros((256, 512), np.uint8))


def test_smoke_report_is_technical_only(native_manifest):
    from scripts.verify_research_model import verify_nnunet

    path, manifest, _ = native_manifest
    result = verify_nnunet(path, device="cpu", iterations=1)
    assert result["status"] == "TECHNICAL_PASS"
    assert result["checkpoint_sha256"] == manifest["checkpoint_sha256"]
    assert result["accuracy_evaluated"] is False
    assert result["clinical_validation"] is False
    assert result["serving_eligible"] is False
    assert result["mask_shape"] == [512, 512]
    assert len(result["latency_ms"]["samples"]) == 1
    assert not ({"dice", "iou", "sensitivity"} & result.keys())


@pytest.mark.parametrize("iterations", [0, -1, 101, True])
def test_smoke_rejects_invalid_iterations_before_loading(iterations):
    from scripts.verify_research_model import verify_nnunet

    with pytest.raises(ValueError, match="iterations"):
        verify_nnunet(Path("not-accessed.json"), iterations=iterations)
