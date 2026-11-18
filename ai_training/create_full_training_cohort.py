"""
Build a unified full-cohort dataset combining all 5 segmentation sources:
1. Vinmec 2D/3D & Historical Cohort (1,604 train)
2. Kista Ovarium (Ovarian Cyst) Cohort (1,299 train)
3. PCOS Follicles Cohort (396 train)
4. PCOS Semantic (Ovary & Cysts) Cohort (417 train)

Produces a clean, unified split for full-cohort training / overfitting.
"""

from __future__ import annotations

import json
import logging
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pandas as pd

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)

COMMON_COLS = ["case_id", "patient_id", "image_path", "mask_path", "image_sha256", "dataset_source"]

OUT_DIR = ROOT / "ai_training" / "splits" / "full_ovarian_all_sources_20261117"


def load_cohort_split(split_name: str) -> pd.DataFrame:
    dfs: list[pd.DataFrame] = []

    # 1. Vinmec Historical full cohort
    hist_path = ROOT / "ai_training" / "splits" / "full_cohort_overfit_2026-11-08" / f"{split_name}.csv"
    if hist_path.is_file():
        df_hist = pd.read_csv(hist_path)
        df_hist["dataset_source"] = "vinmec_historical"
        if "patient_id" not in df_hist.columns:
            df_hist["patient_id"] = df_hist["case_id"]
        if "image_sha256" not in df_hist.columns:
            df_hist["image_sha256"] = ""
        dfs.append(df_hist[COMMON_COLS])
        logger.info("Loaded %d rows from Historical cohort (%s)", len(df_hist), split_name)

    # 2. Kista Ovarium
    kista_csv_name = (
        "train.csv" if split_name == "train" else ("val.csv" if split_name in ("val", "valid") else "test.csv")
    )
    kista_path = ROOT / "dataset" / "processed_kista_ovarium" / "splits" / kista_csv_name
    if kista_path.is_file():
        df_kista = pd.read_csv(kista_path)
        df_kista["dataset_source"] = "kista_ovarium"
        dfs.append(df_kista[COMMON_COLS])
        logger.info("Loaded %d rows from Kista Ovarium (%s)", len(df_kista), split_name)

    # 3. PCOS Follicles
    pcos_csv_name = (
        "train.csv" if split_name == "train" else ("val.csv" if split_name in ("val", "valid") else "test.csv")
    )
    pcos_path = ROOT / "dataset" / "processed_pcos_follicles" / "splits" / pcos_csv_name
    if pcos_path.is_file():
        df_pcos = pd.read_csv(pcos_path)
        df_pcos["dataset_source"] = "pcos_follicles"
        dfs.append(df_pcos[COMMON_COLS])
        logger.info("Loaded %d rows from PCOS Follicles (%s)", len(df_pcos), split_name)

    # 4. PCOS Semantic
    pcos_sem_csv_name = (
        "train.csv" if split_name == "train" else ("val.csv" if split_name in ("val", "valid") else "test.csv")
    )
    pcos_sem_path = ROOT / "dataset" / "processed_pcos_semantic" / "splits" / pcos_sem_csv_name
    if pcos_sem_path.is_file():
        df_sem = pd.read_csv(pcos_sem_path)
        df_sem["dataset_source"] = "pcos_semantic"
        dfs.append(df_sem[COMMON_COLS])
        logger.info("Loaded %d rows from PCOS Semantic (%s)", len(df_sem), split_name)

    combined = pd.concat(dfs, ignore_index=True)
    return combined


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    train_df = load_cohort_split("train")
    val_df = load_cohort_split("val")

    # Drop duplicate image hashes or image_path within each split
    train_df = train_df.drop_duplicates(subset=["image_path"]).reset_index(drop=True)
    val_df = val_df.drop_duplicates(subset=["image_path"]).reset_index(drop=True)

    train_csv = OUT_DIR / "train.csv"
    val_csv = OUT_DIR / "val.csv"

    train_df.to_csv(train_csv, index=False)
    val_df.to_csv(val_csv, index=False)

    manifest = {
        "title": "Full Ovarian Ultrasound All-Sources Cohort Rebuild",
        "description": "Unified cohort covering Vinmec 2D/3D tumors, Kista Ovarium cysts, PCOS Follicles, and PCOS Semantic masks.",
        "date": "2026-11-17",
        "train_count": len(train_df),
        "val_count": len(val_df),
        "breakdown": {
            "train": train_df["dataset_source"].value_counts().to_dict(),
            "val": val_df["dataset_source"].value_counts().to_dict(),
        },
    }

    manifest_file = OUT_DIR / "manifest.json"
    with open(manifest_file, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)

    logger.info("Created unified full cohort at %s", OUT_DIR)
    logger.info("Train breakdown: %s", manifest["breakdown"]["train"])
    logger.info("Val breakdown: %s", manifest["breakdown"]["val"])


if __name__ == "__main__":
    main()
