"""Join observed Playwright assertions and exact Pytest outcomes per operation."""

import argparse
import json
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path


PYTEST_CONTRACTS = {
    ("post", "/api/reviews/batch"): (
        "test_review_restart::test_review_request_survives_server_restart[before_commit]",
        "test_review_restart::test_review_request_survives_server_restart[after_commit]",
    ),
    ("post", "/api/cases/{study_id}/sign-off"): (
        "test_report_signoff_integration::test_new_preliminary_signoffs_are_rejected_without_writes",
        "test_report_signoff_integration::test_doctor_sign_off_success_and_worm_audit_log",
    ),
    ("get", "/api/cases/{study_id}/report-preview"): (
        "test_report_signoff_integration::test_report_pdf_after_signoff_emits_doctor_signature_and_worm_digest",
    ),
    ("post", "/api/upload"): (
        "test_duplicate_upload::test_upload_replay_after_commit_returns_existing_image_without_duplicate",
    ),
    ("post", "/api/predict/{image_id}"): (
        "test_case_leases::test_upload_iqa_and_prediction_writes_require_the_active_lease",
    ),
    ("post", "/api/images/{image_id}/calibrate"): (
        "test_case_leases::test_image_calibration_requires_the_active_case_lease",
    ),
    ("post", "/api/cases/{study_id}/images/{image_id}/reviews/{review_id}/ground-truth-confirmation"): (
        "test_ground_truth_confirmation::test_assigned_doctor_confirms_latest_finalized_mask_once",
    ),
    ("post", "/api/intake/cases"): (
        "test_case_leases::test_initial_intake_commits_case_and_selected_images_together",
    ),
    ("post", "/api/patient-directory/search"): (
        "test_unified_intake::test_intake_search_keeps_same_name_rows_distinct_and_audits_without_identifiers",
    ),
    ("post", "/api/workspace/cases/{study_id}/assign"): (
        "test_case_assignment::test_admin_assign_doctor_in_same_facility",
    ),
    ("post", "/api/workspace/cases/{study_id}/claim"): (
        "test_case_assignment::test_doctor_self_claim_unassigned_case",
    ),
    ("delete", "/api/workspace/cases/{study_id}/lease"): (
        "test_case_leases::test_case_lease_is_exclusive_token_bound_and_releasable",
    ),
}


def read_junit(paths):
    results = {}
    for path in paths:
        for case in ET.parse(path).iter("testcase"):
            name = f'{case.get("classname", "").rsplit(".", 1)[-1]}::{case.get("name")}'
            if case.find("failure") is not None or case.find("error") is not None:
                status = "FAIL"
            elif case.find("skipped") is not None:
                status = "SKIP"
            else:
                status = "PASS"
            results[name] = {"status": status, "junit": str(path.resolve())}
    return results


def build_matrix(browser, pytest_results):
    for row in browser["operations"]:
        cases = PYTEST_CONTRACTS.get((row["method"], row["route"]))
        if not cases:
            continue
        evidence = {name: pytest_results.get(name, {"status": "NOT_RUN"}) for name in cases}
        outcomes = {result["status"] for result in evidence.values()}
        row["pytest"] = evidence
        if "FAIL" in outcomes:
            row["status"] = "FAIL"
        elif outcomes == {"PASS"}:
            row["status"] = "PASS"
    counts = Counter(row["status"] for row in browser["operations"])
    return {"total": len(browser["operations"]), "verified": counts["PASS"],
            "counts": dict(counts), "operations": browser["operations"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("browser", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("junit", type=Path, nargs="+")
    args = parser.parse_args()
    if args.output.resolve().is_relative_to(Path(__file__).resolve().parents[1]):
        parser.error("Write QA evidence outside the repository")
    matrix = build_matrix(json.loads(args.browser.read_text(encoding="utf-8")), read_junit(args.junit))
    args.output.write_text(json.dumps(matrix, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: matrix[key] for key in ("total", "verified", "counts")}))


if __name__ == "__main__":
    main()
