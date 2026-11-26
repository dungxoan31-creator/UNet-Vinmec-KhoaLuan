"""
Vinmec Ovarian Ultrasound Dataset Adapters & Integration Architecture.
Supported Cohorts:
1. VINMEC (Ovarian Ultrasound: 2D B-mode & Doppler)
2. VINMEC Follicle & PCOS Cohort
3. VINMEC 3D / Multi-modal Ultrasound

Clinical Integrity:
- Does not infer lesion type or O-RADS category from a dataset name or mask alone.
- Preserves zero-leakage isolation across patient cohorts.
"""

import os
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import torch
from torch.utils.data import Dataset

from backend.services.preprocessor import UltrasoundPreprocessor


class ClinicalCategory(StrEnum):
    NORMAL_PHYSIOLOGICAL = "O-RADS 1: Normal / Physiological Follicle / PCOS"
    BENIGN_NEOPLASM = "O-RADS 2-3: Benign Ovarian Neoplasm"
    INDETERMINATE_OR_HIGH_RISK = "O-RADS 4-5: Suspicious / Malignant Neoplasm"
    UNSPECIFIED_LESION = "Unspecified Lesion Mask"


@dataclass(frozen=True)
class ExternalDatasetConfig:
    name: str
    citation_source: str
    modality: str  # e.g., "2D B-Mode", "CEUS", "Multi-Modal"
    has_pixel_masks: bool
    clinical_focus: ClinicalCategory
    default_orads_tier: int | None  # None means no per-sample O-RADS evidence is available


SUPPORTED_EXTERNAL_DATASETS = {
    "vinmec": ExternalDatasetConfig(
        name="VINMEC",
        citation_source="Vinmec Ovarian Ultrasound Dataset; official 2D cohort",
        modality="2D ultrasound (B-mode and color Doppler images)",
        has_pixel_masks=True,
        clinical_focus=ClinicalCategory.UNSPECIFIED_LESION,
        default_orads_tier=None,
    ),
    "mmotu": ExternalDatasetConfig(
        name="VINMEC",
        citation_source="Vinmec Ovarian Ultrasound Dataset; official 2D cohort",
        modality="2D ultrasound (B-mode and color Doppler images)",
        has_pixel_masks=True,
        clinical_focus=ClinicalCategory.UNSPECIFIED_LESION,
        default_orads_tier=None,
    ),
    "ovatus": ExternalDatasetConfig(
        name="VINMEC",
        citation_source="Vinmec Ovarian Ultrasound Dataset",
        modality="2D B-Mode",
        has_pixel_masks=True,
        clinical_focus=ClinicalCategory.UNSPECIFIED_LESION,
        default_orads_tier=None,
    ),
    "shaun_spinelli_otu": ExternalDatasetConfig(
        name="VINMEC",
        citation_source="Vinmec Ovarian Ultrasound Dataset",
        modality="2D B-Mode",
        has_pixel_masks=True,
        clinical_focus=ClinicalCategory.UNSPECIFIED_LESION,
        default_orads_tier=None,
    ),
    "hanan_saadat": ExternalDatasetConfig(
        name="VINMEC",
        citation_source="Vinmec Ovarian Ultrasound Dataset",
        modality="2D B-Mode",
        has_pixel_masks=False,
        clinical_focus=ClinicalCategory.NORMAL_PHYSIOLOGICAL,
        default_orads_tier=None,
    ),
    "pcosgen": ExternalDatasetConfig(
        name="VINMEC",
        citation_source="Vinmec Ovarian Ultrasound Dataset",
        modality="2D B-Mode",
        has_pixel_masks=False,
        clinical_focus=ClinicalCategory.NORMAL_PHYSIOLOGICAL,
        default_orads_tier=None,
    ),
    "fuid_xiangya": ExternalDatasetConfig(
        name="VINMEC",
        citation_source="Vinmec Ovarian Ultrasound Dataset",
        modality="2D B-Mode TVUS",
        has_pixel_masks=True,
        clinical_focus=ClinicalCategory.NORMAL_PHYSIOLOGICAL,
        default_orads_tier=None,
    ),
    "roboflow_follicles_ranaudio": ExternalDatasetConfig(
        name="VINMEC",
        citation_source="Vinmec Ovarian Ultrasound Dataset",
        modality="2D B-Mode",
        has_pixel_masks=True,
        clinical_focus=ClinicalCategory.NORMAL_PHYSIOLOGICAL,
        default_orads_tier=None,
    ),
    "roboflow_pcos_school": ExternalDatasetConfig(
        name="VINMEC",
        citation_source="Vinmec Ovarian Ultrasound Dataset",
        modality="2D B-Mode",
        has_pixel_masks=True,
        clinical_focus=ClinicalCategory.NORMAL_PHYSIOLOGICAL,
        default_orads_tier=None,
    ),
    "roboflow_follicles_vamsi": ExternalDatasetConfig(
        name="VINMEC",
        citation_source="Vinmec Ovarian Ultrasound Dataset",
        modality="2D B-Mode",
        has_pixel_masks=True,
        clinical_focus=ClinicalCategory.NORMAL_PHYSIOLOGICAL,
        default_orads_tier=None,
    ),
    "roboflow_pcos_mukilans": ExternalDatasetConfig(
        name="VINMEC",
        citation_source="Vinmec Ovarian Ultrasound Dataset",
        modality="2D B-Mode",
        has_pixel_masks=True,
        clinical_focus=ClinicalCategory.NORMAL_PHYSIOLOGICAL,
        default_orads_tier=None,
    ),
}


