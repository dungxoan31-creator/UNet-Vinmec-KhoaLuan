"""Generate structured pseudo-labels & active-learning queue for missing taxonomy tiers.

Strict data hygiene:
- Every generated entry is flagged ``is_pseudo_label=True`` and ``requires_expert_confirmation=True``.
- Never modifies raw ``dataset/`` files and never writes pseudo-labels into official ground truth or test splits.
- Prioritizes high-value / conflicting / uncertain samples for physician review.
"""

from __future__ import annotations

import base64
import csv
import hashlib
import json
import re
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

import cv2
import httpx
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.core.label_taxonomy import LABEL_BY_CODE, resolve_taxonomy_code  # noqa: E402
from backend.core.vinmec_labels import DANH_SACH_LOP_VINMEC_8  # noqa: E402
from backend.services.assessment_suggestion_service import SUGGESTED_ECHO_FEATURES_BY_LABEL  # noqa: E402
from backend.services.auto_assessment_service import _LUAT  # noqa: E402
from backend.services.image_classifier import image_classifier  # noqa: E402
from backend.services.morphology_extractor import MorphologicalFeatureExtractor  # noqa: E402

DEFAULT_OLLAMA_BASE_URL = "http://127.0.0.1:11434"
DEFAULT_VISION_MODEL = "qwen3-vl:2b-instruct"
VISION_PROMPT_VERSION = "vision_multilabel_v1"

# Static B-mode ultrasound images never establish Doppler scores, clinical PCOS syndrome,
# menopausal status, or confirmed histopathology without external clinical data.
FORBIDDEN_STATIC_BMODE_CLAIMS = frozenset(
    {"color_score_1", "color_score_2", "color_score_3", "color_score_4", "whirlpool_sign"}
)

VISION_PIXEL_PROMPT = (
    "You are an expert OB/GYN ultrasound physician and annotation specialist. "
    "Analyze ONLY the actual pixel content of this ultrasound image (never copy placeholder values, never infer patient history).\n"
    "Step 1: Determine if this is an ovarian ultrasound (true/false/'unknown'). If liver, breast, or non-ovarian tissue, set is_ovarian_ultrasound=false and primary_label_candidate='non_ovarian_image'.\n"
    "Step 2: Choose 1 to 4 actually visible observed_features from: "
    "anechoic, hypoechoic, hyperechoic, mixed_echogenicity, ground_glass_echoes, reticular_pattern, retractile_clot, "
    "acoustic_shadowing, posterior_acoustic_enhancement, smooth_wall, thin_smooth_wall, thick_wall, irregular_wall, "
    "septation, irregular_septation, solid_component, papillary_projection, calcification, peripheral_follicles, scattered_follicles.\n"
    "Step 3: Choose the single best primary_label_candidate from: "
    "simple_cyst, chocolate_cyst, serous_cystadenoma, mucinous_cystadenoma, teratoma, theca_cell_tumor, "
    "suspected_ovarian_malignancy, hemorrhagic_cyst, polycystic_ovarian_morphology, multiple_follicles, "
    "normal_ovarian_morphology, non_ovarian_image, indeterminate_pathology.\n"
    "Step 4: Choose ovarian_morphology (normal_ovarian_morphology, multiple_follicles, polycystic_ovarian_morphology, ovarian_lesion, indeterminate_morphology) "
    "and lesion_morphology (unilocular, bilocular, multilocular, unilocular_solid, bilocular_solid, multilocular_solid, solid, no_focal_lesion, indeterminate_lesion).\n"
    "Rules: never infer menopausal_status, Doppler color score, PCOS syndrome, or histopathology certainty from static B-mode.\n"
    "Output ONLY JSON with keys: is_ovarian_ultrasound, image_quality, ovarian_morphology, lesion_morphology, "
    "observed_features (array), primary_label_candidate, secondary_labels (array), differential_labels (array), "
    "evidence (string describing what is visible), uncertainty ('low'|'medium'|'high'), insufficient_data_fields (array)."
)


def _read_vinmec_list(path: Path) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        fn, cid = s.split()
        out.append({"filename": fn, "class_id": int(cid), "vinmec_label": DANH_SACH_LOP_VINMEC_8[int(cid)]})
    return out


