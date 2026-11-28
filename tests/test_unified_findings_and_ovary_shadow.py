"""Tests for the 7-tier label taxonomy, unified_findings, and ovary anatomy shadow."""

from __future__ import annotations

import numpy as np

from backend.core.label_taxonomy import LABEL_BY_CODE, LABEL_TAXONOMY, taxonomy_summary
from backend.services.ovary_anatomy_service import OvaryAnatomyShadow, compare_ovary_anatomy
from backend.services.unified_findings_service import build_unified_findings


def test_label_taxonomy_has_unique_codes_and_seven_tiers():
    summary = taxonomy_summary()
    codes = [item.code for item in LABEL_TAXONOMY]
    assert len(codes) == len(set(codes))
    assert len(summary["tiers"]) == 7
    assert "chocolate_cyst" in LABEL_BY_CODE
    assert "teratoma" in LABEL_BY_CODE
    assert LABEL_BY_CODE["doppler_not_assessed"].availability_status == "NOT_ASSESSED"
    assert LABEL_BY_CODE["ovary"].availability_status == "RESEARCH_ONLY"


def test_compare_ovary_anatomy_computes_containment_without_cropping():
    ovary_mask = np.zeros((512, 512), dtype=np.uint8)
    ovary_mask[100:300, 100:300] = 1

    inside_lesion = np.zeros((512, 512), dtype=np.uint8)
    inside_lesion[150:250, 150:250] = 1
    follicles = [{"center": [120, 120]}, {"center": [450, 450]}]

    res_in = compare_ovary_anatomy(ovary_mask, inside_lesion, follicles, pixel_spacing_mm=0.2)
    assert res_in["ovary_detected"] is True
    assert res_in["lesion_inside_ovary_ratio"] == 1.0
    assert res_in["outlier_lesion_warning"] is False
    assert res_in["follicles_total"] == 2
    assert res_in["follicles_inside_ovary"] == 1
    assert res_in["follicles_inside_ovary_ratio"] == 0.5
    assert res_in["ovary_d1_mm"] is not None

    outside_lesion = np.zeros((512, 512), dtype=np.uint8)
    outside_lesion[400:460, 400:460] = 1
    res_out = compare_ovary_anatomy(ovary_mask, outside_lesion, [])
    assert res_out["lesion_inside_ovary_ratio"] == 0.0
    assert res_out["outlier_lesion_warning"] is True


def test_ovary_shadow_with_engine_and_missing_checkpoint(tmp_path):
    import torch

    shadow = OvaryAnatomyShadow(checkpoint_path=tmp_path / "missing.pth")
    tensor = torch.zeros((1, 1, 512, 512), dtype=torch.float32)
    res_missing = shadow.analyze(tensor, np.zeros((512, 512), dtype=np.uint8))
    assert res_missing["status"] == "UNAVAILABLE"
    assert res_missing["shadow_only"] is True

    class _DummyEngine:
        def run_inference(self, *_args, **_kwargs):
            mask = np.zeros((512, 512), dtype=np.uint8)
            mask[120:320, 120:320] = 1
            return {"binary_mask_np": mask}

    shadow.engine = _DummyEngine()
    lesion_mask = np.zeros((512, 512), dtype=np.uint8)
    lesion_mask[160:240, 160:240] = 1
    res_ok = shadow.analyze(
        tensor,
        np.full((512, 512), 80, dtype=np.uint8),
        primary_mask=lesion_mask,
        follicle_items=[{"center": [200, 200]}, {"center": [480, 480]}],
        pixel_spacing_mm=0.1,
    )
    assert res_ok["status"] == "AVAILABLE"
    assert res_ok["ovary_detected"] is True
    assert res_ok["lesion_inside_ovary_ratio"] == 1.0
    assert res_ok["follicles_inside_ovary"] == 1
    assert res_ok["follicles_total"] == 2


