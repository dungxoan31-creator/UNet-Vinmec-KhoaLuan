"""Reproducible audit, COCO category verification, and conflict quarantine manifest.

Preserves all original files under ``dataset/`` unchanged and writes derived
audit/quarantine manifests under ``ai_training/splits/`` for review & training.
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parents[1]


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def audit_coco_ovary_categories(coco_root: Path) -> dict[str, Any]:
    """Verify COCO category IDs 0 vs 2 ('ovary') across train/valid/test without modifying raw JSON."""
    splits: dict[str, Any] = {}
    for split in ("train", "valid", "test"):
        ann_path = coco_root / split / "_annotations.coco.json"
        if not ann_path.is_file():
            continue
        data = json.loads(ann_path.read_text(encoding="utf-8"))
        cats = data.get("categories", [])
        ann_counts = Counter(int(ann["category_id"]) for ann in data.get("annotations", []))
        ovary_ids = [int(c["id"]) for c in cats if str(c.get("name", "")).strip().casefold() == "ovary"]
        active_ovary_ids = [cid for cid in ovary_ids if ann_counts.get(cid, 0) > 0]
        splits[split] = {
            "images": len(data.get("images", [])),
            "categories": cats,
            "annotation_counts_by_category_id": {str(k): int(v) for k, v in sorted(ann_counts.items())},
            "duplicate_ovary_category_ids": ovary_ids,
            "active_ovary_category_ids": active_ovary_ids,
            "canonical_mapping": {"follicle": 1, "ovary": active_ovary_ids[0] if len(active_ovary_ids) == 1 else None},
            "unused_placeholder_ids": [cid for cid in ovary_ids if ann_counts.get(cid, 0) == 0],
        }
    return {
        "source": str(coco_root.relative_to(ROOT)).replace("\\", "/"),
        "finding": "Category ID 0 (supercategory='none') has 0 annotations in every split; ID 2 holds all ovary polygons.",
        "splits": splits,
    }


def audit_workbook_conflicts(source_dir: Path, manifest_path: Path) -> dict[str, Any]:
    """Extract all duplicate-image label conflicts from class_label.xlsx and verify manifest isolation."""
    wb_path = source_dir / "class_label.xlsx"
    images_dir = source_dir / "images"
    images_by_name = {p.name.casefold(): p for p in images_dir.iterdir() if p.is_file()}

    wb = load_workbook(wb_path, read_only=True, data_only=True)
    ws = wb.active
    it = ws.iter_rows(values_only=True)
    headers = [str(v or "").strip() for v in next(it, ())]
    by_hash: dict[str, list[dict[str, Any]]] = defaultdict(list)
    unmatched_rows: list[dict[str, Any]] = []

    for row_idx, row in enumerate(it, start=2):
        raw_name = str(row[0] if len(row) > 0 else "").strip()
        p = images_by_name.get(Path(raw_name).name.casefold()) if raw_name and raw_name.lower() != "nan" else None
        if p is None:
            unmatched_rows.append({"excel_row": row_idx, "raw_values": [str(v) for v in row]})
            continue
        digest = _sha256_file(p)
        by_hash[digest].append(
            {
                "excel_row": row_idx,
                "filename": p.name,
                "appears_abnormal": str(row[1] if len(row) > 1 else "").strip(),
                "morphology_visible": str(row[2] if len(row) > 2 else "").strip(),
            }
        )
    wb.close()

    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.is_file() else {}
    group_by_hash = {g["image_sha256"]: g for g in manifest.get("image_groups", [])}

    quarantine_appears_abnormal: list[dict[str, Any]] = []
    quarantine_morphology_visible: list[dict[str, Any]] = []
    for digest, rows in by_hash.items():
        abn_vals = {r["appears_abnormal"] for r in rows}
        mor_vals = {r["morphology_visible"] for r in rows}
        mg = group_by_hash.get(digest, {})
        if len(abn_vals) > 1:
            quarantine_appears_abnormal.append(
                {
                    "image_sha256": digest,
                    "split": mg.get("split"),
                    "manifest_appears_abnormal": mg.get("appears_abnormal"),
                    "conflicting_rows": rows,
                }
            )
        if len(mor_vals) > 1:
            quarantine_morphology_visible.append(
                {
                    "image_sha256": digest,
                    "split": mg.get("split"),
                    "manifest_morphology_visible": mg.get("morphology_visible"),
                    "conflicting_rows": rows,
                }
            )

    all_abn_masked = all(item.get("manifest_appears_abnormal") == -1 for item in quarantine_appears_abnormal)
    all_mor_masked = all(item.get("manifest_morphology_visible") == -1 for item in quarantine_morphology_visible)

    return {
        "source_workbook": str(wb_path.relative_to(ROOT)).replace("\\", "/"),
        "headers": headers,
        "unique_image_hashes": len(by_hash),
        "unmatched_rows": unmatched_rows,
        "appears_abnormal_conflict_count": len(quarantine_appears_abnormal),
        "morphology_visible_conflict_count": len(quarantine_morphology_visible),
        "all_conflicts_masked_as_unknown_in_manifest": all_abn_masked and all_mor_masked,
        "appears_abnormal_conflicts": quarantine_appears_abnormal,
        "morphology_visible_conflicts": quarantine_morphology_visible,
    }


def run_audit(output_path: Path | None = None) -> dict[str, Any]:
    coco_report = audit_coco_ovary_categories(ROOT / "dataset/pcos-over-segmentasyon.v4i.coco-segmentation")
    workbook_report = audit_workbook_conflicts(
        ROOT / "dataset/updated train dataset",
        ROOT / "ai_training/splits/workbook_multitask_20261118/manifest.json",
    )
    report = {
        "generated_by": "ai_training/audit_and_normalize_datasets.py",
        "raw_dataset_preserved": True,
        "coco_ovary_audit": coco_report,
        "workbook_quarantine": workbook_report,
    }
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return report


if __name__ == "__main__":
    out = ROOT / "ai_training/splits/dataset_audit_and_quarantine_20261127.json"
    res = run_audit(out)
    print(
        json.dumps(
            {
                "output": str(out.relative_to(ROOT)),
                "coco_splits": list(res["coco_ovary_audit"]["splits"]),
                "abn_conflicts": res["workbook_quarantine"]["appears_abnormal_conflict_count"],
                "mor_conflicts": res["workbook_quarantine"]["morphology_visible_conflict_count"],
                "masked_ok": res["workbook_quarantine"]["all_conflicts_masked_as_unknown_in_manifest"],
            },
            indent=2,
        )
    )
