"""
Tests for Evaluation Report Builder and Artifact Integration (Task 19).
Verifies:
1. Report values are strictly artifact-derived.
2. Missing cohorts are never reported as 0.0 scores.
3. Current run hash mismatches are loudly visible/rejected.
4. Legacy evaluation is explicitly labeled as historical / retrospective replay.
5. Technical testers are never counted as clinicians.
6. Patient identity status is reported without blocking evaluation completeness.
"""

import csv
import json
from pathlib import Path

import pytest

from scripts.build_evaluation_report import (
    audit_current_run_pointer,
    build_report,
    kiem_toan_tom_tat_chay,
)

ROOT = Path(__file__).resolve().parents[1]


def test_report_values_are_artifact_derived(tmp_path):
    """Report metrics must be extracted directly from artifact summary.json files."""
    run_dir = tmp_path / "mock_val"
    run_dir.mkdir()
    summary_data = {
        "schema_version": 1,
        "run_id": "val_mock",
        "run_kind": "validation_dry_run",
        "status": "COMPLETE",
        "protocol_sha256": "abc111",
        "manifest_sha256": "def222",
        "checkpoint_sha256": "417828fa74349d0f7909434f9ad1ad7cb3258b64d41d3d756e2e80569744697d",
        "counts": {"total_samples": 50, "nonempty_gt_samples": 50, "empty_gt_samples": 0},
        "primary": {
            "dice": {"mean": 0.671731, "median": 0.758751, "n_valid": 50, "n_null": 0},
            "iou": {"mean": 0.554238, "median": 0.611280, "n_valid": 50, "n_null": 0},
            "recall": {"mean": 0.697852, "median": 0.791255, "n_valid": 50, "n_null": 0},
            "precision": {"mean": 0.752697, "median": 0.857712, "n_valid": 50, "n_null": 0},
            "specificity": {"mean": 0.972636, "median": 0.983766, "n_valid": 50, "n_null": 0},
            "hd95_px": {"mean": 102.4336, "median": 88.8487, "n_valid": 50, "n_null": 0},
        },
        "secondary": {
            "micro_dice": 0.7504,
            "micro_iou": 0.6005,
            "total_tp": 1000,
            "total_fp": 200,
            "total_fn": 300,
            "total_tn": 5000,
        },
    }
    (run_dir / "summary.json").write_text(json.dumps(summary_data), encoding="utf-8")

    out_dir = tmp_path / "report_out"
    bao_cao = build_report(
        root=tmp_path,
        danh_sach_thu_muc_chay=[run_dir],
        thu_muc_hitl=None,
        thu_muc_nguoi_dung=None,
        duong_dan_cong_chan_doc_lap=None,
        output=out_dir,
    )

    assert bao_cao["runs"][0]["primary"]["dice"]["mean"] == 0.671731
    results_md = (out_dir / "results.md").read_text(encoding="utf-8")
    assert "0.6717" in results_md
    assert "0.5542" in results_md
    assert (out_dir / "release_status.json").exists()


def test_missing_cohort_never_becomes_zero_score(tmp_path):
    """Missing runs/cohorts must retain null/None values, never coerce to 0.0 or 0%."""
    run_dir = tmp_path / "mock_empty_metrics"
    run_dir.mkdir()
    summary_data = {
        "schema_version": 1,
        "run_id": "test_unrun",
        "run_kind": "independent_test",
        "status": "BLOCKED",
        "protocol_sha256": "abc111",
        "checkpoint_sha256": "417828fa74349d0f7909434f9ad1ad7cb3258b64d41d3d756e2e80569744697d",
        "counts": {"total_samples": 0, "nonempty_gt_samples": 0, "empty_gt_samples": 0},
        "primary": {
            "dice": {"mean": None, "median": None, "n_valid": 0, "n_null": 0, "null_reason": "unrun_or_blocked"},
        },
    }
    (run_dir / "summary.json").write_text(json.dumps(summary_data), encoding="utf-8")

    out_dir = tmp_path / "report_out"
    bao_cao = build_report(
        root=tmp_path,
        danh_sach_thu_muc_chay=[run_dir],
        thu_muc_hitl=None,
        thu_muc_nguoi_dung=None,
        duong_dan_cong_chan_doc_lap=None,
        output=out_dir,
    )

    dice_entry = bao_cao["runs"][0]["primary"]["dice"]
    assert dice_entry["mean"] is None
    assert dice_entry.get("null_reason") == "unrun_or_blocked"
    results_md = (out_dir / "results.md").read_text(encoding="utf-8")
    assert "0.0000" not in results_md
    assert "Chưa có / Không xác định" in results_md or "N/A" in results_md


