"""
Model evaluation metrics.
"""

import json
import math
import os
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException

from backend.app.config import SYNTHETIC_DEMO_MODE
from backend.app.security import require_admin

router = APIRouter(dependencies=[Depends(require_admin)])


BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
DUONG_DAN_CHAY_HIEN_TAI = os.path.join(BASE_DIR, "evaluation", "current_run.json")
DUONG_DAN_TRANG_THAI_PHAT_HANH = os.path.join(BASE_DIR, "evaluation", "milestone_3_final", "report", "release_status.json")
def _resolve_project_artifact(path: str | Path) -> Path:
    """Resolve a benchmark artifact only when it remains inside the project root."""
    root = Path(BASE_DIR).resolve()
    try:
        resolved = Path(path).resolve()
    except (OSError, RuntimeError, ValueError) as exc:
        raise HTTPException(status_code=404, detail="Evaluation artifact not accessible.") from exc
    try:
        resolved.relative_to(root)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="Evaluation artifact not accessible.") from exc
    return resolved


def _resolve_evaluation_summary(path: str | Path) -> Path:
    evaluation_root = (Path(BASE_DIR) / "evaluation").resolve()
    candidate = Path(path)
    if not candidate.is_absolute():
        candidate = Path(BASE_DIR) / candidate
    resolved = _resolve_project_artifact(candidate)
    try:
        resolved.relative_to(evaluation_root)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="Evaluation summary not accessible.") from exc
    if resolved.suffix.lower() != ".json":
        raise HTTPException(status_code=404, detail="Evaluation summary not accessible.")
    return resolved


def _reject_nonfinite_json_constant(value: str):
    raise ValueError(f"Non-finite JSON constant: {value}")


def _kiem_tra_hop_le_tom_tat_chay_hien_tai(pointer: dict[str, Any], summary: dict[str, Any]):
    required_fields = {"counts", "primary", "secondary"}
    if not required_fields.issubset(summary):
        raise ValueError("Current run summary is missing required sections.")

    counts = summary["counts"]
    primary = summary["primary"]
    secondary = summary["secondary"]
    if not isinstance(counts, dict) or not isinstance(primary, dict) or not isinstance(secondary, dict):
        raise ValueError("Current run summary has invalid section types.")

    count_fields = ("total_samples", "nonempty_gt_samples", "empty_gt_samples")
    if any(
        isinstance(counts.get(field), bool)
        or not isinstance(counts.get(field), int)
        or counts[field] < 0
        for field in count_fields
    ):
        raise ValueError("Current run summary has invalid sample counts.")
    if counts["total_samples"] != counts["nonempty_gt_samples"] + counts["empty_gt_samples"]:
        raise ValueError("Current run summary sample counts do not reconcile.")

    bounded_metrics = {"dice", "iou", "recall", "precision", "specificity"}
    required_metrics = bounded_metrics | {"hd95_px"}
    if not required_metrics.issubset(primary):
        raise ValueError("Current run summary is missing primary metrics.")
    statistic_fields = ("mean", "median", "std", "min", "max")
    for name in required_metrics:
        metric = primary[name]
        if not isinstance(metric, dict):
            raise ValueError("Current run primary metric has an invalid shape.")
        for field in statistic_fields:
            value = metric.get(field)
            if value is None:
                continue
            try:
                valid = (
                    not isinstance(value, bool)
                    and isinstance(value, (int, float))
                    and math.isfinite(value)
                    and value >= 0
                    and (name not in bounded_metrics or value <= 1)
                )
            except OverflowError:
                valid = False
            if not valid:
                raise ValueError("Current run summary contains an invalid metric value.")
        for field in ("n_valid", "n_null"):
            value = metric.get(field)
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise ValueError("Current run summary contains invalid metric counts.")

    agreement = secondary.get("all_images_agreement_dice")
    if not isinstance(agreement, dict):
        raise ValueError("Current run summary has invalid agreement metrics.")
    secondary_metrics = {
        "all_images_agreement_dice": agreement.get("mean"),
        "micro_dice": secondary.get("micro_dice"),
        "micro_iou": secondary.get("micro_iou"),
    }
    for value in secondary_metrics.values():
        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(value)
            or not 0 <= value <= 1
        ):
            raise ValueError("Current run summary contains invalid secondary metrics.")

    for field in ("checkpoint_sha256", "protocol_sha256", "manifest_sha256"):
        pointer_hash = pointer.get(field)
        summary_hash = summary.get(field)
        if pointer_hash is None and summary_hash is None:
            continue
        if (
            not isinstance(pointer_hash, str)
            or not isinstance(summary_hash, str)
            or len(pointer_hash) != 64
            or any(character not in "0123456789abcdefABCDEF" for character in pointer_hash)
            or pointer_hash.lower() != summary_hash.lower()
        ):
            raise ValueError("Current run pointer hash does not match its summary.")

    if summary.get("run_id") != pointer.get("run_id"):
        raise ValueError("Current run pointer does not match the summary run ID.")
    return counts, primary, secondary, agreement


