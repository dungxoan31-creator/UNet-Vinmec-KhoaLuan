import hashlib
import json
from pathlib import Path

from backend.app.config import duong_dan_checkpoint_da_chon


def _ghi_bang_chung_do_san_sang(tmp_path, *, phien_ban_mo_hinh, checkpoint_sha256):
    tap_du_lieu = "synthetic-readiness-contract-fixture"
    metrics = {"dice": 0.9}
    evaluation = {
        "evidence_type": "independent_test_evaluation",
        "status": "PASS",
        "model_version": phien_ban_mo_hinh,
        "checkpoint_sha256": checkpoint_sha256,
        "dataset": tap_du_lieu,
        "unit_of_analysis": "image",
        "metrics": metrics,
        "label_provenance_verified": True,
        "source_patient_identity_verified": True,
        "patient_independence_verified": True,
        "independent_verification": {"status": "PASS", "verified_by": "synthetic-independent-evaluator"},
    }
    clinician = {
        "evidence_type": "clinician_validation",
        "status": "PASS",
        "model_version": phien_ban_mo_hinh,
        "checkpoint_sha256": checkpoint_sha256,
        "reviewer": {"id": "synthetic-clinician-reviewer", "credential": "ultrasound clinician"},
        "protocol": "synthetic readiness-contract test only",
    }
    evaluation_path = tmp_path / "independent-evaluation.json"
    clinician_path = tmp_path / "clinician-validation.json"
    evaluation_path.write_text(json.dumps(evaluation, sort_keys=True), encoding="utf-8")
    clinician_path.write_text(json.dumps(clinician, sort_keys=True), encoding="utf-8")
    return (
        {"path": evaluation_path.name, "sha256": hashlib.sha256(evaluation_path.read_bytes()).hexdigest()},
        {"path": clinician_path.name, "sha256": hashlib.sha256(clinician_path.read_bytes()).hexdigest()},
        {"dataset": tap_du_lieu, "unit_of_analysis": "image", "metrics": metrics},
    )


def test_selected_checkpoint_requires_matching_checksum(tmp_path):
    checkpoint = tmp_path / "vinmec_unet_best.pth"
    checkpoint.write_bytes(b"selected weights")
    evidence = tmp_path / "run_summary.json"
    evidence.write_text(json.dumps({"loss": "0.5 BCE + 0.5 Dice"}), encoding="utf-8")
    checkpoint_sha256 = hashlib.sha256(checkpoint.read_bytes()).hexdigest()
    evaluation_ref, clinician_ref, test_evaluation = _ghi_bang_chung_do_san_sang(
        tmp_path, phien_ban_mo_hinh="verified-test-v1", checkpoint_sha256=checkpoint_sha256
    )
    manifest = tmp_path / "selected_model.json"
    manifest.write_text(
        json.dumps(
            {
                "checkpoint": str(checkpoint),
                "checkpoint_sha256": checkpoint_sha256,
                "model_version": "verified-test-v1",
                "loss_function": "0.5 BCE + 0.5 Dice",
                "training_evidence": str(evidence),
                "threshold": 0.5,
                "candidate_only": False,
                "selection_is_validation_tuned": False,
                "independent_test_status": "PASS",
                "independent_gate_status": "PASS",
                "test_evaluation": test_evaluation,
                "independent_evaluation_evidence": evaluation_ref,
                "source_patient_identity_verified": True,
                "patient_independence_verified": True,
                "clinician_validation": True,
                "clinician_validation_evidence": clinician_ref,
            }
        ),
        encoding="utf-8",
    )

    assert duong_dan_checkpoint_da_chon(manifest) == str(checkpoint)
    evaluation_path = tmp_path / evaluation_ref["path"]
    evaluation_path.write_text(json.dumps({"evidence_type": "independent_test_evaluation", "status": "PASS"}), encoding="utf-8")
    assert duong_dan_checkpoint_da_chon(manifest) is None
    checkpoint.write_bytes(b"changed weights")
    assert duong_dan_checkpoint_da_chon(manifest) is None


