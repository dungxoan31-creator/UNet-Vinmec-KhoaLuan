"""Extract geometric and pixel-level features from an ultrasound mask.

These features do not establish lesion morphology, diagnosis, or risk category.
"""

import cv2
import numpy as np
from scipy import ndimage as ndi
from skimage.feature import peak_local_max
from skimage.segmentation import watershed

from backend.core.calibration import chuan_hoa_khoang_cach_diem_anh


def separate_and_count_follicles(
    follicle_mask: np.ndarray,
    ovary_mask: np.ndarray | None = None,
    pixel_spacing_mm: float | None = None,
    min_distance_px: int = 5,
    min_area_px: int = 12,
    pcos_range_mm: tuple[float, float] = (2.0, 9.0),
) -> dict:
    """Tách nang dính nhau bằng Watershed và đếm nang theo tiêu chuẩn kích thước."""
    fm = (follicle_mask > 0).astype(np.uint8)
    if ovary_mask is not None:
        fm = fm & (ovary_mask > 0).astype(np.uint8)

    if fm.sum() == 0:
        return {
            "count": 0,
            "count_in_range": 0 if chuan_hoa_khoang_cach_diem_anh(pixel_spacing_mm) is not None else None,
            "diameters_px": [],
            "diameters_mm": None,
            "items": [],
            "analysis_status": "SUCCEEDED",
            "region_semantics": "UNCONFIRMED",
            "diameter_method": "equivalent_area_diameter",
        }

    # Distance Transform
    distance: np.ndarray = np.asarray(ndi.distance_transform_edt(fm), dtype=np.float32)
    raw_coords = peak_local_max(
        distance,
        min_distance=min_distance_px,
        labels=fm,
        exclude_border=False,
    )
    coords: np.ndarray = np.asarray(raw_coords, dtype=int)

    component_count, component_labels, component_stats, _ = cv2.connectedComponentsWithStats(fm, connectivity=8)
    eligible_components = {
        label
        for label in range(1, component_count)
        if int(component_stats[label, cv2.CC_STAT_AREA]) >= min_area_px
    }

    raw_items: list[dict] = []
    if len(coords) == 0:
        diameters_px = []
        for k in sorted(eligible_components):
            area = int(component_stats[k, cv2.CC_STAT_AREA])
            d_px = float(np.sqrt(4.0 * area / np.pi))
            diameters_px.append(d_px)
            x = int(component_stats[k, cv2.CC_STAT_LEFT])
            y = int(component_stats[k, cv2.CC_STAT_TOP])
            w = int(component_stats[k, cv2.CC_STAT_WIDTH])
            h = int(component_stats[k, cv2.CC_STAT_HEIGHT])
            raw_items.append({
                "center": [float(x + w / 2.0), float(y + h / 2.0)],
                "bbox": [x, y, w, h],
                "area_px": area,
                "diameter_px": round(d_px, 2),
            })
    else:
        # A component can have no retained peak when min_distance removes a
        # narrow or small component. Add its distance maximum explicitly.
        peak_components = {int(component_labels[tuple(coord)]) for coord in coords}
        fallback_coords = []
        for label in sorted(eligible_components - peak_components):
            component = component_labels == label
            dist_comp: np.ndarray = np.where(component, distance, -1.0)
            y, x = np.unravel_index(int(np.argmax(dist_comp)), distance.shape)
            fallback_coords.append((y, x))
        if fallback_coords:
            coords = np.concatenate((coords, np.asarray(fallback_coords, dtype=int)), axis=0)

        mask_peaks = np.zeros(distance.shape, dtype=bool)
        for coord in coords:
            mask_peaks[int(coord[0]), int(coord[1])] = True
        res_label = ndi.label(mask_peaks)
        markers_arr: np.ndarray = np.asarray(res_label[0] if isinstance(res_label, tuple) else res_label)

        # Watershed segmentation
        danh_sach_nhan = watershed(-distance, markers_arr, mask=fm)

        # One pass over the label image rather than a full image scan per region.
        areas = np.bincount(danh_sach_nhan.ravel())
        diameters_px = []
        for ma_nhan in range(1, len(areas)):
            area = int(areas[ma_nhan])
            if area >= min_area_px:
                d_px = float(np.sqrt(4.0 * area / np.pi))
                diameters_px.append(d_px)
                ys, xs = np.nonzero(danh_sach_nhan == ma_nhan)
                if len(xs) > 0 and len(ys) > 0:
                    x_min, x_max = int(np.min(xs)), int(np.max(xs))
                    y_min, y_max = int(np.min(ys)), int(np.max(ys))
                    cx = float(np.mean(xs))
                    cy = float(np.mean(ys))
                    raw_items.append({
                        "center": [round(cx, 1), round(cy, 1)],
                        "bbox": [x_min, y_min, x_max - x_min + 1, y_max - y_min + 1],
                        "area_px": area,
                        "diameter_px": round(d_px, 2),
                    })

    # Sort items spatially in top-to-bottom, left-to-right order for readable 1..N labeling
    raw_items.sort(key=lambda item: (round(item["center"][1] / 30.0), item["center"][0]))

    spacing = chuan_hoa_khoang_cach_diem_anh(pixel_spacing_mm)
    items: list[dict] = []
    for idx, raw in enumerate(raw_items):
        item_id = idx + 1
        d_px = raw["diameter_px"]
        if spacing is not None and spacing > 0:
            d_mm = round(float(d_px * spacing), 2)
            in_pcos = bool(pcos_range_mm[0] <= d_mm <= pcos_range_mm[1])
        else:
            d_mm = None
            in_pcos = None

        items.append({
            "id": item_id,
            "center": raw["center"],
            "bbox": raw["bbox"],
            "area_px": raw["area_px"],
            "diameter_px": d_px,
            "diameter_mm": d_mm,
            "in_pcos_range": in_pcos,
            "viewer_center": raw["center"],
            "viewer_radius": round(d_px / 2.0, 1),
        })

    out = {
        "count": len(diameters_px),
        "diameters_px": diameters_px,
        "items": items,
        "analysis_status": "SUCCEEDED",
        "region_semantics": "UNCONFIRMED",
        "diameter_method": "equivalent_area_diameter",
    }

    spacing = chuan_hoa_khoang_cach_diem_anh(pixel_spacing_mm)
    if spacing is not None and spacing > 0:
        d_mm = [float(d * spacing) for d in diameters_px]
        out["diameters_mm"] = d_mm
        out["count_in_range"] = sum(pcos_range_mm[0] <= d <= pcos_range_mm[1] for d in d_mm)
    else:
        out["diameters_mm"] = None
        out["count_in_range"] = None

    return out