@router.get("/metrics")
def get_evaluation_metrics():
    """Return verified metrics for the current run and release evidence status."""
    # Expose pointer availability separately so a stale pointer cannot imply a completed run.
    current_run = None
    current_run_status = {
        "run_id": None,
        "status": "NO_POINTER",
        "artifact_available": False,
    }
    if SYNTHETIC_DEMO_MODE:
        current_run_status["status"] = "SYNTHETIC_DEMO_BLOCKED"
    elif os.path.exists(DUONG_DAN_CHAY_HIEN_TAI):
        current_run_status["status"] = "INVALID_POINTER"
        try:
            with open(DUONG_DAN_CHAY_HIEN_TAI, encoding="utf-8") as f:
                ptr = json.load(f, parse_constant=_reject_nonfinite_json_constant)
            if not isinstance(ptr, dict):
                raise ValueError("Current run pointer must be a JSON object.")
            run_id = ptr.get("run_id")
            if not isinstance(run_id, str) or not run_id.strip():
                raise ValueError("Current run pointer has no valid run ID.")
            current_run_status["run_id"] = run_id
            sum_path = ptr.get("summary_path")
            if not isinstance(sum_path, str) or not sum_path.strip():
                raise ValueError("Current run pointer has no summary path.")
            full_sum_path = _resolve_evaluation_summary(sum_path)
            if not full_sum_path.is_file():
                current_run_status["status"] = "ARTIFACT_MISSING"
            else:
                current_run_status["status"] = "ARTIFACT_INVALID"
                with open(full_sum_path, encoding="utf-8") as sf:
                    sum_data = json.load(sf, parse_constant=_reject_nonfinite_json_constant)
                if not isinstance(sum_data, dict):
                    raise ValueError("Current run summary must be a JSON object.")
                counts, primary, secondary, agreement = _kiem_tra_hop_le_tom_tat_chay_hien_tai(ptr, sum_data)
                current_run = {
                    "run_id": run_id,
                    "run_kind": ptr.get("run_kind"),
                    "label": ptr.get("label", run_id),
                    "status": ptr.get("status", "COMPLETE"),
                    "is_historical": ptr.get("run_kind") == "retrospective_test_replay",
                    "checkpoint_sha256": ptr.get("checkpoint_sha256"),
                    "protocol_sha256": ptr.get("protocol_sha256"),
                    "manifest_sha256": ptr.get("manifest_sha256"),
                    "counts": counts,
                    "primary": {
                        key: {
                            field: metric.get(field)
                            for field in (
                                "mean",
                                "median",
                                "std",
                                "min",
                                "max",
                                "n_valid",
                                "n_null",
                                "null_reason",
                            )
                        }
                        for key, metric in primary.items()
                    },
                    "secondary": {
                        "micro_dice": secondary.get("micro_dice"),
                        "micro_iou": secondary.get("micro_iou"),
                        "all_images_agreement_dice": agreement.get("mean"),
                    },
                }
                current_run_status.update(status="AVAILABLE", artifact_available=True)
        except Exception:
            current_run = None

    # Load release status / blockers if present
    evidence_status = {
        "prototype_ready": True,
        "evaluation_complete": False,
        "independent_gate_status": "BLOCKED",
        "blockers": ["Independent test cohort patient-level mapping unverified (independent_gate status: BLOCKED)"],
    }
    if os.path.exists(DUONG_DAN_TRANG_THAI_PHAT_HANH):
        try:
            with open(DUONG_DAN_TRANG_THAI_PHAT_HANH, encoding="utf-8") as rf:
                rel = json.load(rf, parse_constant=_reject_nonfinite_json_constant)
                evidence_status["prototype_ready"] = rel.get("prototype_ready", True)
                evidence_status["evaluation_complete"] = rel.get("evaluation_complete", False)
                evidence_status["independent_gate_status"] = rel.get("independent_gate_status", "BLOCKED")
                evidence_status["blockers"] = rel.get("blockers", [])
        except Exception:
            pass

    return {
        "schema_version": 3,
        "current_run": current_run,
        "current_run_status": current_run_status,
        "evidence_status": evidence_status,
    }