def test_current_run_hash_mismatch_visible(tmp_path):
    """Audit must fail loudly if current_run.json points to a summary with mismatched hashes."""
    run_dir = tmp_path / "tampered_run"
    run_dir.mkdir()
    summary_data = {
        "schema_version": 1,
        "run_id": "val_1",
        "run_kind": "validation_dry_run",
        "status": "COMPLETE",
        "protocol_sha256": "legit_protocol_hash",
        "manifest_sha256": "manifest_hash",
        "checkpoint_sha256": "417828fa74349d0f7909434f9ad1ad7cb3258b64d41d3d756e2e80569744697d",
        "counts": {"total_samples": 10},
        "primary": {},
    }
    summary_path = run_dir / "summary.json"
    summary_path.write_text(json.dumps(summary_data), encoding="utf-8")

    pointer_data = {
        "summary_path": str(summary_path),
        "run_id": "val_1",
        "run_kind": "validation_dry_run",
        "protocol_sha256": "TAMPERED_PROTOCOL_HASH",  # Mismatch!
        "checkpoint_sha256": "417828fa74349d0f7909434f9ad1ad7cb3258b64d41d3d756e2e80569744697d",
    }
    pointer_file = tmp_path / "current_run.json"
    pointer_file.write_text(json.dumps(pointer_data), encoding="utf-8")

    with pytest.raises(ValueError, match="Hash mismatch|protocol_sha256 mismatch"):
        audit_current_run_pointer(pointer_file)


def test_legacy_evaluation_is_historical(tmp_path):
    """Runs with kind retrospective_test_replay must be tagged as historical/retrospective."""
    run_dir = tmp_path / "legacy_test_v1"
    run_dir.mkdir()
    summary_data = {
        "schema_version": 1,
        "run_id": "legacy_test_v1",
        "run_kind": "retrospective_test_replay",
        "status": "COMPLETE",
        "protocol_sha256": "7ca6c3791b4c2266fd1717276aaf4d2072798010a688851abca5f51f490474bb",
        "checkpoint_sha256": "417828fa74349d0f7909434f9ad1ad7cb3258b64d41d3d756e2e80569744697d",
        "counts": {"total_samples": 402},
        "primary": {
            "dice": {"mean": 0.7289, "median": 0.8045, "n_valid": 402, "n_null": 0},
        },
    }
    (run_dir / "summary.json").write_text(json.dumps(summary_data), encoding="utf-8")

    audit = kiem_toan_tom_tat_chay(run_dir / "summary.json")
    assert audit["is_historical_replay"] is True
    assert "retrospective" in audit["kind_label"].lower()
    assert "independent" not in audit["kind_label"].lower()