def test_unified_findings_preserves_scope_withholding_and_unassessed_state():
    uf = build_unified_findings(
        iqa_report={"is_acceptable": True, "iqa_score": 0.9, "flags": []},
        measurements={"has_lesion": False, "total_lesions": 0, "follicles": {"count": 4, "count_in_range": None}},
        ai_diagnosis={"status": "ABSTAIN", "suggested_label": None, "reason": "LOW_CONFIDENCE_OR_MARGIN"},
        pcos_raw={"status": "PREDICTED", "suggested_label": "PCOS", "pcos_probability": 0.95},
        ovary_anatomy={"status": "AVAILABLE", "ovary_detected": True, "ovary_area_px": 12000},
        routed_model_key="follicle_unet",
    )
    assert uf["physician_confirmed"] is False
    assert uf["tier_1_image_quality"]["code"] == "diagnostic_quality"
    assert [s["code"] for s in uf["tier_2_anatomy_physiology"]["structures"]] == ["ovary", "follicle"]
    assert uf["tier_3_ovarian_morphology"]["code"] == "polycystic_ovarian_morphology"
    assert uf["tier_3_ovarian_morphology"]["details"]["withheld_reason"] == "PCOM_OUTSIDE_CLINICAL_SCOPE"
    assert uf["tier_6_typical_lesions"]["code"] == "indeterminate_pathology"
    assert uf["tier_7_doppler"]["code"] == "doppler_not_assessed"


def test_unified_findings_coexisting_lesion_and_follicles():
    uf = build_unified_findings(
        iqa_report={"is_acceptable": True, "iqa_score": 1.0, "flags": []},
        measurements={"has_lesion": True, "total_lesions": 1, "follicles": {"count": 0}},
        ai_diagnosis={"status": "PREDICTED", "suggested_label": "simple_cyst", "probabilities": {"simple_cyst": 0.9}},
        pcos_raw={"pcos_probability": 0.65},
        coexisting_follicles={"count": 5, "count_in_range": 4},
    )
    structures = {s["code"]: s for s in uf["tier_2_anatomy_physiology"]["structures"]}
    assert "follicle" in structures
    assert structures["follicle"]["details"]["count"] == 5
    assert structures["follicle"]["details"]["source"] == "coexisting_follicle_unet"
    assert uf["tier_3_ovarian_morphology"]["code"] == "ovarian_lesion"
    assert uf["tier_4_lesion_morphology"]["code"] == "unilocular"
    assert uf["tier_6_typical_lesions"]["code"] == "simple_cyst"


def test_dataset_audit_coco_and_workbook_quarantine():
    from ai_training.audit_and_normalize_datasets import run_audit

    report = run_audit(output_path=None)
    coco = report["coco_ovary_audit"]["splits"]
    assert coco["train"]["unused_placeholder_ids"] == [0]
    assert coco["train"]["canonical_mapping"] == {"follicle": 1, "ovary": 2}
    wb = report["workbook_quarantine"]
    assert wb["appears_abnormal_conflict_count"] == 32
    assert wb["morphology_visible_conflict_count"] == 4
    assert wb["all_conflicts_masked_as_unknown_in_manifest"] is True


def test_suppress_follicle_explained_regions_and_low_pcos_co_check():
    from backend.services.inference_engine import suppress_follicle_explained_regions

    # Simulate an ovary full of 5 follicles outlined as 1 large lesion by primary lesion model
    lesion_mask = np.zeros((512, 512), dtype=np.uint8)
    lesion_mask[100:260, 100:260] = 1
    # Plus a separate true lesion outside that follicle cluster
    lesion_mask[350:420, 350:420] = 1

    follicle_mask = np.zeros((512, 512), dtype=np.uint8)
    for x0, y0 in ((110, 110), (170, 110), (110, 170), (170, 170), (140, 210)):
        follicle_mask[y0 : y0 + 35, x0 : x0 + 35] = 1

    kept, removed = suppress_follicle_explained_regions(lesion_mask, follicle_mask)
    assert removed == 1
    assert np.count_nonzero(kept[100:260, 100:260]) == 0
    assert np.count_nonzero(kept[350:420, 350:420]) > 0


