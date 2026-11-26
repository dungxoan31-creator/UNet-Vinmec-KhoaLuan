"""
Dataset Loader & Preprocessing Integration for Ovarian Ultrasound Segmentation.
Consumes image-level split CSVs and applies 512x512 Letterbox preprocessing.
Patient identifiers are not required by or passed into the model training batch.
"""

import os
from pathlib import Path

try:
    import albumentations as A
except Exception:
    A = None
import cv2
import numpy as np
import pandas as pd
import torch
from PIL import Image
from torch.utils.data import DataLoader, Dataset

from backend.core.dataset_paths import resolve_dataset_path
from backend.core.image_utils import is_within_decoded_image_limit
from backend.services.preprocessor import UltrasoundPreprocessor


def cv2_imread_unicode(file_path, flags=cv2.IMREAD_GRAYSCALE):
    """Safely reads images with UTF-8 / Windows paths."""
    if not os.path.exists(file_path):
        return None
    try:
        with Image.open(file_path) as image_header:
            chieu_rong, chieu_cao = image_header.size
    except Exception:
        return None
    if not is_within_decoded_image_limit(chieu_rong, chieu_cao):
        raise ValueError(f"Decoded image exceeds the pixel limit: {file_path}")
    with open(file_path, "rb") as f:
        bytes_data = f.read()
    arr = np.frombuffer(bytes_data, dtype=np.uint8)
    anh = cv2.imdecode(arr, flags)
    if anh is None:
        return None
    if anh.ndim not in (2, 3) or not is_within_decoded_image_limit(anh.shape[1], anh.shape[0]):
        raise ValueError(f"Decoded image exceeds the pixel limit: {file_path}")
    return anh


class OvarianUltrasoundDataset(Dataset):
    def __init__(
        self,
        csv_file,
        target_size=(512, 512),
        is_train=False,
        seed=42,
        cache_images=False,
    ):
        self.df = pd.read_csv(csv_file)
        self.thu_muc_csv = os.path.abspath(os.path.dirname(csv_file))
        self.target_size = target_size
        self.is_train = is_train
        self.preprocessor = UltrasoundPreprocessor(target_size=target_size)
        self.cache_images = bool(cache_images)
        self._cache: list[tuple[np.ndarray, np.ndarray, str, str]] | None = None

        # Keep spatial geometry unchanged during training.
        if self.is_train and A is not None:
            self.transform = A.Compose(
                [
                    A.HorizontalFlip(p=0.5),
                    A.RandomBrightnessContrast(brightness_limit=0.1, contrast_limit=0.1, p=0.4),
                ],
                seed=seed,
            )
        else:
            self.transform = None

        if self.cache_images:
            self._cache = [self._load_preprocessed(i) for i in range(len(self.df))]

    def _xac_dinh_duong_dan(self, value):
        if os.path.isabs(value):
            return value
        relocated = resolve_dataset_path(Path(__file__).resolve().parents[1], value)
        if relocated.is_file():
            return str(relocated)
        directory = self.thu_muc_csv
        while True:
            candidate = os.path.join(directory, value)
            if os.path.isfile(candidate):
                return candidate
            parent = os.path.dirname(directory)
            if parent == directory:
                return candidate
            directory = parent

    def __len__(self):
        return len(self.df)

    def _load_preprocessed(self, idx):
        row = self.df.iloc[idx]
        img_path = self._xac_dinh_duong_dan(str(row["image_path"]).replace("\\", "/"))
        duong_dan_mat_na = self._xac_dinh_duong_dan(str(row["mask_path"]).replace("\\", "/"))
        ma_ca_benh = str(row["case_id"])

        # 1. Read Raw Files
        raw_img = cv2_imread_unicode(img_path, cv2.IMREAD_GRAYSCALE)
        mat_na_tho = cv2_imread_unicode(duong_dan_mat_na, cv2.IMREAD_GRAYSCALE)

        if raw_img is None:
            raise FileNotFoundError(f"Image not found: {img_path}")
        if mat_na_tho is None:
            raise FileNotFoundError(f"Mask not found: {duong_dan_mat_na}")
        if raw_img.ndim != 2 or mat_na_tho.ndim != 2 or raw_img.shape != mat_na_tho.shape:
            raise ValueError(
                f"Image/mask dimensions differ for case {ma_ca_benh}: image {raw_img.shape}, mask {mat_na_tho.shape}"
            )
        if not np.isin(np.unique(mat_na_tho), (0, 1, 255)).all():
            raise ValueError(f"Mask contains non-binary source values for case {ma_ca_benh}")
        # Ensure mask is strictly binary {0, 1}
        mat_na_tho = (mat_na_tho > 0).astype(np.uint8)

        # 2. Letterbox Resize (Bilinear for Image, Nearest for Mask)
        padded_img, _ = self.preprocessor.letterbox_resize(
            raw_img, kich_thuoc_muc_tieu=self.target_size, la_mat_na=False
        )
        mat_na_da_dem, _ = self.preprocessor.letterbox_resize(
            mat_na_tho, kich_thuoc_muc_tieu=self.target_size, la_mat_na=True
        )

        # 3. CLAHE Contrast Enhancement
        enhanced_img = self.preprocessor.clahe.apply(padded_img)
        return enhanced_img, mat_na_da_dem, ma_ca_benh, img_path

    def __getitem__(self, idx):
        if self._cache is not None:
            enhanced_img, mat_na_da_dem, ma_ca_benh, img_path = self._cache[idx]
            enhanced_img = enhanced_img.copy()
            mat_na_da_dem = mat_na_da_dem.copy()
        else:
            enhanced_img, mat_na_da_dem, ma_ca_benh, img_path = self._load_preprocessed(idx)

        # 4. Augmentation (if train)
        if self.transform is not None:
            augmented = self.transform(image=enhanced_img, mask=mat_na_da_dem)
            enhanced_img = augmented["image"]
            mat_na_da_dem = augmented["mask"]

        # 5. Normalization to [0, 1] & ToTensor (1, H, W)
        img_tensor = torch.from_numpy(enhanced_img).unsqueeze(0).float() / 255.0
        mask_tensor = torch.from_numpy(mat_na_da_dem).unsqueeze(0).float()

        return {"image": img_tensor, "mask": mask_tensor, "case_id": ma_ca_benh, "image_path": img_path}


def get_train_val_dataloaders(splits_dir="ai_training/splits", batch_size=4, num_workers=0, seed=42):
    train_csv = os.path.join(splits_dir, "train.csv")
    val_csv = os.path.join(splits_dir, "val.csv")
    train_ds = OvarianUltrasoundDataset(train_csv, is_train=True, seed=seed)
    val_ds = OvarianUltrasoundDataset(val_csv, is_train=False)

    generator = torch.Generator().manual_seed(seed)
    train_loader = DataLoader(
        train_ds, batch_size=batch_size, shuffle=True, num_workers=num_workers, generator=generator
    )
    val_loader = DataLoader(val_ds, batch_size=batch_size, shuffle=False, num_workers=num_workers)
    return train_loader, val_loader


def get_dataloaders(splits_dir="ai_training/splits", batch_size=4, num_workers=0, seed=42):
    train_loader, val_loader = get_train_val_dataloaders(splits_dir, batch_size, num_workers, seed)
    test_csv = os.path.join(splits_dir, "test.csv")
    test_ds = OvarianUltrasoundDataset(test_csv, is_train=False)
    test_loader = DataLoader(test_ds, batch_size=batch_size, shuffle=False, num_workers=num_workers)

    return train_loader, val_loader, test_loader
