import csv
import json

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.routers import evaluation


def _ghi_chi_muc_mau(
    path, *, ma_ca_benh, duong_dan_anh, duong_dan_mat_na, row_overrides=None, omit_columns=()
):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as stream:
        fieldnames = (
            "case_id",
            "image_path",
            "mask_path",
            "dice",
            "iou",
            "recall",
            "precision",
            "specificity",
            "tp",
            "fp",
            "fn",
            "tn",
        )
        fieldnames = tuple(name for name in fieldnames if name not in omit_columns)
        writer = csv.DictWriter(
            stream,
            fieldnames=fieldnames,
        )
        writer.writeheader()
        row = {
            "case_id": ma_ca_benh,
            "image_path": duong_dan_anh,
            "mask_path": duong_dan_mat_na,
            "dice": 0.5,
            "iou": 0.4,
            "recall": 0.5,
            "precision": 0.5,
            "specificity": 0.5,
            "tp": 1,
            "fp": 1,
            "fn": 1,
            "tn": 1,
        }
        row.update(row_overrides or {})
        writer.writerow({name: row.get(name) for name in fieldnames})


def _write_metrics_fixture(tmp_path, monkeypatch):
    project = tmp_path / "project"
    evaluation_root = project / "evaluation"
    evaluation_root.mkdir(parents=True)
    danh_sach_tep = {
        "validation": evaluation_root / "validation.json",
        "test": evaluation_root / "test.json",
        "manifest": evaluation_root / "manifest.json",
    }
    contents = {
        "validation": {
            "count": 1,
            "dice_mean_all_cases": 0.8,
            "iou_mean_all_cases": 0.7,
            "recall_mean_all_cases": 0.8,
            "checkpoint_sha256": "a" * 64,
            "clinical_summary": {
                "foreground_dice_std": 0.1,
                "foreground_iou_std": 0.1,
                "precision_mean": 0.8,
                "specificity_all_cases": 0.9,
            },
        },
        "test": {
            "test_count": 1,
            "checkpoint_sha256": "b" * 64,
            "patient_level_independence_verified": False,
            "mean_per_image": {
                "dice": 0.8,
                "iou": 0.7,
                "recall": 0.8,
                "precision": 0.8,
                "specificity_background_pixels": 0.9,
                "specificity_normal_cases": None,
            },
        },
        "manifest": {"counts": {"train": 2}},
    }
    for name, duong_dan in danh_sach_tep.items():
        duong_dan.write_text(json.dumps(contents[name]), encoding="utf-8")

    monkeypatch.setattr(evaluation, "BASE_DIR", str(project))
    monkeypatch.setattr(evaluation, "DUONG_DAN_TOM_TAT_KIEM_DINH", str(danh_sach_tep["validation"]))
    monkeypatch.setattr(evaluation, "TEST_METRICS_PATH", str(danh_sach_tep["test"]))
    monkeypatch.setattr(evaluation, "DUONG_DAN_MANIFEST_TAP_CHIA", str(danh_sach_tep["manifest"]))
    monkeypatch.setattr(evaluation, "DUONG_DAN_CHAY_HIEN_TAI", str(evaluation_root / "missing-current.json"))
    monkeypatch.setattr(evaluation, "DUONG_DAN_TRANG_THAI_PHAT_HANH", str(evaluation_root / "missing-release.json"))
    return danh_sach_tep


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


def test_sample_source_resolver_rejects_paths_outside_project_root(tmp_path, monkeypatch):
    project = tmp_path / "project"
    project.mkdir()
    (tmp_path / "outside.jpg").write_bytes(b"private image bytes")
    (tmp_path / "outside.png").write_bytes(b"private mask bytes")
    monkeypatch.setattr(evaluation, "BASE_DIR", str(project))
    with pytest.raises(HTTPException) as error:
        evaluation._xac_dinh_nguon_mau("../outside.jpg")
    assert error.value.status_code == 404


def test_sample_source_resolver_rejects_project_files_outside_dataset_root(tmp_path, monkeypatch):
    project = tmp_path / "project"
    private_file = project / "backend" / ".env"
    private_file.parent.mkdir(parents=True)
    private_file.write_text("private configuration", encoding="utf-8")
    monkeypatch.setattr(evaluation, "BASE_DIR", str(project))
    with pytest.raises(HTTPException) as error:
        evaluation._xac_dinh_nguon_mau("backend/.env")
    assert error.value.status_code == 404


def test_prediction_mask_resolver_rejects_traversal_in_case_id(tmp_path, monkeypatch):
    project = tmp_path / "project"
    thu_muc_du_doan = project / "evaluation" / "predictions"
    thu_muc_du_doan.mkdir(parents=True)
    (project / "evaluation" / "outside.png").write_bytes(b"private prediction bytes")
    monkeypatch.setattr(evaluation, "BASE_DIR", str(project))
    monkeypatch.setattr(evaluation, "PRED_MASKS_DIR", str(thu_muc_du_doan))
    with pytest.raises(HTTPException) as error:
        evaluation._resolve_prediction_mask("..\\outside")
    assert error.value.status_code == 404