def test_real_restored_ovary_shadow_checkpoint_and_non_ovarian_gate(tmp_path):
    from pathlib import Path
    import cv2
    import torch
    from backend.services.non_ovarian_classifier import NonOvarianClassifierService, NON_OVARIAN_CHECKPOINT
    from backend.services.ovary_anatomy_service import OvaryAnatomyShadow, OVARY_CHECKPOINT

    if OVARY_CHECKPOINT.is_file():
        shadow = OvaryAnatomyShadow()
        gray = np.full((512, 512), 95, dtype=np.uint8)
        cv2.ellipse(gray, (256, 256), (95, 70), 0, 0, 360, 35, -1)
        tensor = torch.from_numpy(((gray.astype(np.float32) / 255.0 - 0.449) / 0.226)).unsqueeze(0).unsqueeze(0)
        res = shadow.analyze(tensor, gray, primary_mask=np.zeros((512, 512), dtype=np.uint8))
        assert res["status"] == "AVAILABLE"
        assert res["shadow_only"] is True
        assert res["model"] == "ovary_unetplusplus_resnet34_20261127"

    if NON_OVARIAN_CHECKPOINT.is_file():
        svc = NonOvarianClassifierService()
        ov_dir = Path("dataset/2d/images")
        lv_dir = Path("dataset/external_non_ovarian_liver_ccby4/Normal/Normal/image")
        if ov_dir.is_dir() and lv_dir.is_dir():
            ov_img = cv2.imread(str(sorted(ov_dir.iterdir())[0]), cv2.IMREAD_COLOR)
            lv_img = cv2.imread(str(sorted(lv_dir.iterdir())[0]), cv2.IMREAD_COLOR)
            ov_res = svc.predict(ov_img)
            lv_res = svc.predict(lv_img)
            assert ov_res["status"] == "AVAILABLE"
            assert ov_res["non_ovarian_detected"] is False
            assert lv_res["status"] == "AVAILABLE"
            assert lv_res["non_ovarian_detected"] is True
            uf = build_unified_findings(
                iqa_report={"is_acceptable": True, "iqa_score": 1.0, "flags": []},
                non_ovarian_check=lv_res,
            )
            assert uf["tier_1_image_quality"]["code"] == "non_ovarian_image"
            assert uf["tier_1_image_quality"]["non_ovarian_ultrasound_check"]["non_ovarian_detected"] is True

        # Checksum mismatch must fail closed without crashing
        bad = NonOvarianClassifierService(checkpoint_path=NON_OVARIAN_CHECKPOINT, expected_sha256="0" * 64)
        bad_res = bad.predict(np.zeros((64, 64, 3), dtype=np.uint8))
        assert bad_res["status"] == "UNAVAILABLE"
        assert bad_res["non_ovarian_detected"] is None


