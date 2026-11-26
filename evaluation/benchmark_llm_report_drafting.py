"""Benchmark local Ollama models for the findings/impression paragraph (llm_assessment_service).

Synthetic payloads only (no patient data). Every raw draft is scored by the production validator, so the
metrics are automatic checks, not a clinical reading:
  json_ok             response parsed as {"findings", "diagnostic_impression"}
  first_valid         first draft passed validation + required-findings check
  final_llm           an LLM draft was used (first attempt or the one regeneration)
  unsupported_concept first draft named a diagnosis/feature absent from the evidence
  dropped_finding     first draft omitted a supplied IOTA/feature/size/O-RADS/count/volume
  other rejections    numbers, laterality, units, prohibited wording, ... (by reason)
Usage: .venv/Scripts/python.exe -m evaluation.benchmark_llm_report_drafting --models qwen2.5:1.5b [--limit 60]
"""

from __future__ import annotations

import argparse
import itertools
import json
import random
import statistics
import time
from collections import Counter
from datetime import date
from pathlib import Path

import httpx

from backend.services import llm_assessment_service as svc

IOTA = [None, "Nang đơn thùy dịch trong", "Nang đơn thùy", "Nang nhiều thùy", "Nang đơn thùy có phần đặc",
        "Nang nhiều thùy có phần đặc", "Khối u đặc"]
LABELS = ["simple_cyst", "chocolate_cyst", "teratoma", "serous_cystadenoma", "mucinous_cystadenoma",
          "theca_cell_tumor", "high_grade_serous_cystadenocarcinoma"]
FEATURES = [[], ["Thành mỏng, nhẵn"], ["Bóng cản âm"], ["Có vách", "Phản âm bên trong"], ["Thành không đều"]]


def scenarios(seed: int, limit: int) -> list[dict]:
    rng = random.Random(seed)
    grid = list(itertools.product(IOTA, ["L", "R", None], [None, (32.4, 25.0), (78.0, 52.5)], FEATURES))
    rng.shuffle(grid)
    out = []
    for iota, side, size, feats in grid[:limit]:
        findings = {"iota": iota, "echo_features": feats}
        if size:
            findings.update(d1_mm=size[0], d2_mm=size[1])
        if rng.random() < 0.3:
            findings.update(ovary_dims_mm=[35.0, 24.0, 28.0], ovary_volume_ml=12.3)
        if rng.random() < 0.2 and not size:
            findings.update(follicle_count=8, follicles_2_9mm=6)
        if rng.random() < 0.3 and size:
            findings["region_count"] = 2
        orads = rng.choice([None, None, "O-RADS 2", "O-RADS 4"])
        label = rng.choice(LABELS)
        out.append({"laterality": side, "findings": findings, "orads": orads,
                    "ai_diagnosis": {"status": "PREDICTED", "suggested_label": label}})
    return out


def run_model(model: str, cases: list[dict], timeout: float) -> dict:
    counts, reasons, latencies = Counter(), Counter(), []
    with httpx.Client(timeout=timeout) as client:
        for case in cases:
            sanitized = svc.build_sanitized_llm_payload(
                case["laterality"], None, case["ai_diagnosis"], None, case["orads"], {"menopausal_status": None},
                case["findings"])
            if not svc.generate_template_notes(sanitized):
                continue
            counts["cases"] += 1
            prompt = json.dumps(svc._prompt_payload(sanitized), ensure_ascii=False)
            reason = None
            for attempt in range(svc.ASSESSMENT_LLM_ATTEMPTS):
                note = f"\nBản trước bị loại vì: {reason}. Viết lại, chỉ dùng dữ liệu đầu vào." if reason else ""
                started = time.perf_counter()
                resp = client.post(f"{svc.ASSESSMENT_LLM_BASE_URL}/api/generate", json={
                    "model": model, "system": svc.SYSTEM_PROMPT, "prompt": prompt + note, "stream": False,
                    "format": svc._OUTPUT_SCHEMA, "options": svc._OLLAMA_OPTIONS})
                latencies.append(time.perf_counter() - started)
                try:
                    parsed = json.loads(resp.json().get("response", ""))
                    assert isinstance(parsed, dict) and {"findings", "diagnostic_impression"} <= parsed.keys()
                except Exception:
                    reason = "JSON không hợp lệ"
                    if attempt == 0:
                        reasons["invalid_json"] += 1
                    continue
                if attempt == 0:
                    counts["json_ok"] += 1
                text = svc._join_draft(parsed)
                ok, reason = svc.validate_llm_notes(text, sanitized)
                if ok and text:
                    reason = svc._missing_required(text, sanitized)
                    ok = reason is None
                if attempt == 0 and not ok:
                    key = ("unsupported_concept" if "Unsupported clinical concept" in (reason or "")
                           else "dropped_finding" if "thiếu dữ liệu" in (reason or "") else (reason or "empty").split(":")[0])
                    reasons[key] += 1
                if ok and text:
                    counts["final_llm"] += 1
                    counts["first_valid" if attempt == 0 else "retry_valid"] += 1
                    break
                reason = reason or "bản trống"
    try:
        loaded = next((m for m in httpx.get(f"{svc.ASSESSMENT_LLM_BASE_URL}/api/ps", timeout=3).json().get("models", [])
                       if m.get("name") == model), {})
    except Exception:
        loaded = {}
    n = counts["cases"] or 1
    return {
        "cases": counts["cases"],
        "json_ok_rate": round(counts["json_ok"] / n, 3),
        "first_valid_rate": round(counts["first_valid"] / n, 3),
        "final_llm_rate": round(counts["final_llm"] / n, 3),
        "template_fallback_rate": round(1 - counts["final_llm"] / n, 3),
        "first_draft_rejections": dict(reasons.most_common()),
        "unsupported_concept_rate_first_draft": round(reasons["unsupported_concept"] / n, 3),
        "dropped_finding_rate_first_draft": round(reasons["dropped_finding"] / n, 3),
        "latency_s": {"p50": round(statistics.median(latencies), 2),
                      "p95": round(sorted(latencies)[int(0.95 * (len(latencies) - 1))], 2)} if latencies else None,
        "loaded_size_mb": round(loaded.get("size", 0) / 2**20) or None,
        "loaded_vram_mb": round(loaded.get("size_vram", 0) / 2**20) or None,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--models", nargs="+", default=[svc.ASSESSMENT_LLM_MODEL])
    parser.add_argument("--limit", type=int, default=60)
    parser.add_argument("--seed", type=int, default=29)
    parser.add_argument("--timeout", type=float, default=60.0)
    parser.add_argument("--out", type=Path, default=Path(f"evaluation/llm_report_drafting_benchmark_{date.today():%Y%m%d}.json"))
    args = parser.parse_args()
    cases = scenarios(args.seed, args.limit)
    report = {
        "module": "backend/services/llm_assessment_service.py (findings + diagnostic_impression, concept allowlist)",
        "payloads": f"{args.limit} synthetic payloads (seed {args.seed}): IOTA x laterality x size x echo chips, "
                    "random ovary volume / follicles / O-RADS / class label. No patient data.",
        "options": svc._OLLAMA_OPTIONS,
        "limitations": "Automatic validator metrics only; no clinician reading of accepted drafts. "
                       "A rejected draft falls back to the deterministic template, so it never reaches the form.",
        "models": {model: run_model(model, cases, args.timeout) for model in args.models},
    }
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(report["models"], ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