def test_technical_tester_not_clinician(tmp_path):
    """User study summary must not conflate technical testers with actual clinicians."""
    user_study_dir = tmp_path / "user_study"
    user_study_dir.mkdir()
    study_status = {
        "study_status": "NOT_CONDUCTED",
        "clinician_count": 0,
        "technical_count": 1,
        "total_participants": 1,
        "has_clinician_validation": False,
    }
    (user_study_dir / "study_status.json").write_text(json.dumps(study_status), encoding="utf-8")

    out_dir = tmp_path / "report_out"
    bao_cao = build_report(
        root=tmp_path,
        danh_sach_thu_muc_chay=[],
        thu_muc_hitl=None,
        thu_muc_nguoi_dung=user_study_dir,
        duong_dan_cong_chan_doc_lap=None,
        output=out_dir,
    )

    user_info = bao_cao["user_study"]
    assert user_info["clinician_count"] == 0
    assert user_info["technical_count"] == 1
    assert user_info["has_clinician_validation"] is False
    assert user_info["study_status"] == "NOT_CONDUCTED"

    results_md = (out_dir / "results.md").read_text(encoding="utf-8")
    assert "NOT_CONDUCTED" in results_md
    assert "0 bác sĩ" in results_md or "0 clinician" in results_md.lower()


def test_patient_identity_gate_does_not_block_evaluation_completeness(tmp_path):
    """Patient identity status is reported but does not gate evaluation completeness."""
    gate_dir = tmp_path / "independent_gate"
    gate_dir.mkdir()
    gate_file = gate_dir / "audit.json"
    gate_file.write_text(
        json.dumps(
            {
                "status": "BLOCKED",
                "counts": {"total": 402, "valid": 0, "failed": 402},
                "errors": ["Sample has empty patient_id; required for independent_test"],
            }
        ),
        encoding="utf-8",
    )

    study_dir = tmp_path / "study"
    study_dir.mkdir()
    (study_dir / "study_status.json").write_text(
        json.dumps({
            "study_status": "NOT_CONDUCTED",
            "clinician_count": 0,
            "technical_acceptance": "PASS",
            "technical_fallback_verified": True,
            "has_clinician_validation": False,
        }),
        encoding="utf-8",
    )
    out_dir = tmp_path / "report_out"
    _ = build_report(
        root=tmp_path,
        danh_sach_thu_muc_chay=[],
        thu_muc_hitl=None,
        thu_muc_nguoi_dung=study_dir,
        duong_dan_cong_chan_doc_lap=gate_file,
        checks={"overall_exit_code": 0, "live_browser_verified": True},
        output=out_dir,
    )

    status_json = json.loads((out_dir / "release_status.json").read_text(encoding="utf-8"))
    assert status_json["prototype_ready"] is True
    assert status_json["evaluation_complete"] is True
    assert any("image-level" in limitation.lower() for limitation in status_json["limitations"])


def test_fallback_is_not_a_clinician_blocker(tmp_path):
    """Verified technical acceptance permits workflow completion without clinician validation."""
    from scripts.build_evaluation_report import suy_ra_trang_thai_phat_hanh

    # Subcase A: Gate is PASS, technical fallback verified, prototype ready
    checks_pass = {
        "overall_exit_code": 0,
        "live_browser_verified": True,
        "skip_browser": False,
        "browser_skipped": False,
    }
    independent_gate_pass = {
        "status": "PASS",
        "counts": {"total": 402, "valid": 402, "failed": 0},
    }
    user_study_fallback = {
        "study_status": "NOT_CONDUCTED",
        "clinician_count": 0,
        "technical_acceptance": "PASS",
        "technical_fallback_verified": True,
        "has_clinician_validation": False,
    }
    runs_completed = [
        {
            "run_id": "holdout_test",
            "run_kind": "independent_test",
            "status": "COMPLETE",
            "primary": {"dice": {"mean": 0.74}},
        }
    ]

    status_pass = suy_ra_trang_thai_phat_hanh(
        checks=checks_pass,
        cong_chan_doc_lap=independent_gate_pass,
        ca_chup_nguoi_dung=user_study_fallback,
        runs=runs_completed,
    )
    assert status_pass["prototype_ready"] is True
    assert status_pass["evaluation_complete"] is True
    assert status_pass["clinician_validation"] is False
    assert not any("clinician user study" in b.lower() for b in status_pass.get("blockers", []))

    # Patient identity status does not change workflow completion.
    independent_gate_blocked = {
        "status": "BLOCKED",
        "counts": {"total": 402, "valid": 0, "failed": 402},
        "errors": ["Sample has empty patient_id"],
    }
    status_blocked = suy_ra_trang_thai_phat_hanh(
        checks=checks_pass,
        cong_chan_doc_lap=independent_gate_blocked,
        ca_chup_nguoi_dung=user_study_fallback,
        runs=runs_completed,
    )
    assert status_blocked["prototype_ready"] is True
    assert status_blocked["evaluation_complete"] is True
    assert status_blocked["clinician_validation"] is False
    assert any("image-level" in limitation.lower() for limitation in status_blocked.get("limitations", []))