def test_workbook_multitask_service_and_zero_follicle_routing_fallback(
    doctor_access,
    active_case_lease,
    monkeypatch,
    tmp_path,
):
    from uuid import uuid4
    import cv2
    from fastapi.testclient import TestClient

    from backend.app.config import model_registry
    from backend.app.main import app
    from backend.db.database import SessionLocal
    from backend.services.pcos_classifier import pcos_classifier
    from backend.services.workbook_multitask_classifier import (
        WORKBOOK_MULTITASK_CHECKPOINT,
        WorkbookMultitaskClassifierService,
    )
    from tests.helpers.fixture_factory import create_test_image, create_test_study
    from tests.helpers.synthetic_inference import bat_suy_luan_tong_hop

    if WORKBOOK_MULTITASK_CHECKPOINT.is_file():
        wb_svc = WorkbookMultitaskClassifierService()
        wb_res = wb_svc.predict(np.full((128, 128, 3), 90, dtype=np.uint8))
        assert wb_res["status"] == "AVAILABLE"
        assert wb_res["research_use_only"] is True
        assert 0.0 <= wb_res["appears_abnormal_probability"] <= 1.0
        assert 0.0 <= wb_res["morphology_visible_probability"] <= 1.0
        uf = build_unified_findings(
            iqa_report={"is_acceptable": True, "iqa_score": 1.0, "flags": []},
            pcos_raw={"pcos_probability": 0.95},
            routed_model_key="follicle_unet",
            workbook_check=wb_res,
        )
        assert uf["tier_3_ovarian_morphology"]["details"]["workbook_screening"]["research_use_only"] is True
        assert uf["tier_3_ovarian_morphology"]["details"]["withheld_reason"] == "PCOM_OUTSIDE_CLINICAL_SCOPE"

        bad_wb = WorkbookMultitaskClassifierService(
            checkpoint_path=WORKBOOK_MULTITASK_CHECKPOINT,
            expected_sha256="0" * 64,
        )
        assert bad_wb.predict(np.zeros((64, 64, 3), dtype=np.uint8))["status"] == "UNAVAILABLE"

    # End-to-end API test: when p_pcos >= 0.90 routes to follicle_unet and it finds 0 follicles,
    # router falls back cleanly to primary lesion segmentation.
    bat_suy_luan_tong_hop(monkeypatch, model_registry)
    follicle_ad = model_registry.get_adapter("follicle_unet")
    lesion_ad = model_registry.lay_bo_chuyen_doi_chinh()
    monkeypatch.setattr(follicle_ad, "is_loaded", True)
    monkeypatch.setattr(follicle_ad, "engine", object())
    monkeypatch.setattr(lesion_ad, "is_loaded", True)

    monkeypatch.setattr(pcos_classifier, "predict", lambda _img: {"suggested_label": "PCOS", "pcos_probability": 0.99})

    routed_calls = []
    orig_predict = model_registry.predict

    def fake_predict(tensor, padded_gray, *, model_key=None, **kwargs):
        routed_calls.append(model_key)
        res = orig_predict(tensor, padded_gray, model_key=None, **kwargs)
        if model_key == "follicle_unet":
            res = dict(res)
            res["binary_mask_np"] = np.zeros((512, 512), dtype=np.uint8)
            res["rle_mask"] = None
            res["measurements"] = {"has_lesion": False, "total_lesions": 0, "follicles": {"count": 0, "items": []}}
            return res
        res = dict(res)
        meas = dict(res.get("measurements") or {})
        meas["has_lesion"] = True
        meas["total_lesions"] = 1
        meas["follicles"] = {"count": 0, "items": []}
        res["measurements"] = meas
        return res

    monkeypatch.setattr(model_registry, "predict", fake_predict)

    pixels = np.random.default_rng(314).integers(30, 190, (256, 256, 3), dtype=np.uint8)
    cv2.circle(pixels, (128, 128), 35, (25, 25, 25), -1)
    img_path = tmp_path / "lesion_fallback.png"
    assert cv2.imwrite(str(img_path), pixels)

    with SessionLocal() as db:
        study = create_test_study(db, ma_co_so="FAC-DEFAULT-TEST")
        image = create_test_image(db, study.id, duong_dan_tho=str(img_path))
        study_id, image_id = study.id, image.id

    with TestClient(app) as client:
        lease = active_case_lease(client, study_id)
        resp = client.post(
            f"/api/predict/{image_id}",
            headers={
                "X-Case-Lease-Token": lease["lease_token"],
                "X-Case-Page-Instance-Id": lease["page_instance_id"],
                "X-Case-Expected-Revision": "0",
                "Idempotency-Key": str(uuid4()),
            },
        )
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert "follicle_unet" in routed_calls and None in routed_calls
        assert body["measurements"]["has_lesion"] is True
        assert body["unified_findings"]["tier_3_ovarian_morphology"]["code"] == "ovarian_lesion"


def test_shadow_services_fail_closed_on_programming_errors(monkeypatch):
    """A broken shadow model must report UNAVAILABLE, never fail the primary prediction."""
    import pytest

    from backend.services.non_ovarian_classifier import NonOvarianClassifierService
    from backend.services.workbook_multitask_classifier import WorkbookMultitaskClassifierService

    for env in ("APP_OVARY_SHADOW_ENABLED", "APP_NON_OVARIAN_GATE_ENABLED"):
        monkeypatch.delenv(env, raising=False)

    for error in (AttributeError("'NoneType' object has no attribute 'to'"), TypeError("bad tensor")):
        def broken(*_args, _error=error, **_kwargs):
            raise _error

        shadow = OvaryAnatomyShadow()
        monkeypatch.setattr(shadow, "_ensure_engine", broken)
        result = shadow.analyze(None, np.zeros((512, 512), dtype=np.uint8))
        assert result["status"] == "UNAVAILABLE" and result["shadow_only"] is True
        assert shadow.lock.acquire(blocking=False)
        shadow.lock.release()

        for service in (NonOvarianClassifierService(), WorkbookMultitaskClassifierService()):
            monkeypatch.setattr(service, "_ensure_loaded", broken)
            outcome = service.predict(np.zeros((64, 64, 3), dtype=np.uint8))
            if outcome["status"] == "DISABLED":
                pytest.skip("shadow service disabled by environment")
            assert outcome["status"] == "UNAVAILABLE", outcome
            assert service.lock.acquire(blocking=False)
            service.lock.release()