def separate_and_count_follicles_gradient(
    follicle_mask: np.ndarray,
    img_gray: np.ndarray | None = None,
    ovary_mask: np.ndarray | None = None,
    pixel_spacing_mm: float | None = None,
    min_distance_px: int = 4,
    min_area_px: int = 12,
    pcos_range_mm: tuple[float, float] = (2.0, 9.0),
    sobel_ksize: int = 3,
    gradient_weight: float = 0.6,
    distance_weight: float = 0.4,
    enable_clahe: bool = False,
    clahe_clip_limit: float = 2.0,
    clahe_grid_size: tuple[int, int] = (8, 8),
) -> dict:
    """
    Opt-in gradient-guided follicle and thin-septa separation using grayscale intensity gradients
    and distance-transform peak detection inside the lesion mask.
    Falls back to standard separate_and_count_follicles when img_gray is absent.
    """
    if img_gray is None or not isinstance(img_gray, np.ndarray) or img_gray.shape[:2] != follicle_mask.shape[:2]:
        res = separate_and_count_follicles(
            follicle_mask=follicle_mask,
            ovary_mask=ovary_mask,
            pixel_spacing_mm=pixel_spacing_mm,
            min_distance_px=min_distance_px,
            min_area_px=min_area_px,
            pcos_range_mm=pcos_range_mm,
        )
        res["gradient_guided"] = False
        res["method"] = "baseline_distance_transform"
        return res

    fm = (follicle_mask > 0).astype(np.uint8)
    if ovary_mask is not None:
        fm = fm & (ovary_mask > 0).astype(np.uint8)

    if fm.sum() == 0:
        return {
            "count": 0,
            "count_in_range": 0 if chuan_hoa_khoang_cach_diem_anh(pixel_spacing_mm) is not None else None,
            "diameters_px": [],
            "diameters_mm": None,
            "items": [],
            "analysis_status": "SUCCEEDED",
            "region_semantics": "UNCONFIRMED",
            "diameter_method": "equivalent_area_diameter",
            "gradient_guided": True,
            "method": "gradient_watershed",
        }

    # Grayscale preprocessing
    gray = img_gray if img_gray.ndim == 2 else cv2.cvtColor(img_gray, cv2.COLOR_BGR2GRAY)
    if enable_clahe:
        clahe = cv2.createCLAHE(clipLimit=clahe_clip_limit, tileGridSize=clahe_grid_size)
        proc_gray = clahe.apply(gray)
    else:
        proc_gray = gray

    # Compute intensity gradient magnitude (septa are hyperechoic ridges, cyst interiors are anechoic troughs)
    gx = cv2.Sobel(proc_gray, cv2.CV_32F, 1, 0, ksize=sobel_ksize)
    gy = cv2.Sobel(proc_gray, cv2.CV_32F, 0, 1, ksize=sobel_ksize)
    grad_mag = cv2.magnitude(gx, gy)

    # Normalize gradient inside mask
    diem_anh_mat_na = grad_mag[fm > 0]
    g_min = float(diem_anh_mat_na.min()) if diem_anh_mat_na.size > 0 else 0.0
    g_max = float(diem_anh_mat_na.max()) if diem_anh_mat_na.size > 0 else 1.0
    grad_norm = np.zeros_like(grad_mag, dtype=np.float32)
    if g_max > g_min:
        grad_norm[fm > 0] = (grad_mag[fm > 0] - g_min) / (g_max - g_min)

    # Distance Transform
    distance: np.ndarray = np.asarray(ndi.distance_transform_edt(fm), dtype=np.float32)
    d_max = float(distance.max()) if distance.max() > 0 else 1.0
    dist_norm = distance / d_max

    # Marker score balances distance from outer boundary with low gradient (avoiding placement on septa)
    marker_score = dist_norm * (1.0 - 0.5 * grad_norm)
    raw_coords = peak_local_max(
        marker_score,
        min_distance=min_distance_px,
        labels=fm,
        exclude_border=False,
    )
    coords: np.ndarray = np.asarray(raw_coords, dtype=int)

    component_count, component_labels, component_stats, _ = cv2.connectedComponentsWithStats(fm, connectivity=8)
    eligible_components = {
        label
        for label in range(1, component_count)
        if int(component_stats[label, cv2.CC_STAT_AREA]) >= min_area_px
    }

    raw_items: list[dict] = []
    if len(coords) == 0:
        diameters_px = []
        for k in sorted(eligible_components):
            area = int(component_stats[k, cv2.CC_STAT_AREA])
            d_px = float(np.sqrt(4.0 * area / np.pi))
            diameters_px.append(d_px)
            x = int(component_stats[k, cv2.CC_STAT_LEFT])
            y = int(component_stats[k, cv2.CC_STAT_TOP])
            w = int(component_stats[k, cv2.CC_STAT_WIDTH])
            h = int(component_stats[k, cv2.CC_STAT_HEIGHT])
            raw_items.append({
                "center": [float(x + w / 2.0), float(y + h / 2.0)],
                "bbox": [x, y, w, h],
                "area_px": area,
                "diameter_px": round(d_px, 2),
            })
    else:
        peak_components = {int(component_labels[tuple(coord)]) for coord in coords}
        fallback_coords = []
        for label in sorted(eligible_components - peak_components):
            comp_mask = component_labels == label
            dist_comp: np.ndarray = np.where(comp_mask, distance, -1.0)
            y, x = np.unravel_index(int(np.argmax(dist_comp)), distance.shape)
            fallback_coords.append((y, x))
        if fallback_coords:
            coords = np.concatenate((coords, np.asarray(fallback_coords, dtype=int)), axis=0)

        mask_peaks = np.zeros(distance.shape, dtype=bool)
        for coord in coords:
            mask_peaks[int(coord[0]), int(coord[1])] = True
        res_label = ndi.label(mask_peaks)
        markers_arr: np.ndarray = np.asarray(res_label[0] if isinstance(res_label, tuple) else res_label)

        # Watershed topography: ridges along gradients (septa), basins at distance peaks
        topo = (gradient_weight * grad_norm) - (distance_weight * dist_norm)
        danh_sach_nhan = watershed(topo, markers_arr, mask=fm)

        areas = np.bincount(danh_sach_nhan.ravel())
        diameters_px = []
        for ma_nhan in range(1, len(areas)):
            area = int(areas[ma_nhan])
            if area >= min_area_px:
                d_px = float(np.sqrt(4.0 * area / np.pi))
                diameters_px.append(d_px)
                ys, xs = np.nonzero(danh_sach_nhan == ma_nhan)
                if len(xs) > 0 and len(ys) > 0:
                    x_min, x_max = int(np.min(xs)), int(np.max(xs))
                    y_min, y_max = int(np.min(ys)), int(np.max(ys))
                    cx = float(np.mean(xs))
                    cy = float(np.mean(ys))
                    raw_items.append({
                        "center": [round(cx, 1), round(cy, 1)],
                        "bbox": [x_min, y_min, x_max - x_min + 1, y_max - y_min + 1],
                        "area_px": area,
                        "diameter_px": round(d_px, 2),
                    })

    raw_items.sort(key=lambda item: (round(item["center"][1] / 30.0), item["center"][0]))
    spacing = chuan_hoa_khoang_cach_diem_anh(pixel_spacing_mm)
    items: list[dict] = []
    for idx, raw in enumerate(raw_items):
        item_id = idx + 1
        d_px = raw["diameter_px"]
        if spacing is not None and spacing > 0:
            d_mm = round(float(d_px * spacing), 2)
            in_pcos = bool(pcos_range_mm[0] <= d_mm <= pcos_range_mm[1])
        else:
            d_mm = None
            in_pcos = None

        items.append({
            "id": item_id,
            "center": raw["center"],
            "bbox": raw["bbox"],
            "area_px": raw["area_px"],
            "diameter_px": d_px,
            "diameter_mm": d_mm,
            "in_pcos_range": in_pcos,
            "viewer_center": raw["center"],
            "viewer_radius": round(d_px / 2.0, 1),
        })

    out = {
        "count": len(diameters_px),
        "diameters_px": diameters_px,
        "items": items,
        "analysis_status": "SUCCEEDED",
        "region_semantics": "UNCONFIRMED",
        "diameter_method": "equivalent_area_diameter",
        "gradient_guided": True,
        "method": "gradient_watershed",
    }

    if spacing is not None and spacing > 0:
        d_mm_list = [float(d * spacing) for d in diameters_px]
        out["diameters_mm"] = d_mm_list
        out["count_in_range"] = sum(pcos_range_mm[0] <= d <= pcos_range_mm[1] for d in d_mm_list)
    else:
        out["diameters_mm"] = None
        out["count_in_range"] = None

    return out