@pytest.mark.parametrize(
    "user_study",
    [
        {
            "study_status": "SIMULATED_DATA_GENERATED",
            "clinician_count": 5,
            "has_clinician_validation": True,
        },
        {"study_status": "NOT_CONDUCTED", "clinician_count": 5, "has_clinician_validation": True},
        {"study_status": "UNKNOWN", "clinician_count": 5, "has_clinician_validation": True},
        {"study_status": "CONDUCTED", "clinician_count": 0, "has_clinician_validation": True},
        {"study_status": "CONDUCTED", "clinician_count": True, "has_clinician_validation": True},
    ],
)
def test_clinician_release_gate_fails_closed_on_unverified_study_status(user_study):
    from scripts.build_evaluation_report import suy_ra_trang_thai_phat_hanh

    status = suy_ra_trang_thai_phat_hanh(ca_chup_nguoi_dung=user_study)

    assert status["clinician_validation"] is False


def test_clinician_release_gate_accepts_explicit_conducted_record():
    from scripts.build_evaluation_report import suy_ra_trang_thai_phat_hanh

    status = suy_ra_trang_thai_phat_hanh(
        ca_chup_nguoi_dung={
            "study_status": "CONDUCTED",
            "clinician_count": 1,
            "has_clinician_validation": True,
            "clinician_provenance_verified": True,
        }
    )

    assert status["clinician_validation"] is True


def test_technical_participant_count_alone_does_not_pass_fallback():
    from scripts.build_evaluation_report import suy_ra_trang_thai_phat_hanh

    status = suy_ra_trang_thai_phat_hanh(
        checks={
            "overall_exit_code": 0,
            "live_browser_verified": True,
            "skip_browser": False,
        },
        cong_chan_doc_lap={"status": "PASS"},
        ca_chup_nguoi_dung={
            "study_status": "NOT_CONDUCTED",
            "clinician_count": 0,
            "technical_count": 1,
            "has_clinician_validation": False,
        },
        runs=[{"run_kind": "independent_test", "status": "COMPLETE"}],
    )

    assert status["evaluation_complete"] is False
    assert status["clinician_validation"] is False


@pytest.mark.parametrize(
    "user_study",
    [
        {"study_status": "NOT_CONDUCTED", "technical_acceptance": "PASS"},
        {"study_status": "NOT_CONDUCTED", "technical_fallback_verified": True},
    ],
)
def test_technical_fallback_requires_both_status_and_verification(user_study):
    from scripts.build_evaluation_report import suy_ra_trang_thai_phat_hanh

    status = suy_ra_trang_thai_phat_hanh(
        checks={"overall_exit_code": 0, "live_browser_verified": True},
        cong_chan_doc_lap={"status": "PASS"},
        ca_chup_nguoi_dung=user_study,
        runs=[{"run_kind": "independent_test", "status": "COMPLETE"}],
    )

    assert status["evaluation_complete"] is False


