"""Replay a research split through both models and write a reviewable shadow result."""

import argparse
import csv
import hashlib
import json
import time
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

import cv2
import numpy as np

from backend.services.image_service import decode_ultrasound_image
from backend.services.inference_engine import InferenceEngine
from backend.services.preprocessor import UltrasoundPreprocessor
from scripts.build_vinmec_clean_dataset import compute_dhash, compute_phash
from scripts.evaluate_follicle_instances import ROOT, load_engine


def read_split(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8-sig") as stream:
        return list(csv.DictReader(stream))


def validate_independent_ovary_assessment(rows: list[dict]) -> int:
    """Validate independent ovary assessment and PCOM reference dataset intake."""
    if not rows:
        raise ValueError("No independently sourced ovary assessment records have been supplied.")
    required = (
        "patient_id",
        "encounter_id",
        "laterality",
        "source_collection",
        "ultrasound_route",
        "image_path",
        "image_sha256",
        "reference_normal_status",
        "reference_pcom_status",
    )
    validated_keys = set()
    for number, row in enumerate(rows, 2):
        if any(not (row.get(key) or "").strip() for key in required):
            raise ValueError(f"Row {number}: required clinical or reference metadata is missing.")
        if row.get("patient_identity_status") != "VERIFIED":
            raise ValueError(f"Row {number}: patient_identity_status must be VERIFIED.")
        if row.get("laterality") not in {"L", "R"}:
            raise ValueError(f"Row {number}: laterality must be explicit 'L' or 'R'.")
        if not ((row.get("adjudicated_review_ref") or "").strip() or (row.get("reader_1_ref") or "").strip()):
            raise ValueError(f"Row {number}: physician review or consensus reference is required.")
        path = ROOT / (row.get("image_path") or "")
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != row.get("image_sha256"):
            raise ValueError(f"Row {number}: missing or changed image_path.")
        row_key = (row["patient_id"], row["encounter_id"], row["laterality"], row["image_path"])
        if row_key in validated_keys:
            raise ValueError(f"Row {number}: duplicate patient encounter laterality entry.")
        validated_keys.add(row_key)
    return len(validated_keys)


def validate_independent_intake(rows: list[dict]) -> int:
    """Check attestations and files. Verification of identities stays with the source custodian."""
    if not rows:
        raise ValueError("No independently sourced images have been supplied.")
    if "reference_pcom_status" in rows[0] or "reference_normal_status" in rows[0]:
        return validate_independent_ovary_assessment(rows)
    identifiers = set()
    required = ("case_id", "patient_id", "encounter_id", "source_collection", "physician_review_ref")
    for number, row in enumerate(rows, 2):
        if any(not (row.get(key) or "").strip() for key in required):
            raise ValueError(f"Row {number}: required source or review metadata is missing.")
        if row.get("patient_identity_status") != "VERIFIED" or row.get("laterality") not in {"L", "R"}:
            raise ValueError(f"Row {number}: verified patient identity and explicit laterality are required.")
        if row["case_id"] in identifiers:
            raise ValueError(f"Row {number}: duplicate case_id.")
        identifiers.add(row["case_id"])
        for path_key, hash_key in (("image_path", "image_sha256"), ("instance_path", "instance_mask_sha256")):
            path = ROOT / (row.get(path_key) or "")
            if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != row.get(hash_key):
                raise ValueError(f"Row {number}: missing or changed {path_key}.")
        image = decode_ultrasound_image(str(ROOT / row["image_path"]), grayscale=True)
        mask = cv2.imread(str(ROOT / row["instance_path"]), cv2.IMREAD_UNCHANGED)
        if image is None or mask is None or mask.shape != image.shape or mask.dtype not in (np.uint8, np.uint16):
            raise ValueError(f"Row {number}: instance mask does not match source dimensions or label format.")
        if str(np.unique(mask[mask > 0]).size) != (row.get("follicle_count") or "").strip():
            raise ValueError(f"Row {number}: reference count differs from instance IDs.")
    return len(identifiers)


def fingerprint(path: Path) -> tuple:
    raw = path.read_bytes()
    grayscale = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_GRAYSCALE)
    if grayscale is None:
        raise ValueError(f"Cannot decode {path}")
    return (
        hashlib.sha256(raw).hexdigest(),
        hashlib.sha256(str(grayscale.shape).encode() + grayscale.tobytes()).hexdigest(),
        compute_phash(grayscale),
        compute_dhash(grayscale),
    )


