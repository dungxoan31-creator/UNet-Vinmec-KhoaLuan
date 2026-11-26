import json

import pytest
from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.routers import evaluation


def _write_metrics_fixture(tmp_path, monkeypatch):
    project = tmp_path / "project"
    evaluation_root = project / "evaluation"
    evaluation_root.mkdir(parents=True)
    monkeypatch.setattr(evaluation, "BASE_DIR", str(project))
    monkeypatch.setattr(evaluation, "DUONG_DAN_CHAY_HIEN_TAI", str(evaluation_root / "missing-current.json"))
    monkeypatch.setattr(evaluation, "DUONG_DAN_TRANG_THAI_PHAT_HANH", str(evaluation_root / "missing-release.json"))


def _tom_tat_chay_hop_le_hien_tai():
    metric_names = ("dice", "iou", "recall", "precision", "specificity", "hd95_px")
    primary = {
        name: {
            "mean": 0.75,
            "median": 0.75,
            "std": 0.1,
            "min": 0.5,
            "max": 0.9,
            "n_valid": 2,
            "n_null": 0,
        }
        for name in metric_names
    }
    primary["hd95_px"].update(mean=2.0, median=2.0, min=1.0, max=3.0)
    return {
        "schema_version": 1,
        "run_id": "legacy_test_v1",
        "run_kind": "retrospective_test_replay",
        "status": "COMPLETE",
        "checkpoint_sha256": "c" * 64,
        "protocol_sha256": "d" * 64,
        "manifest_sha256": "e" * 64,
        "counts": {"total_samples": 2, "nonempty_gt_samples": 2, "empty_gt_samples": 0},
        "primary": primary,
        "secondary": {
            "all_images_agreement_dice": {"mean": 0.75},
            "micro_dice": 0.75,
            "micro_iou": 0.6,
        },
    }


def _write_current_run_pointer(evaluation_root, duong_dan_tom_tat):
    pointer = evaluation_root / "current_run.json"
    pointer.write_text(
        json.dumps(
            {
                "summary_path": str(duong_dan_tom_tat.relative_to(evaluation_root.parent)).replace("\\", "/"),
                "run_id": "legacy_test_v1",
                "run_kind": "retrospective_test_replay",
                "status": "COMPLETE",
                "checkpoint_sha256": "c" * 64,
                "protocol_sha256": "d" * 64,
                "manifest_sha256": "e" * 64,
            }
        ),
        encoding="utf-8",
    )
    return pointer


def test_metrics_does_not_read_summary_outside_evaluation_root(
    tmp_path, monkeypatch, evaluation_admin_access
):
    project = tmp_path / "project"
    evaluation_root = project / "evaluation"
    evaluation_root.mkdir(parents=True)
    private_summary = project / "backend" / "private-summary.json"
    private_summary.parent.mkdir(parents=True)
    private_summary.write_text(
        '{"counts":{"private":"synthetic-secret"},'
        '"primary":{"dice":{"mean":"synthetic-secret"}}}',
        encoding="utf-8",
    )
    pointer = evaluation_root / "current_run.json"
    pointer.write_text(json.dumps({"summary_path": str(private_summary)}), encoding="utf-8")
    monkeypatch.setattr(evaluation, "BASE_DIR", str(project))
    monkeypatch.setattr(evaluation, "DUONG_DAN_CHAY_HIEN_TAI", str(pointer))
    monkeypatch.setattr(evaluation, "DUONG_DAN_TRANG_THAI_PHAT_HANH", str(evaluation_root / "missing-release.json"))

    with TestClient(app) as client:
        phan_hoi = client.get("/api/evaluation/metrics")

    assert phan_hoi.status_code == 200
    assert phan_hoi.json()["current_run"] is None


def test_metrics_reports_missing_current_run_summary_without_claiming_completion(
    tmp_path, monkeypatch, evaluation_admin_access
):
    _write_metrics_fixture(tmp_path, monkeypatch)
    evaluation_root = tmp_path / "project" / "evaluation"
    pointer = evaluation_root / "current_run.json"
    pointer.write_text(
        json.dumps(
            {
                "summary_path": "evaluation/runs/legacy_test_v1/summary.json",
                "run_id": "legacy_test_v1",
                "run_kind": "retrospective_test_replay",
                "status": "COMPLETE",
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(evaluation, "DUONG_DAN_CHAY_HIEN_TAI", str(pointer))

    with TestClient(app) as client:
        phan_hoi = client.get("/api/evaluation/metrics")

    assert phan_hoi.status_code == 200
    payload = phan_hoi.json()
    assert payload["current_run"] is None
    assert payload["current_run_status"] == {
        "run_id": "legacy_test_v1",
        "status": "ARTIFACT_MISSING",
        "artifact_available": False,
    }


@pytest.mark.parametrize(
    "invalid_case",
    ["missing_metrics_section", "metric_out_of_range", "invalid_sample_count", "checkpoint_hash_mismatch"],
)
def test_metrics_withholds_current_run_with_invalid_summary_integrity(
    tmp_path, monkeypatch, evaluation_admin_access, invalid_case
):
    _write_metrics_fixture(tmp_path, monkeypatch)
    evaluation_root = tmp_path / "project" / "evaluation"
    summary = _tom_tat_chay_hop_le_hien_tai()
    if invalid_case == "missing_metrics_section":
        summary.pop("primary")
    elif invalid_case == "metric_out_of_range":
        summary["primary"]["dice"]["mean"] = 1.01
    elif invalid_case == "invalid_sample_count":
        summary["counts"]["total_samples"] = -1
    elif invalid_case == "checkpoint_hash_mismatch":
        summary["checkpoint_sha256"] = "f" * 64
    summary_path = evaluation_root / "runs" / "legacy_test_v1" / "summary.json"
    summary_path.parent.mkdir(parents=True)
    summary_path.write_text(json.dumps(summary), encoding="utf-8")
    pointer = _write_current_run_pointer(evaluation_root, summary_path)
    monkeypatch.setattr(evaluation, "DUONG_DAN_CHAY_HIEN_TAI", str(pointer))

    with TestClient(app) as client:
        phan_hoi = client.get("/api/evaluation/metrics")

    assert phan_hoi.status_code == 200
    payload = phan_hoi.json()
    assert payload["current_run"] is None
    assert payload["current_run_status"] == {
        "run_id": "legacy_test_v1",
        "status": "ARTIFACT_INVALID",
        "artifact_available": False,
    }


def test_metrics_loads_current_run_only_after_summary_integrity_validation(
    tmp_path, monkeypatch, evaluation_admin_access
):
    _write_metrics_fixture(tmp_path, monkeypatch)
    evaluation_root = tmp_path / "project" / "evaluation"
    summary_path = evaluation_root / "runs" / "legacy_test_v1" / "summary.json"
    summary_path.parent.mkdir(parents=True)
    summary_path.write_text(json.dumps(_tom_tat_chay_hop_le_hien_tai()), encoding="utf-8")
    pointer = _write_current_run_pointer(evaluation_root, summary_path)
    monkeypatch.setattr(evaluation, "DUONG_DAN_CHAY_HIEN_TAI", str(pointer))

    with TestClient(app) as client:
        phan_hoi = client.get("/api/evaluation/metrics")

    assert phan_hoi.status_code == 200
    payload = phan_hoi.json()
    assert payload["current_run_status"] == {
        "run_id": "legacy_test_v1",
        "status": "AVAILABLE",
        "artifact_available": True,
    }
    assert payload["current_run"]["primary"]["dice"]["mean"] == 0.75