def test_expanded_medical_taxonomy_distinctions_and_safety():
    from backend.core.label_taxonomy import resolve_taxonomy_code

    summary = taxonomy_summary()
    assert summary["total_labels"] >= 100
    assert summary["status_counts"]["AVAILABLE"] == 14

    # Medical non-conflation rules
    assert resolve_taxonomy_code("PCOS") is None
    assert resolve_taxonomy_code("endometrioma") == "chocolate_cyst"
    assert resolve_taxonomy_code("dermoid_cyst") == "mature_cystic_teratoma"
    assert LABEL_BY_CODE["mature_cystic_teratoma"].parent_code == "teratoma"
    assert LABEL_BY_CODE["immature_teratoma"].parent_code == "teratoma"
    assert LABEL_BY_CODE["physiological_follicle"].parent_code == "follicle"
    assert LABEL_BY_CODE["high_grade_serous_cystadenocarcinoma"].parent_code == "serous_carcinoma"
    assert LABEL_BY_CODE["thin_smooth_wall"].parent_code == "smooth_wall"
    assert LABEL_BY_CODE["serous_carcinoma"].availability_status == "MISSING_DATA"
    assert LABEL_BY_CODE["suspected_ovarian_torsion"].availability_status == "MISSING_DATA"
    assert LABEL_BY_CODE["whirlpool_sign"].availability_status == "MISSING_DATA"


def test_multi_follicle_ca000003_pattern_without_hardcoding():
    # When routed to follicle_unet, InferenceEngine populates has_lesion=True from the 13 segmented
    # follicle contours; tier_3 must report polycystic_ovarian_morphology (withheld), NOT ovarian_lesion,
    # and never equate detected_region_count (13) with confirmed_follicle_count.
    uf_routed_follicles = build_unified_findings(
        iqa_report={"is_acceptable": True, "iqa_score": 1.0, "flags": []},
        measurements={
            "has_lesion": True,
            "total_lesions": 13,
            "follicles": {"count": 13, "count_in_range": None, "region_semantics": "UNCONFIRMED"},
        },
        ai_diagnosis={"status": "ABSTAIN", "suggested_label": None},
        pcos_raw={"status": "PREDICTED", "suggested_label": "PCOS", "pcos_probability": 1.0},
        ovary_anatomy={"status": "AVAILABLE", "ovary_detected": True, "follicles_inside_ovary": 13},
        routed_model_key="follicle_unet",
    )
    fol_entry = next(s for s in uf_routed_follicles["tier_2_anatomy_physiology"]["structures"] if s["code"] == "follicle")
    assert fol_entry["details"]["detected_region_count"] == 13
    assert fol_entry["details"]["confirmed_follicle_count"] is None
    assert uf_routed_follicles["tier_3_ovarian_morphology"]["code"] == "polycystic_ovarian_morphology"
    assert uf_routed_follicles["tier_3_ovarian_morphology"]["details"]["detected_region_count"] == 13
    assert uf_routed_follicles["tier_3_ovarian_morphology"]["details"]["confirmed_follicle_count"] is None
    assert uf_routed_follicles["tier_3_ovarian_morphology"]["details"]["follicles_inside_ovary"] == 13
    assert uf_routed_follicles["tier_3_ovarian_morphology"]["details"]["withheld_reason"] == "PCOM_OUTSIDE_CLINICAL_SCOPE"
    assert uf_routed_follicles["tier_7_doppler"]["code"] == "doppler_not_assessed"

    # Without follicle_unet routing or high PCOS score, unconfirmed regions must not auto-label multiple_follicles
    uf_unrouted = build_unified_findings(
        iqa_report={"is_acceptable": True, "iqa_score": 0.9, "flags": []},
        measurements={"has_lesion": False, "total_lesions": 0, "follicles": {"count": 7, "count_in_range": None}},
        ai_diagnosis={"status": "ABSTAIN", "suggested_label": None},
        pcos_raw={"status": "PREDICTED", "suggested_label": "Normal", "pcos_probability": 0.42},
        routed_model_key=None,
    )
    assert uf_unrouted["tier_3_ovarian_morphology"]["code"] == "indeterminate_morphology"

    # Safety priority: malignant/suspicious diagnosis is NEVER overridden by PCOM or follicle routing
    uf_malignant = build_unified_findings(
        iqa_report={"is_acceptable": True, "iqa_score": 1.0, "flags": []},
        measurements={"has_lesion": True, "total_lesions": 1, "follicles": {"count": 8, "count_in_range": None}},
        ai_diagnosis={
            "status": "PREDICTED",
            "suggested_label": "high_grade_serous_cystadenocarcinoma",
            "probabilities": {"high_grade_serous_cystadenocarcinoma": 0.85},
        },
        pcos_raw={"status": "PREDICTED", "suggested_label": "PCOS", "pcos_probability": 0.95},
        routed_model_key="follicle_unet",
    )
    assert uf_malignant["tier_3_ovarian_morphology"]["code"] == "ovarian_lesion"
    assert uf_malignant["tier_3_ovarian_morphology"]["details"]["malignant_priority_guard"] is True
    assert uf_malignant["tier_6_typical_lesions"]["code"] == "high_grade_serous_cystadenocarcinoma"


