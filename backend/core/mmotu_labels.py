"""Compatibility exports for code that still imports the historical label module."""

from backend.core.vinmec_labels import DANH_SACH_LOP_VINMEC_8, ten_lop_vinmec

DANH_SACH_LOP_MMOTU_8 = DANH_SACH_LOP_VINMEC_8


def ten_lop_mmotu(class_id: int) -> str:
    return ten_lop_vinmec(class_id)