def test_report_does_not_claim_technical_acceptance_without_evidence(tmp_path):
    user_study_dir = tmp_path / "user_study"
    user_study_dir.mkdir()
    (user_study_dir / "study_status.json").write_text(
        json.dumps(
            {
                "study_status": "NOT_CONDUCTED",
                "clinician_count": 0,
                "technical_count": 1,
                "total_participants": 1,
                "has_clinician_validation": False,
            }
        ),
        encoding="utf-8",
    )
    output = tmp_path / "report"
    build_report(
        root=tmp_path,
        danh_sach_thu_muc_chay=[],
        thu_muc_hitl=None,
        thu_muc_nguoi_dung=user_study_dir,
        duong_dan_cong_chan_doc_lap=None,
        output=output,
        checks={"overall_exit_code": 0, "live_browser_verified": True},
    )

    results_md = (output / "results.md").read_text(encoding="utf-8")
    limitations_md = (output / "limitations.md").read_text(encoding="utf-8")
    with (output / "evidence_matrix.csv").open(encoding="utf-8", newline="") as stream:
        evidence_matrix = {row["requirement_id"]: row for row in csv.DictReader(stream)}
    release_status = json.loads((output / "release_status.json").read_text(encoding="utf-8"))
    open_issues = (output / "open_issues.csv").read_text(encoding="utf-8")
    assert "(Technical Acceptance)**: NOT VERIFIED" in results_md
    assert "(Technical Acceptance)**: PASS" not in results_md
    assert "Manual Technical Acceptance" not in limitations_md
    assert evidence_matrix["R4"]["status"] == "NOT_CONDUCTED / NOT VERIFIED"
    assert "Standard U-Net (Baseline v1)" not in results_md
    assert "threshold: $\\ge 0.5$" not in results_md
    assert "False Negative Dominant" not in results_md
    assert "59 cặp" not in open_issues
    assert evidence_matrix["R2"]["status"] == "NOT VERIFIED"
    assert evidence_matrix["APP-P0"]["status"] == "NOT VERIFIED"
    assert evidence_matrix["APP-E2E"]["status"] == "VERIFIED"
    assert any("technical acceptance fallback not verified" in item for item in release_status["blockers"])


def test_report_uses_model_metadata_when_provided(tmp_path):
    selection_path = tmp_path / "evaluation" / "selected_model.json"
    selection_path.parent.mkdir(parents=True)
    selection_path.write_text(
        json.dumps(
            {
                "model": "U-Net++ with ResNet34 ImageNet encoder",
                "architecture": "unetplusplus_resnet34",
                "threshold": 0.4,
                "checkpoint_sha256": "abc123",
                "candidate_only": True,
                "inference_protocol": {
                    "letterbox_size": [512, 512],
                    "postprocessing": "averaged flip TTA",
                    "metric_mask_resolution": "512x512",
                },
            }
        ),
        encoding="utf-8",
    )
    output = tmp_path / "report"
    build_report(
        root=tmp_path,
        danh_sach_thu_muc_chay=[],
        thu_muc_hitl=None,
        thu_muc_nguoi_dung=None,
        duong_dan_cong_chan_doc_lap=None,
        output=output,
        prototype_checks_passed=False,
    )

    results_md = (output / "results.md").read_text(encoding="utf-8")
    assert "U-Net++ with ResNet34 ImageNet encoder" in results_md
    assert "unetplusplus_resnet34" in results_md
    assert "$\\ge 0.4$" in results_md
    assert "abc123" in results_md
    assert "candidate only" in results_md.lower()