def test_vision_ai_preannotation_pipeline_dedup_resume_and_eval(tmp_path):
    import json
    import httpx
    from ai_training.generate_preannotations_and_queue import (
        evaluate_vision_ai_records,
        normalize_vision_ai_output,
        run_vision_preannotation_batch,
    )

    img1 = tmp_path / "a.png"
    img2 = tmp_path / "b.png"
    img3_test = tmp_path / "c_test.png"
    img1.write_bytes(b"fake-img-1")
    img2.write_bytes(b"fake-img-2")
    img3_test.write_bytes(b"fake-img-3")
    img1_dup = tmp_path / "a_dup.png"
    img1_dup.write_bytes(b"fake-img-1")

    def mock_ollama(request):
        return httpx.Response(
            200,
            json={
                "message": {
                    "content": json.dumps(
                        {
                            "is_ovarian_ultrasound": True,
                            "image_quality": "diagnostic_quality",
                            "ovarian_morphology": "ovarian_lesion",
                            "lesion_morphology": "unilocular_cyst",
                            "observed_features": ["anechoic", "thin_smooth_wall", "color_score_2"],
                            "primary_label_candidate": "simple_cyst",
                            "secondary_labels": [],
                            "differential_labels": ["functional_cyst"],
                            "evidence": "Anechoic unilocular cyst",
                            "uncertainty": "low",
                        }
                    )
                }
            },
        )

    out_jsonl = tmp_path / "vision.jsonl"
    samples = [
        {"image_id": "a", "image_path": str(img1), "split": "val", "existing_labels": {"vinmec_label": "simple_cyst", "non_ovarian": False}},
        {"image_id": "a_dup", "image_path": str(img1_dup), "split": "val", "existing_labels": {"vinmec_label": "simple_cyst"}},
        {"image_id": "b", "image_path": str(img2), "split": "val", "existing_labels": {"vinmec_label": "teratoma", "non_ovarian": False}},
        {"image_id": "c_test", "image_path": str(img3_test), "split": "test", "existing_labels": {"vinmec_label": "simple_cyst"}},
    ]
    with httpx.Client(transport=httpx.MockTransport(mock_ollama)) as client:
        res1 = run_vision_preannotation_batch(samples, out_jsonl, batch_size=1, client=client)
        assert res1["processed_now"] == 2
        assert res1["skipped_locked_test"] == 1
        # Resume skips already processed SHA-256 + model
        res2 = run_vision_preannotation_batch(samples, out_jsonl, batch_size=1, client=client)
        assert res2["processed_now"] == 0
        assert res2["skipped_resume"] == 2

    rec = res1["records"][0]
    assert rec["label_type"] == "pseudo_label"
    assert "color_score_2" not in rec["observed_features"]
    assert "forbidden_static_claim:color_score_2" in rec["hallucination_flags"]
    assert "unilocular" in rec["secondary_labels"]

    metrics = evaluate_vision_ai_records(res1["records"])
    assert metrics["vinmec_evaluated"] == 2
    assert metrics["accuracy"] == 0.5
    assert metrics["eligible_for_auto_training"] is False

    # Normal ovary maps cleanly without hallucinating non-ovarian
    norm_rec = normalize_vision_ai_output(
        {"is_ovarian_ultrasound": True, "primary_label_candidate": "normal_ovary", "uncertainty": "low"},
        image_id="n",
        image_sha256="0" * 64,
        model_name="qwen3-vl:2b",
        model_version="v1",
        existing_labels={"vinmec_label": "normal_ovary"},
    )
    assert norm_rec["primary_label_candidate"] == "normal_ovarian_morphology"
    assert norm_rec["label_conflicts"] == []