class MorphologicalFeatureExtractor:
    @staticmethod
    def _normalize_spacing(value):
        return chuan_hoa_khoang_cach_diem_anh(value)

    def extract_features(self, img_gray: np.ndarray, binary_mask: np.ndarray, pixel_spacing_mm: float | None = None) -> dict:
        """
        Extracts comprehensive geometric, textural, and acoustic biomarkers from ultrasound image and lesion mask.
        """
        if not isinstance(img_gray, np.ndarray) or not isinstance(binary_mask, np.ndarray):
            raise ValueError("image and mask must be NumPy arrays.")
        if img_gray.ndim != 2 or binary_mask.ndim != 2:
            raise ValueError("image and mask must be two-dimensional grayscale arrays.")
        if img_gray.size == 0 or binary_mask.size == 0:
            raise ValueError("image and mask must not be empty.")
        if img_gray.shape != binary_mask.shape:
            raise ValueError("image and mask dimensions must match.")
        for name, array in (("image", img_gray), ("mask", binary_mask)):
            numeric = (
                np.issubdtype(array.dtype, np.integer)
                or np.issubdtype(array.dtype, np.floating)
                or np.issubdtype(array.dtype, np.bool_)
            )
            if not numeric or not np.isfinite(array).all():
                raise ValueError(f"{name} must contain finite numeric values.")

        spacing = self._normalize_spacing(pixel_spacing_mm)
        mat_na = (binary_mask > 0).astype(np.uint8)

        # An empty mask means only that no region was segmented; it does not
        # establish that the ovary is normal.
        if mat_na.sum() == 0:
            return {
                "has_lesion": False,
                "lesion_count": 0,
                "measurements": {
                    "max_diameter_mm": None,
                    "ortho_diameter_mm": None,
                    "max_diameter_px": 0.0,
                    "ortho_diameter_px": 0.0,
                    "depth_d3_mm": None,
                    "total_area_cm2": None,
                    "area_px": 0.0,
                    "perimeter_mm": None,
                    "perimeter_px": 0.0,
                    "volume_cm3": None,
                    "circularity": None,
                    "solidity": None,
                    "calibrated": spacing is not None,
                },
                "acoustic_profile": {
                    "internal_mean_intensity": 0.0,
                    "internal_std_intensity": 0.0,
                    "echogenicity_class": None,
                    "echogenicity_label": None,
                    "posterior_shadow_index": None,
                    "acoustic_pattern": None,
                },
                "cdss_classification": self._not_evaluated_cdss(),
            }

        # Find contours
        contours, _ = cv2.findContours(mat_na, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        if not contours:
            return self._phan_hoi_rong()

        # Primary lesion contour
        main_cnt = max(contours, key=cv2.contourArea)
        area_px = float(cv2.contourArea(main_cnt))
        if area_px == 0:
            return self._phan_hoi_rong()

        # Calipers & Geometry
        rect = cv2.minAreaRect(main_cnt)
        (center_x, center_y), (dim_w, dim_h), angle = rect
        d1_px = max(dim_w, dim_h)
        d2_px = min(dim_w, dim_h)
        d1_mm = round(d1_px * spacing, 1) if spacing is not None else None
        d2_mm = round(d2_px * spacing, 1) if spacing is not None else None
        area_cm2 = round(area_px * (spacing ** 2) / 100.0, 2) if spacing is not None else None
        perimeter_px = cv2.arcLength(main_cnt, True)
        perimeter_mm = round(perimeter_px * spacing, 1) if spacing is not None else None

        circularity = round((4 * np.pi * area_px) / (perimeter_px ** 2), 3) if perimeter_px > 0 else 0.0
        hull = cv2.convexHull(main_cnt)
        hull_area = cv2.contourArea(hull)
        solidity = round(area_px / hull_area, 3) if hull_area > 0 else 0.0

        # Pixel Intensity Statistics inside Lesion
        diem_anh_ton_thuong = img_gray[mat_na > 0]
        mean_val = float(np.mean(diem_anh_ton_thuong))
        std_val = float(np.std(diem_anh_ton_thuong))
        median_val = float(np.median(diem_anh_ton_thuong))

        # Posterior Acoustic Shadowing/Enhancement Index
        # Compare 30px region directly below the lesion vs lateral background
        h, w = img_gray.shape[:2]
        x, y, bw, bh = cv2.boundingRect(main_cnt)
        below_y_start = min(h - 1, y + bh)
        below_y_end = min(h, below_y_start + 40)
        below_x_start = max(0, x)
        below_x_end = min(w, x + bw)

        shadow_index = None
        if below_y_end > below_y_start and below_x_end > below_x_start:
            below_region = img_gray[below_y_start:below_y_end, below_x_start:below_x_end]
            lateral_left = img_gray[below_y_start:below_y_end, max(0, x - 30):x] if x > 30 else np.array([])
            lateral_right = img_gray[below_y_start:below_y_end, x + bw:min(w, x + bw + 30)] if x + bw + 30 < w else np.array([])

            lat_pixels = []
            if lateral_left.size > 0:
                lat_pixels.append(np.mean(lateral_left))
            if lateral_right.size > 0:
                lat_pixels.append(np.mean(lateral_right))

            if lat_pixels and np.mean(lat_pixels) > 0:
                shadow_index = round(float(np.mean(below_region)) / float(np.mean(lat_pixels)), 2)

        cdss = self._not_evaluated_cdss()

        return {
            "has_lesion": True,
            "lesion_count": len(contours),
            "measurements": {
                "max_diameter_mm": d1_mm,
                "ortho_diameter_mm": d2_mm,
                "max_diameter_px": round(float(d1_px), 2),
                "ortho_diameter_px": round(float(d2_px), 2),
                "depth_d3_mm": None,
                "total_area_cm2": area_cm2,
                "area_px": round(area_px, 2),
                "perimeter_mm": perimeter_mm,
                "perimeter_px": round(float(perimeter_px), 2),
                "volume_cm3": None,
                "circularity": circularity,
                "solidity": solidity,
                "calibrated": spacing is not None,
            },
            "acoustic_profile": {
                "internal_mean_intensity": round(mean_val, 1),
                "internal_std_intensity": round(std_val, 1),
                "internal_median_intensity": round(median_val, 1),
                "posterior_shadow_index": shadow_index,
                "echogenicity_class": None,
                "echogenicity_label": None,
                "acoustic_pattern": None,
            },
            "cdss_classification": cdss,
        }

    @staticmethod
    def _not_evaluated_cdss() -> dict:
        """Mask and pixel statistics cannot supply clinician-entered descriptors."""
        return {
            "status": "NOT_EVALUATED",
            "primary_suspicion": None,
            "differential_diagnoses": [],
            "orads_category": None,
            "orads_label": None,
            "malignancy_risk": None,
            "iota_rule": "NOT_EVALUATED",
            "confidence_score": None,
            "clinical_alert": None,
            "management": None,
            "requires_clinician_confirmation": True,
        }

    def _phan_hoi_rong(self):
        return {
            "has_lesion": False,
            "lesion_count": 0,
            "measurements": {
                "max_diameter_mm": None,
                "ortho_diameter_mm": None,
                "max_diameter_px": 0.0,
                "ortho_diameter_px": 0.0,
                "depth_d3_mm": None,
                "total_area_cm2": None,
                "area_px": 0.0,
                "perimeter_mm": None,
                "perimeter_px": 0.0,
                "volume_cm3": None,
                "circularity": None,
                "solidity": None,
                "calibrated": False,
            },
            "acoustic_profile": {
                "internal_mean_intensity": 0.0,
                "internal_std_intensity": 0.0,
                "echogenicity_class": None,
                "echogenicity_label": None,
                "posterior_shadow_index": None,
                "acoustic_pattern": None,
            },
            "cdss_classification": self._not_evaluated_cdss(),
        }
