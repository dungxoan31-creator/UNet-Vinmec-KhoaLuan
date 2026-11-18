r"""Run one native model on synthetic input without importing the app or its DB.

Example (PowerShell):
  .\.venv\Scripts\python.exe scripts\verify_research_model.py --model nnunet --device cpu --iterations 3

Prints JSON to stdout. Does not enable model serving or measure accuracy.
"""

import argparse
import json
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import torch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.services.model_service import NNUNetAdapter
from backend.services.nnunet_runtime import DEFAULT_MANIFEST


def verify_nnunet(manifest_path=DEFAULT_MANIFEST, device="cpu", iterations=3):
    if type(iterations) is not int or not 1 <= iterations <= 100:
        raise ValueError("iterations must be an integer in [1, 100]")
    if device not in ("cpu", "cuda"):
        raise ValueError("device must be cpu or cuda")
    if device == "cuda" and not torch.cuda.is_available():
        raise ValueError("CUDA is unavailable; choose cpu explicitly")
    adapter = NNUNetAdapter(device=device, manifest_path=str(manifest_path))
    try:
        if not adapter.tai_trong_so(device=device):
            raise RuntimeError(f"Native nnU-Net load failed: {adapter.last_load_error}")
        yy, xx = np.indices((512, 512))
        gray = ((3 * xx + 5 * yy) % 256).astype(np.uint8)
        tensor = torch.zeros((1, 1, 512, 512))  # Native adapter prepares its own input from gray.

        def forward():
            result = adapter.predict(tensor, gray)
            if device == "cuda":
                torch.cuda.synchronize()
            return result

        if device == "cuda":
            torch.cuda.reset_peak_memory_stats()
        forward()
        samples = []
        result = None
        for _ in range(iterations):
            start = time.perf_counter()
            result = forward()
            samples.append((time.perf_counter() - start) * 1000)
        assert result is not None
        mask = result["mask"]
        if mask.shape != gray.shape or mask.dtype != np.uint8 or not np.isin(mask, [0, 1]).all():
            raise RuntimeError("Native output violates binary mask geometry contract")
        return {
            "status": "TECHNICAL_PASS",
            "timestamp": datetime.now(UTC).isoformat(),
            "model_id": "nnunet",
            "model_version": adapter.model_version,
            "checkpoint_sha256": adapter.checksum,
            "plans_sha256": adapter.research_manifest["plans_sha256"],
            "input_profile": adapter.research_manifest["input_profile"],
            "device": device,
            "input_kind": "SYNTHETIC_GRAYSCALE_PATTERN",
            "input_shape": [1, 1, 512, 512],
            "mask_shape": list(mask.shape),
            "mask_values": np.unique(mask).tolist(),
            "accuracy_evaluated": False,
            "clinical_validation": False,
            "patient_independence_verified": False,
            "serving_eligible": False,
            "warmup_iterations": 1,
            "iterations": iterations,
            "latency_ms": {"median": float(np.median(samples)), "samples": samples},
            "peak_cuda_allocated_bytes": torch.cuda.max_memory_allocated() if device == "cuda" else None,
            "limitations": "Synthetic technical check only; local 512 letterbox profile is not native sliding-window parity or clinical evidence.",
        }
    finally:
        adapter.unload()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", choices=["nnunet"], default="nnunet")
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--device", choices=["cpu", "cuda"], default="cpu")
    parser.add_argument("--iterations", type=int, default=3)
    args = parser.parse_args()
    try:
        result = verify_nnunet(args.manifest, args.device, args.iterations)
    except (ValueError, RuntimeError) as exc:
        print(json.dumps({"status": "TECHNICAL_FAIL", "reason": str(exc)}, ensure_ascii=False))
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