def generate_preannotations(
    max_vinmec_samples: int | None = None,
    max_follicle_samples: int | None = None,
    output_dir: Path | None = None,
) -> dict[str, Any]:
    """Create pseudo-labels across all eligible non-test images, deduplicated by SHA-256."""
    import hashlib

    out_dir = output_dir or (ROOT / "ai_training/splits/preannotations_20261127")
    out_dir.mkdir(parents=True, exist_ok=True)
    extractor = MorphologicalFeatureExtractor()

    vinmec_train = _read_vinmec_list(ROOT / "dataset/metadata/vinmec_2d_train_cls.txt")
    vinmec_val = _read_vinmec_list(ROOT / "dataset/metadata/vinmec_2d_val_cls.txt")
    vinmec_rows = [(r, "vinmec_2d_train") for r in vinmec_train] + [(r, "vinmec_2d_val") for r in vinmec_val]
    if max_vinmec_samples is not None:
        vinmec_rows = vinmec_rows[:max_vinmec_samples]

    seen_hashes: set[str] = set()
    records: list[dict[str, Any]] = []
    active_learning_queue: list[dict[str, Any]] = []

    for row, src_split in vinmec_rows:
        fn = row["filename"]
        img_path = ROOT / "dataset/2d/images" / fn
        mask_path = ROOT / "dataset/2d/masks" / f"{Path(fn).stem}.PNG"
        if not img_path.is_file() or not mask_path.is_file():
            continue
        digest = hashlib.sha256(img_path.read_bytes()).hexdigest()
        if digest in seen_hashes:
            continue
        seen_hashes.add(digest)
        bgr = cv2.imread(str(img_path), cv2.IMREAD_COLOR)
        gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
        mask = cv2.imread(str(mask_path), cv2.IMREAD_GRAYSCALE)
        if gray is None or mask is None:
            continue
        morph = extractor.extract_features(gray, (mask > 0).astype(np.uint8), pixel_spacing_mm=None)
        acoustic = morph.get("acoustic_profile", {})
        meas = morph.get("measurements", {})
        diag = image_classifier.predict(bgr)

        lbl = row["vinmec_label"]
        luat = _LUAT.get(lbl)
        pseudo_iota = luat[1] if luat else None
        pseudo_echo = list(SUGGESTED_ECHO_FEATURES_BY_LABEL.get(lbl, ()))

        # Heuristic acoustic signals strictly flagged as pseudo-label hints for human annotators
        shadow_idx = acoustic.get("posterior_shadow_index")
        rel_echo = acoustic.get("relative_echogenicity_ratio")
        solid_frac = (acoustic.get("internal_solid_components") or {}).get("solid_fraction", 0.0)
        if shadow_idx is not None and shadow_idx < 0.72 and "Bóng cản âm" not in pseudo_echo:
            pseudo_echo.append("Bóng cản âm")

        # Active learning priority: model abstains or disagrees with source VINMEC label
        pred_lbl = diag.get("suggested_label")
        probs = diag.get("probabilities") or {}
        sorted_p = sorted(probs.values(), reverse=True)
        top_prob = sorted_p[0] if sorted_p else 0.0
        margin = (sorted_p[0] - sorted_p[1]) if len(sorted_p) >= 2 else top_prob
        disagrees = pred_lbl is not None and pred_lbl != lbl
        abstained = diag.get("status") == "ABSTAIN"
        priority = 0.0
        reasons: list[str] = []
        if disagrees:
            priority += 2.0
            reasons.append("model_disagrees_with_source_label")
        if abstained:
            priority += 1.5
            reasons.append("model_abstained_low_margin_or_conf")
        if margin < 0.20:
            priority += 0.5
            reasons.append("low_margin_uncertainty")
        if lbl in ("theca_cell_tumor", "simple_cyst", "high_grade_serous_cystadenocarcinoma", "mucinous_cystadenoma"):
            priority += 1.0
            reasons.append("rare_or_critical_class")
        if solid_frac and solid_frac > 0.15 and lbl == "simple_cyst":
            priority += 1.0
            reasons.append("solid_fraction_conflicts_with_simple_cyst")

        rec = {
            "sample_id": Path(fn).stem,
            "image_sha256": digest,
            "source_split": src_split,
            "image_path": str(img_path.relative_to(ROOT)).replace("\\", "/"),
            "mask_path": str(mask_path.relative_to(ROOT)).replace("\\", "/"),
            "ground_truth_vinmec_label": lbl,
            "is_pseudo_label": True,
            "requires_expert_confirmation": True,
            "pseudo_tier4_iota": pseudo_iota,
            "pseudo_tier5_echo_features": pseudo_echo,
            "pixel_cues": {
                "relative_echogenicity_ratio": rel_echo,
                "posterior_shadow_index": shadow_idx,
                "solid_fraction": solid_frac,
                "lesion_count": morph.get("lesion_count"),
                "area_px": meas.get("area_px"),
            },
            "classifier_prediction": pred_lbl,
            "classifier_top_probability": round(float(top_prob), 4),
            "classifier_margin": round(float(margin), 4),
        }
        records.append(rec)
        if reasons:
            active_learning_queue.append(
                {
                    "priority_score": round(priority, 2),
                    "reasons": reasons,
                    "sample_id": rec["sample_id"],
                    "image_sha256": digest,
                    "source_split": src_split,
                    "image_path": rec["image_path"],
                    "ground_truth_vinmec_label": lbl,
                    "classifier_prediction": pred_lbl,
                    "pseudo_tier4_iota": pseudo_iota,
                    "pseudo_tier5_echo_features": pseudo_echo,
                    "is_pseudo_label": True,
                }
            )

    # Also add ALL non-test follicle-slice pre-annotations (train + val)
    follicle_records: list[dict[str, Any]] = []
    for sp_name, csv_rel in (("train", "dataset/processed_pcos_follicles/splits/train.csv"), ("val", "dataset/processed_pcos_follicles/splits/val.csv")):
        follicle_csv = ROOT / csv_rel
        if not follicle_csv.is_file():
            continue
        with follicle_csv.open(newline="", encoding="utf-8") as fh:
            rows = list(csv.DictReader(fh))
        if max_follicle_samples is not None:
            rows = rows[:max_follicle_samples]
        for row in rows:
            inst_path = ROOT / str(row["instance_path"])
            img_p = ROOT / str(row["image_path"])
            if not inst_path.is_file() or not img_p.is_file():
                continue
            digest = hashlib.sha256(img_p.read_bytes()).hexdigest()
            if digest in seen_hashes:
                continue
            seen_hashes.add(digest)
            inst = cv2.imread(str(inst_path), cv2.IMREAD_UNCHANGED)
            if inst is None:
                continue
            ids = [int(v) for v in np.unique(inst) if v > 0]
            areas = [int(np.count_nonzero(inst == i)) for i in ids]
            max_area = max(areas) if areas else 0
            follicle_records.append(
                {
                    "case_id": row["case_id"],
                    "source_split": f"processed_pcos_follicles_{sp_name}",
                    "image_sha256": digest,
                    "image_path": str(row["image_path"]).replace("\\", "/"),
                    "follicle_instance_count": len(ids),
                    "max_follicle_area_px": max_area,
                    "is_pseudo_label": True,
                    "requires_expert_confirmation": True,
                    "pseudo_tier3_morphology": "multiple_follicles" if len(ids) >= 6 else "indeterminate_morphology",
                    "note": "Needs physical mm calibration to distinguish dominant_follicle (>=10-14 mm) and PCOM (>=20 follicles/ovary).",
                }
            )

    # Include the 36 workbook conflict groups in active learning priority queue for expert arbitration
    audit_path = ROOT / "ai_training/splits/dataset_audit_and_quarantine_20261127.json"
    if audit_path.is_file():
        audit = json.loads(audit_path.read_text(encoding="utf-8"))
        wb_q = audit.get("workbook_quarantine", {})
        for c_kind, key in (("appears_abnormal_conflict", "appears_abnormal_conflicts"), ("morphology_visible_conflict", "morphology_visible_conflicts")):
            for item in wb_q.get(key, []):
                active_learning_queue.append(
                    {
                        "priority_score": 4.0,
                        "reasons": [c_kind],
                        "sample_id": f"workbook_conflict_{item['image_sha256'][:12]}",
                        "image_sha256": item["image_sha256"],
                        "source_split": f"workbook_{item.get('split')}",
                        "conflicting_rows": item.get("conflicting_rows"),
                        "is_pseudo_label": False,
                        "requires_expert_confirmation": True,
                    }
                )

    active_learning_queue.sort(key=lambda item: (-item["priority_score"], item["sample_id"]))

    preann_path = out_dir / "pseudo_labels_tier4_tier5_20261127.jsonl"
    with preann_path.open("w", encoding="utf-8") as fh:
        for rec in records:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")

    al_path = out_dir / "active_learning_priority_queue_20261127.jsonl"
    with al_path.open("w", encoding="utf-8") as fh:
        for item in active_learning_queue:
            fh.write(json.dumps(item, ensure_ascii=False) + "\n")

    fol_path = out_dir / "pseudo_labels_follicles_20261127.jsonl"
    with fol_path.open("w", encoding="utf-8") as fh:
        for item in follicle_records:
            fh.write(json.dumps(item, ensure_ascii=False) + "\n")

    summary = {
        "is_pseudo_label": True,
        "excluded_from_ground_truth_and_test": True,
        "vinmec_preannotated_samples": len(records),
        "active_learning_flagged_samples": len(active_learning_queue),
        "follicle_preannotated_samples": len(follicle_records),
        "missing_data_only_labels": [
            "non_ovarian_image",
            "corpus_luteum",
            "extraovarian_structure",
            "bilocular",
            "bilocular_solid",
            "hemorrhagic_cyst",
            "papillary_projection",
            "ascites",
            "peritoneal_nodule",
            "color_score_1",
            "color_score_2",
            "color_score_3",
            "color_score_4",
        ],
        "outputs": {
            "tier4_tier5": str(preann_path.relative_to(ROOT)).replace("\\", "/"),
            "active_learning_queue": str(al_path.relative_to(ROOT)).replace("\\", "/"),
            "follicle_cues": str(fol_path.relative_to(ROOT)).replace("\\", "/"),
        },
    }
    (out_dir / "manifest.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return summary


def _extract_json_object(raw_text: str) -> dict[str, Any]:
    text = (raw_text or "").strip()
    if not text:
        raise ValueError("Empty Vision AI response")
    try:
        parsed = json.loads(text)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass
    match = re.search(r"\{.*\}", text, flags=re.DOTALL)
    if not match:
        raise ValueError("No JSON object found in Vision AI response")
    parsed = json.loads(match.group(0))
    if not isinstance(parsed, dict):
        raise ValueError("Vision AI response JSON is not an object")
    return parsed


def _sanitize_label_list(values: Any, *, hallucination_flags: list[str]) -> list[str]:
    if not isinstance(values, list):
        return []
    cleaned: list[str] = []
    seen: set[str] = set()
    for raw in values:
        if not isinstance(raw, str):
            continue
        norm = raw.strip()
        if not norm:
            continue
        if norm in FORBIDDEN_STATIC_BMODE_CLAIMS:
            hallucination_flags.append(f"forbidden_static_claim:{norm}")
            continue
        resolved = resolve_taxonomy_code(norm)
        if resolved is None:
            hallucination_flags.append(f"unknown_label:{norm}")
            continue
        if resolved not in seen:
            seen.add(resolved)
            cleaned.append(resolved)
    return cleaned


def normalize_vision_ai_output(
    raw_payload: dict[str, Any],
    *,
    image_id: str,
    image_sha256: str,
    model_name: str,
    model_version: str,
    existing_labels: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Normalize raw Vision AI JSON into the canonical Phase-6 pseudo-label record."""
    hallucination_flags: list[str] = []

    raw_primary = raw_payload.get("primary_label_candidate")
    primary: str | None = None
    if isinstance(raw_primary, str) and raw_primary.strip():
        candidate = raw_primary.strip()
        if candidate in FORBIDDEN_STATIC_BMODE_CLAIMS:
            hallucination_flags.append(f"forbidden_static_claim:{candidate}")
        elif candidate == "normal_ovary":
            primary = "normal_ovarian_morphology"
        else:
            primary = resolve_taxonomy_code(candidate)
            if primary is None:
                hallucination_flags.append(f"unknown_primary:{candidate}")

    if raw_payload.get("is_ovarian_ultrasound") is False:
        primary = "non_ovarian_image"

    observed_features = _sanitize_label_list(raw_payload.get("observed_features"), hallucination_flags=hallucination_flags)
    secondary = _sanitize_label_list(raw_payload.get("secondary_labels"), hallucination_flags=hallucination_flags)
    for extra_key in ("image_quality", "ovarian_morphology", "lesion_morphology"):
        val = raw_payload.get(extra_key)
        if isinstance(val, str):
            resolved = resolve_taxonomy_code(val)
            if resolved and resolved != primary and resolved not in secondary and resolved not in observed_features:
                secondary.append(resolved)

    differentials = _sanitize_label_list(raw_payload.get("differential_labels"), hallucination_flags=hallucination_flags)
    existing = dict(existing_labels or {})
    conflicts: list[str] = []
    gt_vinmec = existing.get("vinmec_label")
    if gt_vinmec and primary and primary != gt_vinmec:
        if not (gt_vinmec == "normal_ovary" and primary == "normal_ovarian_morphology"):
            conflicts.append(f"primary({primary})!=vinmec_gt({gt_vinmec})")
    if existing.get("non_ovarian") is True and primary != "non_ovarian_image":
        conflicts.append(f"primary({primary})!=non_ovarian_gt")
    if existing.get("non_ovarian") is False and primary == "non_ovarian_image":
        conflicts.append("false_non_ovarian_on_ovarian_gt")

    uncertainty = str(raw_payload.get("uncertainty") or "unknown").strip().lower()
    if uncertainty not in ("low", "medium", "high"):
        uncertainty = "unknown"

    review_required = bool(conflicts or hallucination_flags or primary is None or uncertainty in ("high", "unknown"))
    return {
        "image_id": image_id,
        "image_sha256": image_sha256,
        "model_name": model_name,
        "model_version": model_version,
        "primary_label_candidate": primary,
        "secondary_labels": secondary,
        "observed_features": observed_features,
        "differential_labels": differentials,
        "evidence": str(raw_payload.get("evidence") or "")[:500] or None,
        "uncertainty": uncertainty,
        "insufficient_data_fields": raw_payload.get("insufficient_data_fields") or ["doppler", "menopausal_status"],
        "existing_labels": existing,
        "label_conflicts": conflicts,
        "hallucination_flags": hallucination_flags,
        "review_required": review_required,
        "label_source": "vision_ai_local",
        "label_type": "pseudo_label",
        "verification_status": "UNVERIFIED_PSEUDO_LABEL",
        "is_pseudo_label": True,
        "requires_expert_confirmation": True,
    }


def read_image_with_vision_ai(
    image_path: Path,
    *,
    model_name: str = DEFAULT_VISION_MODEL,
    base_url: str = DEFAULT_OLLAMA_BASE_URL,
    timeout_seconds: float = 120.0,
    max_retries: int = 3,
    client: httpx.Client | None = None,
) -> tuple[dict[str, Any], float]:
    """Read raw pixels of one ultrasound image via local Ollama VLM (no external network)."""
    if not image_path.is_file():
        raise FileNotFoundError(f"Image not found: {image_path}")
    b64 = base64.b64encode(image_path.read_bytes()).decode("ascii")
    payload = {
        "model": model_name,
        "stream": False,
        "format": "json",
        "options": {"temperature": 0.1, "num_predict": 500},
        "messages": [{"role": "user", "content": VISION_PIXEL_PROMPT, "images": [b64]}],
    }
    own_client = client is None
    http = client or httpx.Client(timeout=timeout_seconds)
    last_exc: Exception | None = None
    try:
        for _attempt in range(max(1, max_retries)):
            t0 = time.perf_counter()
            try:
                resp = http.post(f"{base_url.rstrip('/')}/api/chat", json=payload, timeout=timeout_seconds)
                resp.raise_for_status()
                body = resp.json()
                raw_content = (body.get("message") or {}).get("content") or ""
                parsed = _extract_json_object(raw_content)
                return parsed, time.perf_counter() - t0
            except (httpx.HTTPError, ValueError, json.JSONDecodeError) as exc:
                last_exc = exc
        raise RuntimeError(f"Vision AI failed after {max_retries} attempts for {image_path.name}: {last_exc}")
    finally:
        if own_client:
            http.close()


def run_vision_preannotation_batch(
    samples: list[dict[str, Any]],
    output_jsonl: Path,
    *,
    model_name: str = DEFAULT_VISION_MODEL,
    model_version: str = VISION_PROMPT_VERSION,
    base_url: str = DEFAULT_OLLAMA_BASE_URL,
    batch_size: int = 10,
    max_retries: int = 3,
    client: httpx.Client | None = None,
) -> dict[str, Any]:
    """Run checkpointed, resumable, deduplicated Vision AI pseudo-labeling on non-test images."""
    output_jsonl.parent.mkdir(parents=True, exist_ok=True)
    completed_keys: set[tuple[str, str, str]] = set()
    existing_records: list[dict[str, Any]] = []
    if output_jsonl.is_file():
        for line in output_jsonl.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            rec = json.loads(line)
            existing_records.append(rec)
            completed_keys.add((str(rec.get("image_sha256")), str(rec.get("model_name")), str(rec.get("model_version"))))

    processed_now = 0
    skipped_resume = 0
    skipped_test = 0
    errors: list[dict[str, str]] = []
    latencies: list[float] = []
    seen_session_hashes: set[str] = set()

    with httpx.Client(timeout=120.0) if client is None else _nullcontext(client) as http:
        pending_lines: list[str] = []
        for sample in samples:
            split_name = str(sample.get("split") or "").lower()
            if split_name == "test":
                skipped_test += 1
                continue
            img_path = Path(sample["image_path"])
            digest = sample.get("image_sha256") or hashlib.sha256(img_path.read_bytes()).hexdigest()
            if digest in seen_session_hashes:
                continue
            seen_session_hashes.add(digest)
            key = (digest, model_name, model_version)
            if key in completed_keys:
                skipped_resume += 1
                continue
            try:
                raw_out, elapsed = read_image_with_vision_ai(
                    img_path,
                    model_name=model_name,
                    base_url=base_url,
                    max_retries=max_retries,
                    client=http,
                )
                latencies.append(elapsed)
                rec = normalize_vision_ai_output(
                    raw_out,
                    image_id=str(sample.get("image_id") or img_path.stem),
                    image_sha256=digest,
                    model_name=model_name,
                    model_version=model_version,
                    existing_labels=sample.get("existing_labels"),
                )
                rec["latency_seconds"] = round(elapsed, 3)
                rec["split"] = split_name or "dev"
                pending_lines.append(json.dumps(rec, ensure_ascii=False))
                completed_keys.add(key)
                existing_records.append(rec)
                processed_now += 1
            except Exception as exc:
                errors.append({"image_id": str(sample.get("image_id") or img_path.name), "error": str(exc)})
            if len(pending_lines) >= max(1, batch_size):
                with output_jsonl.open("a", encoding="utf-8") as fh:
                    fh.write("\n".join(pending_lines) + "\n")
                pending_lines.clear()
        if pending_lines:
            with output_jsonl.open("a", encoding="utf-8") as fh:
                fh.write("\n".join(pending_lines) + "\n")

    return {
        "output_jsonl": str(output_jsonl),
        "processed_now": processed_now,
        "skipped_resume": skipped_resume,
        "skipped_locked_test": skipped_test,
        "errors": errors,
        "mean_latency_s": round(sum(latencies) / len(latencies), 3) if latencies else None,
        "records": existing_records,
    }


class _nullcontext:
    def __init__(self, value: Any) -> None:
        self.value = value

    def __enter__(self) -> Any:
        return self.value

    def __exit__(self, *_args: Any) -> bool:
        return False


def evaluate_vision_ai_records(
    records: list[dict[str, Any]],
    *,
    min_macro_f1_for_training: float = 0.65,
) -> dict[str, Any]:
    """Phase 7 validation metrics against reliable dev ground truth (VINMEC / non-ovarian)."""
    y_true: list[str] = []
    y_pred: list[str] = []
    abstained = 0
    hallucinations = 0
    non_ovarian_tp = non_ovarian_fp = non_ovarian_fn = non_ovarian_tn = 0

    for rec in records:
        gt = rec.get("existing_labels") or {}
        if rec.get("hallucination_flags"):
            hallucinations += 1
        pred = rec.get("primary_label_candidate")

        is_non_ov_gt = gt.get("non_ovarian")
        if isinstance(is_non_ov_gt, bool):
            pred_non_ov = pred == "non_ovarian_image"
            if is_non_ov_gt and pred_non_ov:
                non_ovarian_tp += 1
            elif not is_non_ov_gt and pred_non_ov:
                non_ovarian_fp += 1
            elif is_non_ov_gt and not pred_non_ov:
                non_ovarian_fn += 1
            else:
                non_ovarian_tn += 1

        gt_lbl = gt.get("vinmec_label")
        if not gt_lbl:
            continue
        norm_gt = "normal_ovarian_morphology" if gt_lbl == "normal_ovary" else gt_lbl
        if pred is None or pred == "indeterminate_pathology":
            abstained += 1
            pred_lbl = "ABSTAIN"
        else:
            pred_lbl = pred
        y_true.append(norm_gt)
        y_pred.append(pred_lbl)

    labels = sorted(set(y_true))
    per_label: dict[str, dict[str, Any]] = {}
    confusion: dict[str, dict[str, int]] = {t: dict(Counter()) for t in labels}
    for t, p in zip(y_true, y_pred, strict=True):
        confusion[t][p] = confusion[t].get(p, 0) + 1

    correct = sum(1 for t, p in zip(y_true, y_pred, strict=True) if t == p)
    accuracy = round(correct / len(y_true), 4) if y_true else 0.0
    f1s: list[float] = []
    for lbl in labels:
        tp = sum(1 for t, p in zip(y_true, y_pred, strict=True) if t == lbl and p == lbl)
        fp = sum(1 for t, p in zip(y_true, y_pred, strict=True) if t != lbl and p == lbl)
        fn = sum(1 for t, p in zip(y_true, y_pred, strict=True) if t == lbl and p != lbl)
        prec = tp / (tp + fp) if (tp + fp) > 0 else 0.0
        rec_v = tp / (tp + fn) if (tp + fn) > 0 else 0.0
        f1 = (2 * prec * rec_v / (prec + rec_v)) if (prec + rec_v) > 0 else 0.0
        f1s.append(f1)
        per_label[lbl] = {"support": y_true.count(lbl), "precision": round(prec, 4), "recall": round(rec_v, 4), "f1": round(f1, 4)}

    macro_f1 = round(sum(f1s) / len(f1s), 4) if f1s else 0.0
    total_eval = len(records)
    return {
        "total_records": total_eval,
        "vinmec_evaluated": len(y_true),
        "accuracy": accuracy,
        "macro_f1": macro_f1,
        "abstention_rate": round(abstained / len(y_true), 4) if y_true else 0.0,
        "hallucination_rate": round(hallucinations / total_eval, 4) if total_eval else 0.0,
        "miss_rate": round(1.0 - accuracy, 4) if y_true else None,
        "non_ovarian_gate": {"tp": non_ovarian_tp, "fp": non_ovarian_fp, "fn": non_ovarian_fn, "tn": non_ovarian_tn},
        "per_label": per_label,
        "confusion_matrix": confusion,
        "eligible_for_auto_training": bool(macro_f1 >= min_macro_f1_for_training and len(y_true) >= 50),
    }


if __name__ == "__main__":
    print(json.dumps(generate_preannotations(), indent=2, ensure_ascii=False))
