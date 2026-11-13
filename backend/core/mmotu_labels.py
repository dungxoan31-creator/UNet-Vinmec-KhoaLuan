"""MMOTU global image-category label IDs and their published class names."""

DANH_SACH_LOP_MMOTU_8 = (
    "chocolate_cyst",
    "serous_cystadenoma",
    "teratoma",
    "theca_cell_tumor",
    "simple_cyst",
    "normal_ovary",
    "mucinous_cystadenoma",
    "high_grade_serous_cystadenocarcinoma",
)


def ten_lop_mmotu(class_id: int) -> str:
    if type(class_id) is not int or not 0 <= class_id < len(DANH_SACH_LOP_MMOTU_8):
        raise ValueError(f"MMOTU class ID must be an integer from 0 to 7, got {class_id!r}")
    return DANH_SACH_LOP_MMOTU_8[class_id]
