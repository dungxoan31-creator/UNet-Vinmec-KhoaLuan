"""Build a duplicate-free split for Tier 1 ``non_ovarian_image`` classification.

Positive class (1 = non_ovarian_image): Zenodo 7272660 liver & Hugging Face BUSI breast B-Mode ultrasound (CC BY 4.0).
Negative class (0 = ovarian_ultrasound): VINMEC 2D + PCOS ovarian ultrasound images.
"""

from __future__ import annotations

import csv
import hashlib
import json
import random
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "ai_training/splits/non_ovarian_image_20261127"


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def build_split(seed: int = 20261127) -> dict[str, Any]:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    liver_root = ROOT / "dataset/external_non_ovarian_liver_ccby4"
    breast_root = ROOT / "dataset/external_non_ovarian_breast_ccby4"
    non_ovarian_sources = [
        (liver_root / "Normal/Normal/image", "zenodo_7272660_liver_normal"),
        (liver_root / "Benign/Benign/image", "zenodo_7272660_liver_benign"),
        (breast_root / "normal", "hf_busi_breast_normal"),
        (breast_root / "benign", "hf_busi_breast_benign"),
        (breast_root / "malignant", "hf_busi_breast_malignant"),
    ]

    records_by_hash: dict[str, dict[str, Any]] = {}

    # Non-ovarian multi-organ B-mode ultrasound (label = 1: Liver + Breast)
    non_ovarian_items: list[tuple[Path, str]] = []
    for d, src_tag in non_ovarian_sources:
        if d.is_dir():
            for p in sorted(d.iterdir()):
                if p.is_file() and p.suffix.lower() in (".jpg", ".jpeg", ".png", ".bmp"):
                    non_ovarian_items.append((p, src_tag))

    rng = random.Random(seed)
    rng.shuffle(non_ovarian_items)
    n_non = len(non_ovarian_items)
    tr_end = round(n_non * 0.70)
    va_end = round(n_non * 0.85)

    split_buckets: dict[str, list[dict[str, Any]]] = defaultdict(list)

    for idx, (p, src) in enumerate(non_ovarian_items):
        digest = _sha256(p)
        if digest in records_by_hash:
            continue
        sp = "train" if idx < tr_end else "val" if idx < va_end else "test"
        rec = {
            "image_path": str(p.relative_to(ROOT)).replace("\\", "/"),
            "non_ovarian_image": 1,
            "source": src,
            "image_sha256": digest,
        }
        records_by_hash[digest] = rec
        split_buckets[sp].append(rec)

    # Ovarian B-mode ultrasound (label = 0) respecting existing train/val/test split boundaries
    for sp, txt in (("train", "vinmec_2d_train_cls.txt"), ("val", "vinmec_2d_val_cls.txt")):
        lines = (ROOT / "dataset/metadata" / txt).read_text(encoding="utf-8-sig").splitlines()
        limit = 450 if sp == "train" else 90
        added = 0
        for line in lines:
            if not line.strip() or added >= limit:
                continue
            fn, _ = line.split()
            p = ROOT / "dataset/2d/images" / fn
            if not p.is_file():
                continue
            digest = _sha256(p)
            if digest in records_by_hash:
                continue
            rec = {
                "image_path": str(p.relative_to(ROOT)).replace("\\", "/"),
                "non_ovarian_image": 0,
                "source": "vinmec_2d_ovary",
                "image_sha256": digest,
            }
            records_by_hash[digest] = rec
            split_buckets[sp].append(rec)
            added += 1

    # Add ovarian PCOS images across train/val/test (including test negative controls)
    for sp, csv_name, limit in (
        ("train", "train.csv", 320),
        ("val", "val.csv", 75),
        ("test", "test.csv", 165),
    ):
        csv_path = ROOT / "ai_training/splits/pcos_classification_verified_20261118" / csv_name
        if not csv_path.is_file():
            continue
        with csv_path.open(newline="", encoding="utf-8") as fh:
            rows = list(csv.DictReader(fh))
        rng.shuffle(rows)
        added = 0
        for row in rows:
            if added >= limit:
                break
            p = ROOT / str(row["image_path"])
            if not p.is_file():
                continue
            digest = _sha256(p)
            if digest in records_by_hash:
                continue
            rec = {
                "image_path": str(p.relative_to(ROOT)).replace("\\", "/"),
                "non_ovarian_image": 0,
                "source": str(row.get("source") or "pcos_ovary"),
                "image_sha256": digest,
            }
            records_by_hash[digest] = rec
            split_buckets[sp].append(rec)
            added += 1

    fields = ["image_path", "non_ovarian_image", "source", "image_sha256"]
    counts: dict[str, Any] = {}
    for sp in ("train", "val", "test"):
        rows = split_buckets[sp]
        rng.shuffle(rows)
        with (OUT_DIR / f"{sp}.csv").open("w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=fields)
            w.writeheader()
            w.writerows(rows)
        counts[sp] = {
            "total": len(rows),
            "class_counts": dict(Counter(str(r["non_ovarian_image"]) for r in rows)),
            "source_counts": dict(Counter(r["source"] for r in rows)),
        }

    manifest = {
        "task": "tier_1_non_ovarian_image_detection",
        "tasks": {
            "non_ovarian_image": {
                "label_field": "non_ovarian_image",
                "class_names": ["Ovarian Ultrasound", "Non-Ovarian Ultrasound (Liver & Breast CC BY 4.0)"],
                "unknown_value": -1,
            }
        },
        "patient_level_identity_verified": False,
        "split_level": "SHA-256 deduplicated image split preserving existing train/val/test boundaries",
        "splits": counts,
    }
    (OUT_DIR / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest


if __name__ == "__main__":
    print(json.dumps(build_split(), indent=2))