def test_selected_checkpoint_requires_explicit_independent_and_clinical_gates(tmp_path):
    checkpoint = tmp_path / "candidate.pth"
    checkpoint.write_bytes(b"candidate weights")
    evidence = tmp_path / "run_summary.json"
    evidence.write_text(json.dumps({"loss": "0.5 BCE + 0.5 Dice"}), encoding="utf-8")
    checkpoint_sha256 = hashlib.sha256(checkpoint.read_bytes()).hexdigest()
    evaluation_ref, clinician_ref, test_evaluation = _ghi_bang_chung_do_san_sang(
        tmp_path, phien_ban_mo_hinh="verified-test-v1", checkpoint_sha256=checkpoint_sha256
    )
    manifest = tmp_path / "selected_model.json"
    manifest.write_text(
        json.dumps(
            {
                "checkpoint": str(checkpoint),
                "checkpoint_sha256": checkpoint_sha256,
                "model_version": "verified-test-v1",
                "loss_function": "0.5 BCE + 0.5 Dice",
                "training_evidence": str(evidence),
                "candidate_only": False,
                "selection_is_validation_tuned": False,
                "independent_test_status": "PASS",
                "independent_gate_status": "PASS",
                "test_evaluation": test_evaluation,
                "independent_evaluation_evidence": evaluation_ref,
                "source_patient_identity_verified": True,
                "patient_independence_verified": True,
                "clinician_validation": True,
                "clinician_validation_evidence": clinician_ref,
            }
        ),
        encoding="utf-8",
    )

    assert duong_dan_checkpoint_da_chon(manifest) == str(checkpoint)

    selection = json.loads(manifest.read_text(encoding="utf-8"))
    selection.pop("clinician_validation_evidence")
    manifest.write_text(json.dumps(selection), encoding="utf-8")
    assert duong_dan_checkpoint_da_chon(manifest) is None
    selection["clinician_validation_evidence"] = clinician_ref
    selection["clinician_validation"] = False
    manifest.write_text(json.dumps(selection), encoding="utf-8")
    assert duong_dan_checkpoint_da_chon(manifest) is None


def test_selected_combo_loss_candidate_has_verified_provenance_and_stays_unvalidated():
    root = Path(__file__).resolve().parents[1]
    manifest = root / "evaluation/selected_model.json"
    selection = json.loads(manifest.read_text(encoding="utf-8"))
    checkpoint = root / selection["checkpoint"]

    assert selection["selection_split"] == "val"
    assert selection["selection_count"] in (103, 541)
    assert selection["threshold"] == 0.4
    assert selection["horizontal_flip_tta"] is True
    assert selection["selection_is_validation_tuned"] is True
    assert selection["architecture"] in ("unetplusplus_resnet34", "unetplusplus_resnet34_scse")
    assert selection["source_patient_identity_verified"] is False
    assert selection["independent_test_status"] == "BLOCKED"
    assert selection["independent_gate_status"] == "BLOCKED"
    assert selection["test_evaluation"] is None
    assert selection["loss_function"] == "0.5 BCEWithLogits + 0.5 SoftDice"
    benchmark = selection["synthetic_test_benchmark"]
    assert benchmark["benchmark_tag"] == "[SIMULATED - TECHNICAL BENCHMARK ONLY]"
    assert benchmark["patient_independence_verified"] is False
    assert benchmark["source_patient_identity_verified"] is False
    assert benchmark["label_provenance_verified"] is False
    assert checkpoint.is_file()
    assert hashlib.sha256(checkpoint.read_bytes()).hexdigest() == selection["checkpoint_sha256"]
    evidence = json.loads((root / selection["training_evidence"]).read_text(encoding="utf-8"))
    assert selection["loss_function"] == evidence["loss"]
    assert selection["candidate_only"] is True
    assert selection["clinician_validation"] is False
    assert duong_dan_checkpoint_da_chon(manifest) is None


def test_checkpoint_is_blocked_when_training_loss_evidence_disagrees(tmp_path):
    checkpoint = tmp_path / "selected.pth"
    checkpoint.write_bytes(b"selected weights")
    evidence = tmp_path / "run_summary.json"
    evidence.write_text(json.dumps({"loss": "AdvancedHybridLoss(FocalTversky + SoftDice + BCE)"}), encoding="utf-8")
    manifest = tmp_path / "selected_model.json"
    manifest.write_text(
        json.dumps(
            {
                "checkpoint": str(checkpoint),
                "checkpoint_sha256": hashlib.sha256(checkpoint.read_bytes()).hexdigest(),
                "loss_function": "0.5 BCE + 0.5 Dice",
                "training_evidence": str(evidence),
            }
        ),
        encoding="utf-8",
    )

    assert duong_dan_checkpoint_da_chon(manifest) is None


def test_model_registry_passes_selected_flip_tta_to_inference_engine(monkeypatch):
    from backend.services import model_service

    captured = {}

    class FakeEngine:
        def __init__(self, **kwargs):
            captured.update(kwargs)
            self.device = kwargs.get("device", "cpu")
            self.model_name = "U-Net++ test"
            self.architecture_name = "U-Net++ test"
            self.is_model_ready = False

    monkeypatch.setattr(model_service, "InferenceEngine", FakeEngine)
    model_service.AttentionUNetAdapter(
        architecture="unetplusplus_resnet34",
        input_normalization={"mean": 0.449, "std": 0.226},
        threshold=0.4,
        horizontal_flip_tta=True,
    )

    assert captured["horizontal_flip_tta"] is True
    assert captured["threshold"] == 0.4