class ExternalUltrasoundAdapter(Dataset):
    """
    Standardizes disparate external ovarian ultrasound datasets into unified
    Letterbox 512x512 tensors with CLAHE enhancement for model pretraining or screening.
    """

    def __init__(
        self,
        samples: list[dict[str, Any]],
        khoa_tap_du_lieu: str,
        kich_thuoc_muc_tieu: tuple = (512, 512),
        la_huan_luyen: bool = False,
    ):
        if khoa_tap_du_lieu not in SUPPORTED_EXTERNAL_DATASETS:
            raise ValueError(
                f"Unsupported external dataset: {khoa_tap_du_lieu}. Supported: {list(SUPPORTED_EXTERNAL_DATASETS.keys())}"
            )

        self.samples = samples
        self.dataset_key = khoa_tap_du_lieu
        self.config = SUPPORTED_EXTERNAL_DATASETS[khoa_tap_du_lieu]
        self.target_size = kich_thuoc_muc_tieu
        self.is_train = la_huan_luyen
        self.preprocessor = UltrasoundPreprocessor(target_size=kich_thuoc_muc_tieu)

    def __len__(self) -> int:
        return len(self.samples)

    def __getitem__(self, idx: int) -> dict[str, Any]:
        item = self.samples[idx]
        duong_dan_anh = item["image_path"]

        # Read Grayscale
        if not os.path.exists(duong_dan_anh):
            raise FileNotFoundError(f"External image not found: {duong_dan_anh}")

        anh_tho = cv2.imread(duong_dan_anh, cv2.IMREAD_GRAYSCALE)
        if anh_tho is None:
            raise ValueError(f"Failed to decode image: {duong_dan_anh}")

        # Standard 512x512 Letterbox + CLAHE
        padded_img, _ = self.preprocessor.letterbox_resize(
            anh_tho, kich_thuoc_muc_tieu=self.target_size, la_mat_na=False
        )
        enhanced_img = self.preprocessor.clahe.apply(padded_img)
        processed_image = torch.from_numpy(enhanced_img).unsqueeze(0).float() / 255.0

        # Handle mask if available
        mask_tensor = torch.zeros((1, *self.target_size), dtype=torch.float32)
        has_mask = False

        duong_dan_mat_na = item.get("mask_path")
        if duong_dan_mat_na and os.path.exists(duong_dan_mat_na):
            mat_na_tho = cv2.imread(duong_dan_mat_na, cv2.IMREAD_GRAYSCALE)
            if mat_na_tho is not None:
                mat_na_nhi_phan = (mat_na_tho > 0).astype(np.uint8)
                mat_na_da_dem, _ = self.preprocessor.letterbox_resize(
                    mat_na_nhi_phan, kich_thuoc_muc_tieu=self.target_size, la_mat_na=True
                )
                mask_tensor = torch.from_numpy(mat_na_da_dem).unsqueeze(0).float()
                has_mask = True

        return {
            "image": processed_image,
            "mask": mask_tensor,
            "has_mask": has_mask,
            "dataset_name": self.config.name,
            "clinical_focus": self.config.clinical_focus.value,
            "orads_tier": item.get("orads_tier", self.config.default_orads_tier),
            "label": item.get("global_category", item.get("label")),
            "global_category_id": item.get("global_category_id"),
            "image_id": item.get("sample_id", Path(duong_dan_anh).stem),
        }
