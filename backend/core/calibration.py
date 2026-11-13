"""Numeric bounds for safely reporting physical image measurements."""

import math
import sys

from backend.core.image_utils import MAX_DECODED_IMAGE_PIXELS

# Measurement code squares spacing and multiplies it by the foreground pixel
# area before converting to cm². Keep that intermediate finite even for the
# largest image accepted by the decoder.
KHOANG_CACH_DIEM_ANH_TOI_DA_MM = math.sqrt(
    sys.float_info.max / (MAX_DECODED_IMAGE_PIXELS * 100)
)


def chuan_hoa_khoang_cach_diem_anh(value) -> float | None:
    """Return a positive, finite spacing that keeps area calculations finite."""
    if value is None or isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        spacing = float(value)
    except (OverflowError, TypeError, ValueError):
        return None
    if not math.isfinite(spacing) or not 0 < spacing <= KHOANG_CACH_DIEM_ANH_TOI_DA_MM:
        return None
    return spacing


def suy_ra_khoang_cach_diem_anh_tu_caliper(
    point1: tuple[float, float] | list[float],
    point2: tuple[float, float] | list[float],
    known_distance_mm: float,
) -> float | None:
    """Derive millimeter-per-pixel spacing from two caliper points and known distance."""
    if not isinstance(known_distance_mm, (int, float)) or isinstance(known_distance_mm, bool):
        return None
    if not math.isfinite(known_distance_mm) or known_distance_mm <= 0:
        return None
    try:
        x1, y1 = float(point1[0]), float(point1[1])
        x2, y2 = float(point2[0]), float(point2[1])
    except (IndexError, TypeError, ValueError):
        return None

    pixel_distance = math.hypot(x2 - x1, y2 - y1)
    if not math.isfinite(pixel_distance) or pixel_distance <= 0:
        return None

    spacing = float(known_distance_mm) / pixel_distance
    return chuan_hoa_khoang_cach_diem_anh(spacing)
