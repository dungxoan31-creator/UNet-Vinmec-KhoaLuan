"""Shared source-image decoding and physical calibration helpers."""

import logging
import math
import os

import cv2
from PIL import Image

from backend.core.calibration import chuan_hoa_khoang_cach_diem_anh
from backend.core.image_utils import cv2_imread_unicode, is_within_decoded_image_limit
from backend.services.source_measurements import du_lieu_mo_ta_hieu_chuan

logger = logging.getLogger(__name__)


def kiem_tra_hop_le_khoang_cach_diem_anh(spacing: float | None) -> float | None:
    """Return a usable millimeter scale, rejecting invalid supplied values."""
    if spacing is None:
        return None
    normalized = chuan_hoa_khoang_cach_diem_anh(spacing)
    if normalized is None:
        raise ValueError("pixel_spacing_mm must be positive, finite, and within the safe measurement range.")
    return normalized


def la_dicom_sieu_am_khung_don(dicom) -> bool:
    """The 2D model accepts a single ultrasound still image, not cine or other modalities."""
    try:
        return str(dicom.get("Modality", "")).upper() == "US" and int(dicom.get("NumberOfFrames", 1)) == 1
    except (TypeError, ValueError):
        return False


def _integer_dicom_value(value) -> int | None:
    """Return an integer-valued DICOM header element without coercing malformed types."""
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value


def decode_ultrasound_image(file_path: str, grayscale: bool = False):
    """Decode bounded raster or single-frame ultrasound DICOM pixels."""
    if not file_path.lower().endswith(".dcm"):
        try:
            with Image.open(file_path) as image_header:
                if not is_within_decoded_image_limit(*image_header.size):
                    return None
        except Exception:
            return None
        anh = cv2_imread_unicode(
            file_path, cv2.IMREAD_GRAYSCALE if grayscale else cv2.IMREAD_COLOR
        )
        if anh is None or not is_within_decoded_image_limit(anh.shape[1], anh.shape[0]):
            return None
        return anh

    try:
        import pydicom

        dicom = pydicom.dcmread(file_path)
        if not la_dicom_sieu_am_khung_don(dicom):
            return None
        if not is_within_decoded_image_limit(
            getattr(dicom, "Columns", None), getattr(dicom, "Rows", None)
        ):
            return None
        rows, columns = int(dicom.Rows), int(dicom.Columns)
        samples_per_pixel = _integer_dicom_value(getattr(dicom, "SamplesPerPixel", None))
        photometric = str(getattr(dicom, "PhotometricInterpretation", "")).strip().upper()
        if samples_per_pixel is None:
            return None
        if photometric in ("MONOCHROME1", "MONOCHROME2", "PALETTE COLOR"):
            if samples_per_pixel != 1:
                return None
        elif photometric in ("RGB", "YBR_FULL", "YBR_FULL_422"):
            if samples_per_pixel != 3:
                return None
        else:
            return None

        bits_allocated = _integer_dicom_value(getattr(dicom, "BitsAllocated", None))
        bits_stored = _integer_dicom_value(getattr(dicom, "BitsStored", None))
        high_bit = _integer_dicom_value(getattr(dicom, "HighBit", None))
        pixel_representation = _integer_dicom_value(
            getattr(dicom, "PixelRepresentation", None)
        )
        allowed_bits = (8, 16) if photometric == "PALETTE COLOR" else (8,)
        if (
            bits_allocated not in allowed_bits
            or bits_stored != bits_allocated
            or high_bit != bits_stored - 1
            or pixel_representation != 0
        ):
            return None

        if samples_per_pixel == 3:
            planar_configuration = _integer_dicom_value(
                getattr(dicom, "PlanarConfiguration", None)
            )
            if planar_configuration not in (0, 1):
                return None
            if photometric == "YBR_FULL_422" and planar_configuration != 0:
                return None

        anh = dicom.pixel_array
        if anh.ndim == 4:
            if anh.shape[0] != 1:
                return None
            anh = anh[0]
        elif anh.ndim == 3 and samples_per_pixel == 1:
            if anh.shape[0] != 1:
                return None
            anh = anh[0]
        if samples_per_pixel == 1:
            if anh.ndim != 2 or anh.shape != (rows, columns):
                return None
        elif anh.ndim != 3 or anh.shape != (rows, columns, samples_per_pixel):
            return None
        if not is_within_decoded_image_limit(anh.shape[1], anh.shape[0]):
            return None
        if photometric in ("YBR_FULL", "YBR_FULL_422") and not hasattr(
            dicom, "pixel_array_options"
        ):
            try:
                from pydicom.pixels import convert_color_space
            except ImportError:
                from pydicom.pixel_data_handlers.util import convert_color_space

            anh = convert_color_space(anh, photometric, "RGB")
        if photometric == "PALETTE COLOR":
            try:
                from pydicom.pixels import apply_color_lut
            except ImportError:
                from pydicom.pixel_data_handlers.util import apply_color_lut

            anh = apply_color_lut(anh, dicom)
            if anh.ndim != 3 or anh.shape[2] != 3:
                return None
            if anh.dtype == "uint16":
                anh = cv2.convertScaleAbs(anh, alpha=1 / 257)
            elif anh.dtype != "uint8":
                return None
        elif anh.dtype != "uint8":
            anh = cv2.normalize(anh, None, 0, 255, cv2.NORM_MINMAX, dtype=cv2.CV_8U)
        if photometric == "MONOCHROME1":
            anh = cv2.bitwise_not(anh)
        if anh.ndim == 3:
            if grayscale:
                anh = cv2.cvtColor(anh, cv2.COLOR_RGB2GRAY)
            else:
                # Raster decoding uses OpenCV's BGR order; keep DICOM callers consistent.
                anh = cv2.cvtColor(anh, cv2.COLOR_RGB2BGR)
        return anh
    except Exception:
        return None


