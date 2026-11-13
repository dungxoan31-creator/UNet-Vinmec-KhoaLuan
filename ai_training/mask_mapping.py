"""Strict mapping and binary validation for paired 2D mask variants."""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from pathlib import Path

import numpy as np


def _binary_mask(mask_path: Path, read_mask: Callable[[str], np.ndarray | None]) -> np.ndarray:
    mask = read_mask(str(mask_path))
    if mask is None:
        raise FileNotFoundError(f"Mask not found or could not be decoded: {mask_path}")
    if mask.ndim != 2:
        raise ValueError(f"Mask must be grayscale for case {mask_path.stem}")
    if not np.isin(np.unique(mask), (0, 1, 255)).all():
        raise ValueError(f"Mask contains non-binary source values for case {mask_path.stem}")
    return (mask > 0).astype(np.uint8)


def _binary_signature(mask: np.ndarray) -> str:
    digest = hashlib.sha256()
    digest.update(np.asarray(mask.shape, dtype=np.uint64).tobytes())
    digest.update(mask.tobytes(order="C"))
    return digest.hexdigest()


def _mask_variants(mask_path: Path) -> tuple[Path, Path]:
    suffix = mask_path.suffix
    stem = mask_path.stem
    if stem.lower().endswith("_binary"):
        source_path = mask_path.with_name(f"{stem[:-7]}{suffix}")
        return source_path, mask_path
    return mask_path, mask_path.with_name(f"{stem}_binary{suffix}")


def load_verified_mask(
    mask_path: Path,
    read_mask: Callable[[str], np.ndarray | None],
    prefer_binary: bool = True,
) -> tuple[Path, np.ndarray]:
    """Return the preferred `{0,1}` mask, verifying paired variants by SHA-256."""
    mask_path = Path(mask_path)
    source_path, binary_path = _mask_variants(mask_path)

    if not prefer_binary:
        selected_path = source_path if source_path.is_file() else mask_path
        return selected_path, _binary_mask(selected_path, read_mask)

    source_exists = source_path.is_file()
    binary_exists = binary_path.is_file()
    if source_exists and binary_exists:
        source_mask = _binary_mask(source_path, read_mask)
        binary_mask = _binary_mask(binary_path, read_mask)
        if _binary_signature(source_mask) != _binary_signature(binary_mask):
            raise ValueError(f"Mask variants are not binary-equivalent for case {source_path.stem}")
        return binary_path, binary_mask

    selected_path = binary_path if binary_exists else source_path
    return selected_path, _binary_mask(selected_path, read_mask)
