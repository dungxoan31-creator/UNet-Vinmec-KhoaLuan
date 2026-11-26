"""Before/after for lesion calipers: minAreaRect box sides (old) vs feret_calipers (new).

Reference D1 = exact maximum distance between any two boundary pixels (brute force); reference
D2 = longest chord of the mask perpendicular to the reference D1 (dense line sampling).
Shapes: every follicle instance in the benchmark val split + rotated synthetic ellipses with
analytic axes.  Also reports how often caliper endpoints fall outside the mask.
Writes evaluation/caliper_feret_benchmark.json.
"""

import json
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "evaluation/follicle_optimization"))
from fo_lib import load_split  # pyright: ignore[reportMissingImports]  # noqa: E402

from backend.core.image_utils import feret_calipers  # noqa: E402


def old_calipers(cnt):
    rect = cv2.minAreaRect(cnt)
    w, h = rect[1]
    p = cv2.boxPoints(rect)
    mids = [(p[0] + p[1]) / 2, (p[2] + p[3]) / 2, (p[1] + p[2]) / 2, (p[3] + p[0]) / 2]
    return max(w, h), min(w, h), [m.tolist() for m in mids]


def outside(mask, pts):
    h, w = mask.shape
    return any(not (0 <= round(x) < w and 0 <= round(y) < h) or mask[round(y), round(x)] == 0 for x, y in pts)


def main() -> None:
    shapes = []
    for c in load_split("val"):
        for i in np.unique(c["gt"]):
            if i:
                shapes.append(("follicle", (c["gt"] == i).astype(np.uint8), None))
    rng = np.random.default_rng(0)
    for _ in range(200):
        a, b = sorted(rng.uniform(10, 120, 2))[::-1]
        m = np.zeros((300, 300), np.uint8)
        cv2.ellipse(m, (150, 150), (int(a), int(b)), float(rng.uniform(0, 180)), 0, 360, 1, -1)
        shapes.append(("ellipse", m, (2 * int(a), 2 * int(b))))
    rows = {"follicle": [], "ellipse": []}
    for kind, m, axes in shapes:
        cnts, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        cnt = max(cnts, key=cv2.contourArea)
        if cv2.contourArea(cnt) < 12:
            continue
        b = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)[0]
        bp = max(b, key=len).reshape(-1, 2).astype(float)
        ref_d1 = float(np.linalg.norm(bp[:, None] - bp[None], axis=-1).max()) if axes is None else axes[0]
        n1, n2, d1p, d2p = feret_calipers(cnt)
        o1, o2, omids = old_calipers(cnt)
        rows[kind].append({"ref_d1": ref_d1, "new_d1": n1, "old_d1": o1, "ref_d2": axes[1] if axes else None,
                           "new_d2": n2, "old_d2": o2, "new_out": outside(m, d1p + d2p), "old_out": outside(m, omids)})
    out = {}
    for kind, r in rows.items():
        e_new = np.array([x["new_d1"] - x["ref_d1"] for x in r])
        e_old = np.array([x["old_d1"] - x["ref_d1"] for x in r])
        rel = np.array([x["ref_d1"] for x in r])
        out[kind] = {"n": len(r), "d1_mae_px_old": round(float(np.abs(e_old).mean()), 3),
                     "d1_mae_px_new": round(float(np.abs(e_new).mean()), 3),
                     "d1_max_rel_underestimate_old_pct": round(float((-e_old / rel).max() * 100), 2),
                     "d1_max_rel_underestimate_new_pct": round(float((-e_new / rel).max() * 100), 2),
                     "endpoints_outside_rate_old": round(float(np.mean([x["old_out"] for x in r])), 3),
                     "endpoints_outside_rate_new": round(float(np.mean([x["new_out"] for x in r])), 3)}
        if kind == "ellipse":
            out[kind]["d2_mae_px_old"] = round(float(np.mean([abs(x["old_d2"] - x["ref_d2"]) for x in r])), 3)
            out[kind]["d2_mae_px_new"] = round(float(np.mean([abs(x["new_d2"] - x["ref_d2"]) for x in r])), 3)
    (ROOT / "evaluation/caliper_feret_benchmark.json").write_text(json.dumps(out, indent=1))
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