def test_sample_source_resolver_does_not_alias_missing_legacy_source_to_other_dataset(
    tmp_path, monkeypatch
):
    project = tmp_path / "project"
    relocated = project / "dataset" / "2d" / "images" / "sample.jpg"
    relocated.parent.mkdir(parents=True)
    relocated.write_bytes(b"different dataset image")
    monkeypatch.setattr(evaluation, "BASE_DIR", str(project))

    with pytest.raises(HTTPException) as error:
        evaluation._xac_dinh_nguon_mau(
            "dataset/Vinmec_2D/train/train_image/sample.jpg"
        )

    assert error.value.status_code == 503
    assert error.value.detail == "Evaluation sample source files are unavailable."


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
    monkeypatch.setattr(evaluation, "DUONG_DAN_TOM_TAT_KIEM_DINH", str(evaluation_root / "missing-validation.json"))
    monkeypatch.setattr(evaluation, "TEST_METRICS_PATH", str(evaluation_root / "missing-test.json"))
    monkeypatch.setattr(evaluation, "DUONG_DAN_MANIFEST_TAP_CHIA", str(evaluation_root / "missing-manifest.json"))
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


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("dice", ""),
        ("dice", "nan"),
        ("dice", "inf"),
        ("iou", "1.01"),
        ("tp", "-1"),
        ("fp", "1.5"),
    ],
)
def test_evaluation_samples_reject_malformed_metrics_and_counts(
    tmp_path, monkeypatch, evaluation_admin_access, field, value
):
    index = tmp_path / "samples.csv"
    _ghi_chi_muc_mau(
        index,
        ma_ca_benh="fixture-case",
        duong_dan_anh="dataset/image.jpg",
        duong_dan_mat_na="dataset/mask.png",
        row_overrides={field: value},
    )
    monkeypatch.setattr(evaluation, "PER_IMAGE_CSV_PATH", str(index))

    with pytest.raises(HTTPException) as error:
        evaluation._read_evaluation_sample_rows()
    assert error.value.status_code == 503


def test_evaluation_samples_reject_missing_metric_columns(
    tmp_path, monkeypatch, evaluation_admin_access
):
    index = tmp_path / "samples.csv"
    _ghi_chi_muc_mau(
        index,
        ma_ca_benh="fixture-case",
        duong_dan_anh="dataset/image.jpg",
        duong_dan_mat_na="dataset/mask.png",
        omit_columns=("precision",),
    )
    monkeypatch.setattr(evaluation, "PER_IMAGE_CSV_PATH", str(index))

    with pytest.raises(HTTPException) as error:
        evaluation._read_evaluation_sample_rows()
    assert error.value.status_code == 503


def test_evaluation_sample_list_fails_closed_when_provenance_is_unverified(
    tmp_path, monkeypatch, evaluation_admin_access
):
    project = tmp_path / "project"
    project.mkdir()
    index = tmp_path / "samples.csv"
    _ghi_chi_muc_mau(
        index,
        ma_ca_benh="fixture-case",
        duong_dan_anh="dataset/image.jpg",
        duong_dan_mat_na="dataset/mask.png",
    )
    monkeypatch.setattr(evaluation, "BASE_DIR", str(project))
    monkeypatch.setattr(evaluation, "PER_IMAGE_CSV_PATH", str(index))

    with TestClient(app) as client:
        phan_hoi = client.get("/api/evaluation/samples")

    assert phan_hoi.status_code == 503
    assert "provenance" in phan_hoi.json()["detail"].lower()


def test_workstation_bundle_rejects_out_of_range_benchmark_metric(
    tmp_path, monkeypatch, evaluation_admin_access
):
    project = tmp_path / "project"
    tap_du_lieu = project / "dataset"
    tap_du_lieu.mkdir(parents=True)
    (tap_du_lieu / "image.jpg").write_bytes(b"image")
    (tap_du_lieu / "mask.png").write_bytes(b"mask")
    index = tmp_path / "samples.csv"
    _ghi_chi_muc_mau(
        index,
        ma_ca_benh="fixture-case",
        duong_dan_anh="dataset/image.jpg",
        duong_dan_mat_na="dataset/mask.png",
        row_overrides={"dice": "1.01"},
    )
    monkeypatch.setattr(evaluation, "BASE_DIR", str(project))
    monkeypatch.setattr(evaluation, "PER_IMAGE_CSV_PATH", str(index))
    monkeypatch.setattr(evaluation, "PRED_MASKS_DIR", str(project / "predictions"))

    with pytest.raises(HTTPException) as error:
        evaluation._read_evaluation_sample_rows()
    assert error.value.status_code == 503


@pytest.mark.parametrize(
    ("artifact", "payload"),
    [
        ("manifest", "{"),
        ("manifest", "[]"),
        ("manifest", '{"counts":[]}'),
        ("manifest", '{"counts":{"train":-1}}'),
        ("validation", "[]"),
        ("validation", '{"clinical_summary":[]}'),
        ("validation", '{"dice_mean_all_cases":NaN,"clinical_summary":{}}'),
        ("validation", '{"dice_mean_all_cases":1.01,"clinical_summary":{}}'),
        ("test", '{"mean_per_image":[]}'),
        ("test", '{"mean_per_image":{"dice":-0.1}}'),
    ],
)
def test_metrics_withhold_legacy_values_without_reading_archive_artifacts(
    tmp_path, monkeypatch, evaluation_admin_access, artifact, payload
):
    danh_sach_tep = _write_metrics_fixture(tmp_path, monkeypatch)
    danh_sach_tep[artifact].write_text(payload, encoding="utf-8")

    with TestClient(app) as client:
        phan_hoi = client.get("/api/evaluation/metrics")

    assert phan_hoi.status_code == 200
    result = phan_hoi.json()
    assert result["archived_split_status"]["status"] == "BLOCKED"
    assert result["validation"]["count"] is None
    assert result["validation"]["dice_mean"] is None
    assert result["test"]["count"] is None
    assert result["test"]["dice_mean"] is None