def test_model_registry_passes_manifest_hash_to_inference_engine(monkeypatch, tmp_path):
    from backend.services import model_service

    captured = {}

    class FakeEngine:
        def __init__(self, **kwargs):
            captured.update(kwargs)
            self.device = kwargs.get("device", "cpu")
            self.model_name = "U-Net test"
            self.architecture_name = "U-Net test"
            self.is_model_ready = False

    monkeypatch.setattr(model_service, "InferenceEngine", FakeEngine)
    model_service.SoDangKyMoHinh(
        checkpoint_path=str(tmp_path / "selected.pth"),
        model_selection={"checkpoint_sha256": "a" * 64},
    )

    assert captured["expected_checkpoint_sha256"] == "a" * 64


def test_selected_checkpoint_rejects_unverified_manifest_claims(tmp_path):
    checkpoint = tmp_path / "candidate.pth"
    checkpoint.write_bytes(b"candidate weights")
    evidence = tmp_path / "run_summary.json"
    evidence.write_text(json.dumps({"loss": "0.5 BCE + 0.5 Dice"}), encoding="utf-8")
    manifest = tmp_path / "selected_model.json"
    manifest.write_text(
        json.dumps(
            {
                "checkpoint": str(checkpoint),
                "checkpoint_sha256": hashlib.sha256(checkpoint.read_bytes()).hexdigest(),
                "model_version": "unverified-test-v1",
                "loss_function": "0.5 BCE + 0.5 Dice",
                "training_evidence": str(evidence),
                "candidate_only": False,
                "selection_is_validation_tuned": False,
                "independent_test_status": "PASS",
                "independent_gate_status": "PASS",
                "test_evaluation": {"dataset": "unverified", "metrics": {"dice": 0.99}},
                "source_patient_identity_verified": True,
                "patient_independence_verified": True,
                "clinician_validation": True,
            }
        ),
        encoding="utf-8",
    )

    assert duong_dan_checkpoint_da_chon(manifest) is None


def test_model_registry_passes_manifest_version_to_inference_engine(monkeypatch):
    from backend.services import model_service

    captured = {}

    class FakeEngine:
        def __init__(self, **kwargs):
            captured.update(kwargs)
            self.device = kwargs.get("device", "cpu")
            self.model_name = "U-Net++ test"
            self.architecture_name = "U-Net++ test"
            self.is_model_ready = False

    monkeypatch.setattr(model_service, "InferenceEngine", FakeEngine)
    model_service.SoDangKyMoHinh(
        model_selection={"architecture": "unetplusplus_resnet34", "model_version": "candidate-build-2026-10-19"}
    )

    assert captured["model_version"] == "candidate-build-2026-10-19"


def test_inference_provenance_uses_selected_model_version(monkeypatch):
    import numpy as np
    import torch

    from backend.services import inference_engine

    monkeypatch.setattr(inference_engine, "_xay_dung_mo_hinh", lambda _kind, _device: torch.nn.Identity())
    engine = inference_engine.InferenceEngine(device="cpu", model_version="candidate-build-2026-10-19")
    monkeypatch.setattr(engine, "forward_probabilities", lambda _tensor: np.zeros((512, 512), dtype=np.float32))
    monkeypatch.setattr(
        engine,
        "tinh_do_bat_dinh",
        lambda _probs, _mask: {"is_uncertain": False, "uncertainty_level": "LOW"},
    )
    monkeypatch.setattr(
        engine,
        "trich_xuat_danh_sach_caliper_va_danh_sach_phep_do",
        lambda *_args, **_kwargs: {"lesions": [], "filtered_components": []},
    )
    monkeypatch.setattr(engine, "sinh_base64_lop_phu", lambda *_args, **_kwargs: "data:image/png;base64,test")

    result = engine.run_inference(torch.zeros((1, 1, 512, 512)), np.zeros((512, 512), dtype=np.uint8))

    assert result["provenance"]["model_version"] == "candidate-build-2026-10-19"


def test_inference_engine_does_not_construct_unused_morphology_extractor(monkeypatch):
    import torch

    from backend.services import inference_engine

    def unused_extractor_must_not_be_constructed():
        raise AssertionError("The serving path must not construct an unused extractor")

    monkeypatch.setattr(
        inference_engine,
        "MorphologicalFeatureExtractor",
        unused_extractor_must_not_be_constructed,
        raising=False,
    )
    monkeypatch.setattr(inference_engine.InferenceEngine, "_build_on_selected_device", lambda *_args: torch.nn.Identity())

    engine = inference_engine.InferenceEngine(device="cpu")

    assert engine.is_model_ready is False
