#!/usr/bin/env python3
"""
CLI Tool for Importing & Standardizing External Follicle Ultrasound Datasets.
Usage:
  1. Roboflow COCO import:
     python scripts/import_follicle_dataset.py --source-type coco \\
         --coco-json path/to/_annotations.coco.json \\
         --images-dir path/to/images \\
         --output-dir data/external/follicles_roboflow \\
         --dataset-key roboflow_follicles_ranaudio

  2. FUID directory import:
     python scripts/import_follicle_dataset.py --source-type fuid \\
         --fuid-dir path/to/FUID_cases \\
         --output-dir data/external/fuid_xiangya \\
         --stride 2
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

# Add project root to sys.path
PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from ai_training.follicle_dataset_importer import (
    create_patient_aware_splits,
    import_coco_follicle_dataset,
    import_fuid_folder,
)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Standardize external ovarian follicle ultrasound datasets into paired Semantic/Instance masks."
    )
    parser.add_argument(
        "--source-type",
        choices=["coco", "fuid"],
        required=True,
        help="Type of dataset source: 'coco' (Roboflow instance segmentation) or 'fuid' (Xiangya image+mask pairs).",
    )
    parser.add_argument("--coco-json", type=str, help="Path to COCO annotations JSON file.")
    parser.add_argument("--images-dir", type=str, help="Path to images directory (for COCO).")
    parser.add_argument("--fuid-dir", type=str, help="Root directory of FUID cases.")
    parser.add_argument("--output-dir", type=str, required=True, help="Destination directory for processed dataset.")
    parser.add_argument(
        "--dataset-key",
        type=str,
        default="roboflow_follicles",
        help="Dataset identifier key registered in external_dataset_adapters.py",
    )
    parser.add_argument(
        "--min-area-px",
        type=int,
        default=12,
        help="Minimum pixel area for a valid follicle polygon (default: 12 px).",
    )
    parser.add_argument(
        "--stride",
        type=int,
        default=1,
        help="Frame sampling stride for video-based datasets like FUID (default: 1).",
    )
    parser.add_argument("--train-ratio", type=float, default=0.7, help="Ratio for training split.")
    parser.add_argument("--val-ratio", type=float, default=0.15, help="Ratio for validation split.")
    parser.add_argument("--test-ratio", type=float, default=0.15, help="Ratio for test split.")
    parser.add_argument("--seed", type=int, default=42, help="Random seed for source-group/image-level split.")

    args = parser.parse_args()

    out_dir = Path(args.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    print(f"[*] Starting dataset ingestion: source_type={args.source_type}, target={out_dir}")

    if args.source_type == "coco":
        if not args.coco_json or not args.images_dir:
            print("[!] Error: --coco-json and --images-dir are required for COCO ingestion.", file=sys.stderr)
            return 1
        records = import_coco_follicle_dataset(
            coco_json_path=args.coco_json,
            images_dir=args.images_dir,
            output_dir=out_dir,
            dataset_key=args.dataset_key,
            min_area_px=args.min_area_px,
        )
    elif args.source_type == "fuid":
        if not args.fuid_dir:
            print("[!] Error: --fuid-dir is required for FUID ingestion.", file=sys.stderr)
            return 1
        records = import_fuid_folder(
            fuid_root_dir=args.fuid_dir,
            output_dir=out_dir,
            stride=args.stride,
            dataset_key=args.dataset_key,
        )
    else:
        print(f"[!] Unknown source type: {args.source_type}", file=sys.stderr)
        return 1

    print(f"[+] Successfully processed {len(records)} ultrasound images.")
    if not records:
        print("[!] Warning: No valid images found or processed.", file=sys.stderr)
        return 0

    splits_dir = out_dir / "splits"
    print(f"[*] Generating source-group/image-level splits at: {splits_dir}")
    split_files = create_patient_aware_splits(
        records=records,
        output_split_dir=splits_dir,
        train_ratio=args.train_ratio,
        val_ratio=args.val_ratio,
        test_ratio=args.test_ratio,
        seed=args.seed,
    )

    print("[+] Source-group/image-level splits generated successfully:")
    for split_k, split_p in split_files.items():
        print(f"    - {split_k}: {split_p}")

    print("\n[✓] Ingestion complete. Data is ready for U-Net++ training & evaluation.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