def test_unknown_evidence_has_no_defaults(tmp_path):
    """Missing runs/evidence must not populate hardcoded checkpoint hashes or default participant counts."""
    out_dir = tmp_path / "unknown_report"
    bao_cao = build_report(
        root=tmp_path,
        danh_sach_thu_muc_chay=[],
        thu_muc_hitl=None,
        thu_muc_nguoi_dung=None,
        duong_dan_cong_chan_doc_lap=None,
        output=out_dir,
        prototype_checks_passed=False,
    )

    # Checkpoint SHA must be None or UNKNOWN, not the hardcoded hash
    assert bao_cao["checkpoint_sha256"] in (None, "UNKNOWN")
    assert bao_cao["checkpoint_sha256"] != "417828fa74349d0f7909434f9ad1ad7cb3258b64d41d3d756e2e80569744697d"

    # User study without evidence must not fabricate technical_count=1
    user_info = bao_cao["user_study"]
    assert user_info.get("technical_count") in (None, 0)
    assert user_info.get("clinician_count") == 0
    assert user_info.get("has_clinician_validation") is False

    # Timestamp must not be hardcoded historical string
    assert bao_cao["generated_at"] != "2026-10-16T23:59:59Z"
    assert "T" in bao_cao["generated_at"]

    assert bao_cao["prototype_ready"] is False
    assert bao_cao["evaluation_complete"] is False


def test_browser_skip_prevents_readiness(tmp_path):
    """Skipping browser verification prevents prototype readiness even with overall_exit_code=0."""
    from scripts.build_evaluation_report import suy_ra_trang_thai_phat_hanh

    checks = {
        "overall_exit_code": 0,
        "skip_browser": True,
        "browser_skipped": True,
        "live_browser_verified": False,
    }
    status = suy_ra_trang_thai_phat_hanh(checks=checks)
    assert status["prototype_ready"] is False
    assert status["evaluation_complete"] is False
    assert any("browser" in b.lower() for b in status.get("blockers", []))


def test_boolean_prototype_flag_cannot_create_browser_evidence(tmp_path):
    output = tmp_path / "report"
    bao_cao = build_report(
        root=tmp_path,
        danh_sach_thu_muc_chay=[],
        thu_muc_hitl=None,
        thu_muc_nguoi_dung=None,
        duong_dan_cong_chan_doc_lap=None,
        output=output,
        prototype_checks_passed=True,
    )

    final_checks = json.loads((output / "final_checks.json").read_text(encoding="utf-8"))
    assert bao_cao["prototype_ready"] is False
    assert final_checks["prototype_ready"] is False
    assert final_checks["live_browser_verified"] is False


def test_report_does_not_persist_raw_check_command_output(tmp_path):
    output = tmp_path / "report"
    build_report(
        root=tmp_path,
        danh_sach_thu_muc_chay=[],
        thu_muc_hitl=None,
        thu_muc_nguoi_dung=None,
        duong_dan_cong_chan_doc_lap=None,
        output=output,
        checks={
            "overall_exit_code": 0,
            "live_browser_verified": True,
            "commands": [{"name": "private test command", "exit_code": 0, "stdout": "sensitive-output"}],
        },
    )

    release_status = (output / "release_status.json").read_text(encoding="utf-8")
    assert "sensitive-output" not in release_status
    assert "private test command" not in release_status


def test_status_build_paths_agree(tmp_path):
    """release_status.json and final_checks.json must agree on readiness and evaluation gates."""
    out_dir = tmp_path / "agree_report"
    checks = {
        "overall_exit_code": 0,
        "skip_browser": False,
        "browser_skipped": False,
        "live_browser_verified": True,
        "commands": [{"name": "release_e2e", "exit_code": 0}],
    }
    build_report(
        root=tmp_path,
        danh_sach_thu_muc_chay=[],
        thu_muc_hitl=None,
        thu_muc_nguoi_dung=None,
        duong_dan_cong_chan_doc_lap=None,
        output=out_dir,
        checks=checks,
    )

    release_status = json.loads((out_dir / "release_status.json").read_text(encoding="utf-8"))
    final_checks = json.loads((out_dir / "final_checks.json").read_text(encoding="utf-8"))

    assert release_status["prototype_ready"] == final_checks["prototype_ready"]
    assert release_status["evaluation_complete"] == final_checks["evaluation_complete"]
    assert release_status.get("clinician_validation", False) == final_checks.get("clinician_validation", False)
