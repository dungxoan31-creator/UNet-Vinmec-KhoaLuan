"""Exercise the production draft service with synthetic observations and a local Ollama."""

import argparse
import json
import math
import sys
from time import perf_counter
from urllib.parse import urlsplit

import httpx

from backend.services import llm_assessment_service as service


def _scenarios():
    calibrated = {"calibrated": True, "max_diameter_mm": 35.0, "ortho_diameter_mm": 25.0}
    morphology = "Nang đơn thùy dịch trong"
    full = ("L", calibrated, morphology, "O-RADS 2", {"follicle_count": 4})
    return {
        "complete": [full],
        "missing_measurements": [("L", None, morphology, "O-RADS 2", None)],
        "uncalibrated": [("L", {"calibrated": False, "max_diameter_px": 42}, morphology, "O-RADS 2", None)],
        "missing_morphology": [("L", calibrated, None, "O-RADS 2", None)],
        "missing_orads": [("L", calibrated, morphology, None, None)],
        "bilateral": [("L", calibrated, morphology, "O-RADS 2", None),
                      ("R", {**calibrated, "max_diameter_mm": 48.0}, morphology, "O-RADS 3", None)],
        "revised": [full, ("L", {**calibrated, "max_diameter_mm": 49.0}, morphology, "O-RADS 3", {"follicle_count": 7})],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--benchmark", action="store_true", help="Measure two independent rounds of the complete-draft scenario.")
    args = parser.parse_args()
    if args.benchmark:
        first, first_status = _run_scenarios({"complete": _scenarios()["complete"]}, samples=30, warmup=3)
        second, second_status = _run_scenarios({"complete": _scenarios()["complete"]}, samples=30, warmup=3)
        print(json.dumps({"rounds": [first, second]}))
        return 1 if 1 in (first_status, second_status) else max(first_status, second_status)

    result, status = _run_scenarios(_scenarios(), samples=5)
    print(json.dumps(result))
    return status


def _run_scenarios(scenarios, *, samples, warmup=0):
    endpoint = service.ASSESSMENT_LLM_BASE_URL
    if urlsplit(endpoint).hostname not in {"127.0.0.1", "localhost", "::1"}:
        return {"reason": "Acceptance requires a local Ollama"}, 2

    replies = []

    def capture(response):
        if response.url.path == "/api/generate":
            response.read()
            replies.append(response)

    with httpx.Client(trust_env=False, event_hooks={"response": [capture]}) as client:
        try:
            version = client.get(endpoint + "/api/version", timeout=4).raise_for_status().json()["version"]
        except (httpx.HTTPError, KeyError, ValueError):
            return {"reason": "Could not identify a running local Ollama"}, 2
        report = {}
        for name, examples in scenarios.items():
            rates = {"valid_format": 0, "unsupported": 0, "missing": 0, "fallback": 0, "invalid_result": 0,
                     "requests": 0, "transport_failures": 0}
            latencies = []
            for sample in range(samples + warmup):
                for side, measures, morphology, orads, findings in examples:
                    params = (side, measures, None, morphology, orads)
                    source = service.build_sanitized_llm_payload(*params, findings=findings)
                    replies.clear()
                    started = perf_counter()
                    text, status = service.draft_clinical_notes(*params, findings=findings, client=client)
                    if sample >= warmup:
                        latencies.append((perf_counter() - started) * 1_000)
                    rates["fallback"] += status != "suggested"
                    rates["transport_failures"] += not replies
                    valid, _ = service.validate_llm_notes(text, source)
                    rates["invalid_result"] += not text or not valid or bool(service._missing_required(text, source))
                    for response in replies:
                        rates["requests"] += 1
                        try:
                            response.raise_for_status()
                            data = json.loads(response.json()["response"])
                            if not isinstance(data, dict) or set(data) != {"findings", "diagnostic_impression"}:
                                continue
                            if not all(isinstance(value, str) for value in data.values()):
                                continue
                        except (httpx.HTTPError, KeyError, TypeError, ValueError):
                            continue
                        rates["valid_format"] += 1
                        draft = service._join_draft(data)
                        grounded, _ = service.validate_llm_notes(draft, source)
                        rates["unsupported"] += not grounded
                        rates["missing"] += not draft or bool(service._missing_required(draft, source))
            ordered = sorted(latencies)
            report[name] = {
                **rates, "samples": len(ordered), "warmup": warmup * len(examples),
                "samples_ms": [round(value, 2) for value in latencies],
                "p50_ms": round(ordered[math.ceil(.5 * len(ordered)) - 1], 2),
                "p95_ms": round(ordered[math.ceil(.95 * len(ordered)) - 1], 2),
            }
    passed = all(
        row["valid_format"] == row["requests"] >= row["samples"] + row["warmup"] and
        not any(row[key] for key in ("unsupported", "missing", "invalid_result", "fallback", "transport_failures"))
        for row in report.values()
    )
    return {"ollama_version": version, "model": service.ASSESSMENT_LLM_MODEL, "scenarios": report}, 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