def trich_xuat_khoang_cach_hieu_chuan_dicom(file_path: str) -> float | None:
    """Extract isotropic millimeters per pixel from validated DICOM distance tags."""
    if not file_path.lower().endswith(".dcm"):
        return None
    try:
        import pydicom

        dcm = pydicom.dcmread(file_path, stop_before_pixels=True)
        us_regions = dcm.get("SequenceOfUltrasoundRegions")
        if us_regions is not None:
            # The current measurement pipeline stores one scalar for the whole image.
            # DICOM ultrasound regions can have independent scales, so accept only one
            # 2D spatial region that explicitly covers the full decoded image.
            if len(us_regions) != 1:
                return None
            vung = us_regions[0]
            if getattr(vung, "RegionSpatialFormat", None) != 1:
                return None

            columns, rows = getattr(dcm, "Columns", None), getattr(dcm, "Rows", None)
            if not is_within_decoded_image_limit(columns, rows):
                return None
            columns, rows = int(columns), int(rows)
            try:
                region_bounds = (
                    vung.RegionLocationMinX0,
                    vung.RegionLocationMinY0,
                    vung.RegionLocationMaxX1,
                    vung.RegionLocationMaxY1,
                )
                integer_bounds = tuple(int(value) for value in region_bounds)
                if any(isinstance(value, bool) or int(value) != value for value in region_bounds):
                    return None
            except (AttributeError, OverflowError, TypeError, ValueError):
                return None
            if integer_bounds != (0, 0, columns - 1, rows - 1):
                return None

            dx = getattr(vung, "PhysicalDeltaX", None)
            dy = getattr(vung, "PhysicalDeltaY", None)
            unit_x = getattr(vung, "PhysicalUnitsXDirection", None)
            unit_y = getattr(vung, "PhysicalUnitsYDirection", None)
            # DICOM physical unit 3 is centimeters; 4 is seconds and is not a spatial scale.
            if dx is None or dy is None or unit_x != 3 or unit_y != 3:
                return None

            spacing_x = float(dx) * 10.0
            spacing_y = float(dy) * 10.0
            if (
                math.isfinite(spacing_x)
                and math.isfinite(spacing_y)
                and spacing_x > 0
                and spacing_y > 0
                and math.isclose(spacing_x, spacing_y, rel_tol=0.001)
            ):
                # Apply the same arithmetic bound used at every other calibration
                # boundary after rounding; tiny values may round to zero.
                return chuan_hoa_khoang_cach_diem_anh(round(spacing_x, 4))
            return None

        pixel_spacing = dcm.get("PixelSpacing")
        if pixel_spacing and len(pixel_spacing) >= 2:
            row_spacing, column_spacing = float(pixel_spacing[0]), float(pixel_spacing[1])
            if (
                math.isfinite(row_spacing)
                and math.isfinite(column_spacing)
                and row_spacing > 0
                and column_spacing > 0
                and math.isclose(row_spacing, column_spacing, rel_tol=0.001)
            ):
                return chuan_hoa_khoang_cach_diem_anh(round(row_spacing, 4))
    except Exception as exc:
        logger.info("DICOM calibration tags could not be read: %s", exc)
    return None


def lay_hieu_chuan_anh(image_record) -> dict:
    """Return stored scale metadata without guessing legacy provenance."""
    duong_dan_tho = getattr(image_record, "raw_path", None)
    dicom_spacing = (
        trich_xuat_khoang_cach_hieu_chuan_dicom(duong_dan_tho)
        if isinstance(duong_dan_tho, (str, os.PathLike)) and os.path.isfile(duong_dan_tho)
        else None
    )
    return du_lieu_mo_ta_hieu_chuan(
        getattr(image_record, "pixel_spacing_mm", None), dicom_spacing,
        getattr(image_record, "calibration_source", None),
    )
