"""Measure verified segmentation on an allowlisted synthetic fixture."""

import hashlib
import json
import math
from pathlib import Path
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]


def _sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def main() -> int:
    locked = json.loads((ROOT / "scripts/acceptance_contract.json").read_text(encoding="utf-8"))["checkpoints"]
    manifest_path = ROOT / "evaluation/selected_model.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    expected = locked.get(manifest["checkpoint"])
    checkpoint = ROOT / manifest["checkpoint"]
    if not expected or manifest.get("checkpoint_sha256") != expected or not checkpoint.is_file() or _sha256(checkpoint) != expected:
        print("BLOCKED: selected checkpoint does not match the locked manifest")
        return 2

    import numpy as np

    from backend.services.image_service import decode_ultrasound_image
    from backend.services.inference_engine import InferenceEngine
    from backend.services.preprocessor import UltrasoundPreprocessor

    fixture = ROOT / "artifacts/synthetic_fixtures/synthetic_left.png"
    image = decode_ultrasound_image(str(fixture))
    if image is None:
        raise RuntimeError("The synthetic ultrasound fixture could not be decoded")
    engine = InferenceEngine(
        duong_dan_trong_so_mo_hinh=str(checkpoint),
        architecture=manifest["architecture"],
        expected_checkpoint_sha256=expected,
        threshold=manifest["threshold"],
        input_normalization=manifest["input_normalization"],
        horizontal_flip_tta=manifest["horizontal_flip_tta"],
        build_unloaded=False,
    )
    if not engine.la_mo_hinh_san_sang:
        raise RuntimeError("The hash-verified segmentation checkpoint did not load")

    preprocessor = UltrasoundPreprocessor(target_size=(512, 512))
    results = []
    reference = None
    for _ in range(2):
        durations = []
        for sample in range(33):
            start = perf_counter()
            tensor, _, _, _ = preprocessor.preprocess_for_inference(image)
            probabilities = engine.forward_probabilities(tensor)
            mask = engine.post_process_mask(probabilities)
            elapsed_ms = (perf_counter() - start) * 1000
            if mask.shape != (512, 512) or probabilities.shape != mask.shape or not np.isfinite(probabilities).all():
                raise RuntimeError("Invalid segmentation output")
            output_hash = hashlib.sha256(mask.tobytes()).hexdigest()
            reference = reference or output_hash
            if output_hash != reference:
                raise RuntimeError("Segmentation mask changed across identical fixture invocations")
            if sample >= 3:
                durations.append(elapsed_ms)
        ordered = sorted(durations)
        results.append({"samples_ms": durations, "p50_ms": ordered[math.ceil(.5 * len(ordered)) - 1],
                        "p95_ms": ordered[math.ceil(.95 * len(ordered)) - 1]})
    print(json.dumps({
        "checkpoint_sha256": expected, "manifest_sha256": _sha256(manifest_path),
        "fixture_sha256": _sha256(fixture), "mask_sha256": reference,
        "device": str(engine.device), "warmup": 3, "rounds": results,
    }))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
