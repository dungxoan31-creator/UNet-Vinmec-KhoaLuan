"""Allowed case workflow and ovary assessment domains."""

DANH_SACH_TRANG_THAI_CA_CHUP = frozenset(
    {
        "PENDING",
        "ANALYZED",
        "PARTIALLY_REVIEWED",
        "REVIEWED",
        "SIGNED_PRELIM",
        "APPROVED",
        "LOCKED",
    }
)
DANH_SACH_BEN_BUONG_TRUNG_CA_CHUP = frozenset({"RIGHT", "LEFT", "BOTH", "UNKNOWN"})
DANH_SACH_TRANG_THAI_DOI_BEN = frozenset({"UNKNOWN", "NOT_VISUALIZED", "SURGICALLY_ABSENT", "NORMAL", "SUSPECTED"})