def audit_split(test: list[dict], development: list[dict]) -> dict:
    references = [fingerprint(ROOT / row["image_path"]) for row in test]
    patient_ids = {row["patient_id"].strip() for row in test if (row.get("patient_id") or "").strip()}
    byte_matches, pixel_matches, near_matches, patient_matches = set(), set(), set(), set()
    unavailable, missing_patient_ids = 0, 0
    for row in development:
        path = ROOT / row["image_path"]
        available = path.is_file()
        if available:
            file_hash, pixels, phash, dhash = fingerprint(path)
        else:
            unavailable += 1
            file_hash = row.get("image_sha256")
        patient = (row.get("patient_id") or "").strip()
        missing_patient_ids += not patient
        if patient in patient_ids:
            patient_matches.add(patient)
        for index, (ref_hash, ref_pixels, ref_phash, ref_dhash) in enumerate(references):
            if file_hash == ref_hash:
                byte_matches.add(index)
            if not available:
                continue
            if pixels == ref_pixels:
                pixel_matches.add(index)
            elif np.count_nonzero(phash != ref_phash) <= 2 and np.count_nonzero(dhash != ref_dhash) <= 2:
                near_matches.add(index)
    return {
        "development_rows": len(development),
        "unavailable_development_images": unavailable,
        "development_rows_without_patient_id": missing_patient_ids,
        "test_rows_without_patient_id": sum(not (row.get("patient_id") or "").strip() for row in test),
        "test_images_with_byte_match": len(byte_matches),
        "test_images_with_decoded_pixel_match": len(pixel_matches),
        "test_images_with_perceptual_match_candidates": len(near_matches),
        "shared_patient_ids": len(patient_matches),
    }


def has_disjoint_manifest_ids(audits: list[dict]) -> bool:
    """Check the supplied manifests, whose patient identities need source verification."""
    blockers = (
        "unavailable_development_images",
        "development_rows_without_patient_id",
        "test_rows_without_patient_id",
        "test_images_with_byte_match",
        "test_images_with_decoded_pixel_match",
        "test_images_with_perceptual_match_candidates",
        "shared_patient_ids",
    )
    return bool(audits) and all(
        audit["development_rows"] > 0 and all(audit[field] == 0 for field in blockers) for audit in audits
    )


def verify_saved_masks(path: Path, lock_path: Path | None = None) -> int:
    with ZipFile(path) as archive:
        report = json.loads(archive.read("shadow.json"))
    locked_rows = None
    if lock_path:
        lock = json.loads(lock_path.read_text(encoding="utf-8"))
        for role, model in lock["model_selection"].items():
            manifest_digest = hashlib.sha256((ROOT / model["path"]).read_bytes()).hexdigest()
            if model["manifest_sha256"] != manifest_digest or model["checkpoint_sha256"] != report["models"][role]:
                raise ValueError(f"Model selection differs from regression lock: {role}")
        split = ROOT / lock["split_csv"]
        if hashlib.sha256(split.read_bytes()).hexdigest() != lock["split_sha256"]:
            raise ValueError("Research split differs from regression lock")
        locked_rows = {row["case_id"]: row for row in lock["rows"]}
        if len(report["rows"]) != len(locked_rows) or {row["case_id"] for row in report["rows"]} != locked_rows.keys():
            raise ValueError("Saved cohort differs from regression lock")
        for row in read_split(split):
            expected = locked_rows[row["case_id"]]
            for column, key in (("image_path", "image_sha256"), ("instance_path", "instance_mask_sha256")):
                if hashlib.sha256((ROOT / row[column]).read_bytes()).hexdigest() != expected[key]:
                    raise ValueError(f"Research input differs from regression lock: {row['case_id']}")
    verified = 0
    for row in report["rows"]:
        for model in ("baseline", "shadow"):
            result = row[model]
            mask = InferenceEngine.rle_to_mask(result["rle"])
            if hashlib.sha256(mask.tobytes()).hexdigest() != result["mask_sha256"]:
                raise ValueError(f"Reloaded mask changed for {row['case_id']}: {model}")
            if locked_rows is not None:
                expected = locked_rows[row["case_id"]][model]
                if any(result[field] != expected[field] for field in ("mask_sha256", "candidate_regions")):
                    raise ValueError(f"Result differs from regression lock: {row['case_id']} {model}")
            verified += 1
    return verified


def replay(rows: list[dict], baseline_manifest: Path, shadow_manifest: Path, output: Path) -> dict:
    if not rows:
        raise ValueError("A research split with labelled images is required.")
    if output.exists():
        raise FileExistsError(output)
    selection = json.loads(shadow_manifest.read_text(encoding="utf-8"))
    if selection.get("task") != "follicle_semantic_segmentation" or selection.get("research_use_only") is not True:
        raise ValueError("Shadow requires a research follicle-segmentation manifest.")
    engines = {"baseline": load_engine(baseline_manifest), "shadow": load_engine(shadow_manifest)}
    preprocessor = UltrasoundPreprocessor()
    report = {
        "purpose": "OFFLINE_RESEARCH_SHADOW",
        "clinically_validated": False,
        "models": {key: engine.model_checksum for key, engine in engines.items()},
        "rows": [],
    }
    for index, row in enumerate(rows):
        image = decode_ultrasound_image(str(ROOT / row["image_path"]), grayscale=True)
        reference = cv2.imread(str(ROOT / row["instance_path"]), cv2.IMREAD_UNCHANGED)
        if image is None or reference is None or reference.shape != image.shape:
            raise ValueError(f"Missing or mismatched research reference for {row['case_id']}")
        tensor, gray, transform, _ = preprocessor.preprocess_for_inference(image)
        results, masks = {}, {}
        keys = ("baseline", "shadow") if index % 2 == 0 else ("shadow", "baseline")
        for key in keys:
            engine = engines[key]
            start = time.perf_counter()
            prediction = engine.run_inference(tensor, gray, scale=transform["scale"], use_gradient_watershed=True)
            elapsed = (time.perf_counter() - start) * 1000
            rle = prediction["rle_mask"]
            mask = engine.rle_to_mask(rle)
            masks[key] = preprocessor.inverse_letterbox_mask(mask, transform) > 0
            results[key] = {
                "elapsed_ms": elapsed,
                "device": str(engine.device),
                "candidate_regions": prediction["measurements"]["follicles"]["count"],
                "rle": rle,
                "mask_sha256": hashlib.sha256(mask.tobytes()).hexdigest(),
            }
        union = np.count_nonzero(masks["baseline"] | masks["shadow"])
        report["rows"].append({
            "case_id": row["case_id"],
            "reference_count": int(np.unique(reference[reference > 0]).size),
            "source_transform": transform,
            "mask_iou_between_models": np.count_nonzero(masks["baseline"] & masks["shadow"]) / union if union else 1.0,
            **results,
        })
    with ZipFile(output, "x", ZIP_DEFLATED) as archive:
        archive.writestr("shadow.json", json.dumps(report, separators=(",", ":")))
    return {
        "output": str(output),
        "images": len(rows),
        "verified_reloaded_masks": verify_saved_masks(output),
        "models": {
            key: {
                "median_ms": float(np.median([row[key]["elapsed_ms"] for row in report["rows"]])),
                "p95_ms": float(np.percentile([row[key]["elapsed_ms"] for row in report["rows"]], 95)),
                "candidate_regions": sum(row[key]["candidate_regions"] for row in report["rows"]),
            }
            for key in engines
        },
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("split_csv", type=Path)
    parser.add_argument("--baseline", type=Path, default=ROOT / "evaluation/selected_model.json")
    parser.add_argument("--shadow", type=Path, default=ROOT / "evaluation/follicle_prototype_20261118.json")
    parser.add_argument("--output", type=Path, help="New research-only ZIP for paired replay")
    parser.add_argument("--audit-against", nargs="+", type=Path, default=[])
    parser.add_argument("--require-disjoint-manifests", action="store_true",
                        help="Reject missing IDs, missing comparison images or overlap before replay")
    parser.add_argument("--validate-independent-intake", action="store_true",
                        help="Check independent-intake attestations, file hashes and instance masks")
    parser.add_argument("--verify-saved", type=Path, help="Verify a previously saved research ZIP")
    parser.add_argument("--regression-lock", type=Path, help="Also verify the saved ZIP against the technical lock")
    args = parser.parse_args()
    rows = read_split(args.split_csv)
    results = {str(path): audit_split(rows, read_split(path)) for path in args.audit_against}
    if args.require_disjoint_manifests and not has_disjoint_manifest_ids(list(results.values())):
        print(json.dumps(results, indent=2))
        parser.exit(2, "The supplied manifests do not establish disjoint patient IDs and clean image comparisons.\n")
    if args.validate_independent_intake:
        try:
            results["independent_intake_rows_validated"] = validate_independent_intake(rows)
        except ValueError as error:
            parser.exit(2, str(error) + "\n")
    if args.output:
        results["paired_replay"] = replay(rows, args.baseline, args.shadow, args.output)
    if args.verify_saved:
        results["verified_reloaded_masks"] = verify_saved_masks(args.verify_saved, args.regression_lock)
    print(json.dumps(results, indent=2))
