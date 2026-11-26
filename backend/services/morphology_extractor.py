"""Extract geometric and pixel-level features from an ultrasound mask.

These features do not establish lesion morphology, diagnosis, or risk category.
"""

from typing import Any

import cv2
import numpy as np
from scipy import ndimage as ndi
from skimage.morphology import h_maxima, reconstruction
from skimage.segmentation import watershed

from backend.core.calibration import chuan_hoa_khoang_cach_diem_anh
from backend.core.image_utils import feret_calipers

# Probe on 469 VINMEC val images with ground-truth lesion masks (2026-11-23): the categorical
# descriptors carried no signal, so the served profile withholds them and keeps raw measurements.
DESCRIPTOR_VALIDATION = {
    "echogenicity_class": "ANECHOIC assigned to 1/19 simple cysts",
    "has_solid_component": "flagged in 74% of simple cysts; AUC 0.499 for theca/HGSC vs rest",
    "acoustic_pattern": "POSTERIOR_SHADOWING in 0/108 teratomas; shadow-index AUC 0.53",
    "relative_echogenicity_ratio": "AUC 0.878 for simple/serous cyst vs rest (continuous value kept)",
}


def classify_echogenicity(
    mean_intensity: float,
    std_intensity: float,
    reference_intensity: float | None = None,
) -> tuple[str, str]:
    """
    Classify ultrasound lesion internal echogenicity into standardized clinical classes.
    When reference_intensity (mean/median of surrounding normal stroma/parenchyma) is provided,
    it applies relative local contrast ratio (R = lesion / reference) to reduce vendor/gain variability:
    - ANECHOIC: Pure fluid, anechoic (R < 0.35 or mean < 30 intensity, low variance)
    - HYPOECHOIC: Low echogenicity, ground-glass or mucinous fluid (R < 0.75 or 30 - 55 intensity)
    - ISOECHOIC: Medium echogenicity, solid or cellular tissue (0.75 <= R <= 1.25 or 55 - 90 intensity)
    - HYPERECHOIC: Bright white, lipid / calcification / Rokitansky nodule (R > 1.25 or >= 90 intensity)
    - MIXED_HETEROGENEOUS: Non-uniform distribution, typical for Dermoid cysts or mixed tumors
    """
    if std_intensity >= 32.0 and mean_intensity >= 35.0:
        return "MIXED_HETEROGENEOUS", "Hồi âm hỗn hợp (dày - kém không đồng nhất)"

    # If reference tissue intensity is reliable (> 15.0 to avoid dark border division artifacts)
    if reference_intensity is not None and reference_intensity >= 15.0:
        rel_ratio = mean_intensity / reference_intensity
        if rel_ratio < 0.35 and std_intensity < 18.0:
            return "ANECHOIC", "Trống âm (dịch trong thuần nhất)"
        elif rel_ratio < 0.75:
            return "HYPOECHOIC", "Hồi âm kém (dạng kính mờ hoặc dịch đặc)"
        elif rel_ratio <= 1.25:
            return "ISOECHOIC", "Đồng hồi âm (mô đệm / phần đặc đồng nhất)"
        else:
            return "HYPERECHOIC", "Hồi âm dày / Tăng âm (thành phần mỡ, nốt vôi hoặc nốt Rokitansky)"

    # Fallback to standardized absolute intensity thresholds
    if mean_intensity < 30.0 and std_intensity < 18.0:
        return "ANECHOIC", "Trống âm (dịch trong thuần nhất)"
    elif mean_intensity < 55.0:
        return "HYPOECHOIC", "Hồi âm kém (dạng kính mờ hoặc dịch đặc)"
    elif mean_intensity < 90.0:
        return "ISOECHOIC", "Đồng hồi âm (mô đệm / phần đặc đồng nhất)"
    else:
        return "HYPERECHOIC", "Hồi âm dày / Tăng âm (thành phần mỡ, nốt vôi hoặc nốt Rokitansky)"


def classify_acoustic_pattern(shadow_index: float | None) -> tuple[str, str]:
    """
    Classify through-transmission acoustic artifacts:
    - POSTERIOR_SHADOWING: Strong sound attenuation behind dense / fibrous / lipid structures (O-RADS benign sign)
    - POSTERIOR_ENHANCEMENT: Increased brightness behind fluid (acoustic through-transmission)
    - NEUTRAL: No significant distortion
    """
    if shadow_index is None:
        return "NOT_EVALUATED", "Chưa đủ dữ liệu đánh giá bóng cản âm"
    if shadow_index <= 0.68:
        return "POSTERIOR_SHADOWING", "Có bóng cản âm sau tổn thương (Posterior acoustic shadow)"
    elif shadow_index >= 1.32:
        return "POSTERIOR_ENHANCEMENT", "Tăng âm thành sau (Acoustic enhancement - đặc trưng nang dịch)"
    else:
        return "NEUTRAL", "Không có biến đổi âm học thành sau rõ rệt"


def detect_internal_solid_components(img_gray: np.ndarray, lesion_mask: np.ndarray) -> dict[str, Any]:
    """
    Detects potential solid projections / papillary nodules inside the lesion cavity:
    Identifies hyperechoic structures (intensity >= 115) within the anechoic / hypoechoic cavity.
    """
    if lesion_mask.sum() == 0:
        return {"has_solid_component": False, "solid_component_count": 0, "solid_area_px": 0.0, "solid_fraction": 0.0}

    total_area = float(lesion_mask.sum())
    solid_mask = (lesion_mask > 0) & (img_gray >= 115)
    solid_area = float(solid_mask.sum())
    solid_fraction = round(solid_area / total_area, 3) if total_area > 0 else 0.0

    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
    clean_solid = cv2.morphologyEx(solid_mask.astype(np.uint8), cv2.MORPH_OPEN, kernel)

    contours, _ = cv2.findContours(clean_solid, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    significant_components = [cnt for cnt in contours if cv2.contourArea(cnt) >= 15]

    has_solid = len(significant_components) > 0 and solid_fraction >= 0.03
    return {
        "has_solid_component": bool(has_solid),
        "solid_component_count": len(significant_components),
        "solid_area_px": round(float(cv2.contourArea(significant_components[0])), 1) if significant_components else 0.0,
        "solid_fraction": solid_fraction,
    }


def _watershed_markers(height_px: np.ndarray, fm: np.ndarray, min_saddle_depth_px: float) -> np.ndarray:
    """One marker per basin whose peak rises at least min_saddle_depth_px above the saddle to its neighbour.

    Plain local-maximum peaks split oval regions, whose distance ridge holds many near-equal maxima.
    """
    markers = np.zeros(fm.shape, dtype=np.int32)
    ys, xs = np.nonzero(fm)
    if ys.size == 0:
        return markers
    # Reconstruction is the slow step; run it only on the mask's bounding box (+1 px of background).
    y0, y1 = max(int(ys.min()) - 1, 0), int(ys.max()) + 2
    x0, x1 = max(int(xs.min()) - 1, 0), int(xs.max()) + 2
    # Integer tenths of a pixel: skimage h-maxima is unreliable on floats.
    q = np.round(height_px[y0:y1, x0:x1] * 10).astype(np.int32)
    rec = reconstruction(np.maximum(q - int(round(min_saddle_depth_px * 10)), 0), q, method="dilation")
    plateaus = (h_maxima(rec.astype(np.int32), 1) > 0) & (fm[y0:y1, x0:x1] > 0)
    labeled_res, _ = ndi.label(plateaus, structure=np.ones((3, 3)))
    markers[y0:y1, x0:x1] = labeled_res
    return markers


LOW_SOLIDITY = 0.75  # below this a region is concave/ragged: its centroid and circle are unreliable


def _vung_tu_nhan(
    danh_sach_nhan: np.ndarray, min_area_px: int, distance: np.ndarray | None = None
) -> tuple[list[dict], list[float]]:
    """Regions of a watershed label image at least min_area_px large, with equivalent-area diameters."""
    # One pass over the label image rather than a full image scan per region.
    areas = np.bincount(danh_sach_nhan.ravel())
    raw_items: list[dict] = []
    diameters_px: list[float] = []
    for ma_nhan in range(1, len(areas)):
        area = int(areas[ma_nhan])
        if area < min_area_px:
            continue
        d_px = float(np.sqrt(4.0 * area / np.pi))
        diameters_px.append(d_px)
        ys, xs = np.nonzero(danh_sach_nhan == ma_nhan)
        x_min, x_max = int(np.min(xs)), int(np.max(xs))
        y_min, y_max = int(np.min(ys)), int(np.max(ys))
        # The centroid of a concave region can fall outside it; the distance-transform peak never does.
        if distance is not None:
            k = int(np.argmax(distance[ys, xs]))
            inner_center = [float(xs[k]), float(ys[k])]
        else:
            inner_center = [round(float(np.mean(xs)), 1), round(float(np.mean(ys)), 1)]
        hull_area = float(cv2.contourArea(cv2.convexHull(np.column_stack((xs, ys)).astype(np.int32))))
        solidity = round(min(1.0, area / hull_area), 3) if hull_area > 0 else 1.0
        crop = (danh_sach_nhan[y_min:y_max + 1, x_min:x_max + 1] == ma_nhan).astype(np.uint8)
        contours, _ = cv2.findContours(crop, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        outline = []
        if contours:
            approx = cv2.approxPolyDP(max(contours, key=cv2.contourArea), 1.0, True).reshape(-1, 2)
            outline = [[int(x) + x_min, int(y) + y_min] for x, y in approx]
        raw_items.append(
            {
                "source_label": ma_nhan,
                "outline": outline,
                "inner_center": inner_center,
                "solidity": solidity,
                "low_solidity": solidity < LOW_SOLIDITY,
                "center": [round(float(np.mean(xs)), 1), round(float(np.mean(ys)), 1)],
                "bbox": [x_min, y_min, x_max - x_min + 1, y_max - y_min + 1],
                "area_px": area,
                "diameter_px": round(d_px, 2),
            }
        )
    return raw_items, diameters_px


def _instance_label_image(labels: np.ndarray, sorted_items: list[dict]) -> np.ndarray:
    """Relabel retained watershed regions to the same spatial IDs used by items."""
    if len(sorted_items) > np.iinfo(np.uint16).max:
        raise ValueError("Too many regions for a uint16 instance mask")
    mapping = np.zeros(int(labels.max()) + 1, dtype=np.uint16)
    for instance_id, item in enumerate(sorted_items, 1):
        mapping[item["source_label"]] = instance_id
    return mapping[labels]


def _compute_stromal_ovary_ratio(follicle_mask: np.ndarray, ovary_mask: np.ndarray | None) -> dict[str, Any]:
    """Compute Stromal-to-Ovarian Area (S/A) ratio when an ovary mask is provided."""
    if ovary_mask is None:
        return {}
    ov_bin = (ovary_mask > 0).astype(np.uint8)
    ov_area = int(ov_bin.sum())
    if ov_area <= 0:
        return {"ovary_area_px": 0, "stromal_area_px": 0, "stromal_to_ovary_ratio": None}
    follicle_inside = int(((follicle_mask > 0) & (ov_bin > 0)).sum())
    stromal_area = max(0, ov_area - follicle_inside)
    return {
        "ovary_area_px": ov_area,
        "stromal_area_px": stromal_area,
        "stromal_to_ovary_ratio": round(stromal_area / ov_area, 4),
    }


def separate_and_count_follicles(
    follicle_mask: np.ndarray,
    ovary_mask: np.ndarray | None = None,
    pixel_spacing_mm: float | None = None,
    min_saddle_depth_px: float = 2.0,
    min_area_px: int = 12,
    pcos_range_mm: tuple[float, float] = (2.0, 9.0),
    return_instance_labels: bool = False,
) -> dict:
    """Tách nang dính nhau bằng Watershed và đếm nang theo tiêu chuẩn kích thước."""
    fm = (follicle_mask > 0).astype(np.uint8)
    if ovary_mask is not None:
        fm = fm & (ovary_mask > 0).astype(np.uint8)

    if fm.sum() == 0:
        return {
            "count": 0,
            "fnps": 0,
            "follicle_metric_type": "FNPS",
            "count_in_range": 0 if chuan_hoa_khoang_cach_diem_anh(pixel_spacing_mm) is not None else None,
            "diameters_px": [],
            "diameters_mm": None,
            "items": [],
            "analysis_status": "SUCCEEDED",
            "region_semantics": "UNCONFIRMED",
            "diameter_method": "equivalent_area_diameter",
            "cluster_separated": False,
            "cluster_separation_count": 0,
            **({"instance_labels_np": np.zeros(fm.shape, dtype=np.uint16)} if return_instance_labels else {}),
        }

    # Initial connected components before watershed separation
    _, num_initial_components = ndi.label(fm > 0)

    # Distance Transform
    distance: np.ndarray = np.asarray(ndi.distance_transform_edt(fm), dtype=np.float32)
    # Every connected component has a regional maximum, so each one receives a marker.
    markers_arr = _watershed_markers(distance, fm, min_saddle_depth_px)
    danh_sach_nhan = watershed(-distance, markers_arr, mask=fm)
    raw_items, diameters_px = _vung_tu_nhan(danh_sach_nhan, min_area_px, distance)

    # Sort items spatially in top-to-bottom, left-to-right order for readable 1..N labeling
    raw_items.sort(key=lambda item: (round(item["center"][1] / 30.0), item["center"][0]))
    diameters_px = [float(np.sqrt(4.0 * item["area_px"] / np.pi)) for item in raw_items]

    cluster_separated = bool(len(diameters_px) > 1 and len(diameters_px) > num_initial_components)
    cluster_separation_count = max(0, len(diameters_px) - num_initial_components)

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

        items.append(
            {
                "id": item_id,
                "center": raw["center"],
                "bbox": raw["bbox"],
                "area_px": raw["area_px"],
                "diameter_px": d_px,
                "diameter_mm": d_mm,
                "in_pcos_range": in_pcos,
                "viewer_center": raw["center"],
                "viewer_radius": round(d_px / 2.0, 1),
                "inner_center": raw["inner_center"],
                "outline": raw["outline"],
                "solidity": raw["solidity"],
                "low_solidity": raw["low_solidity"],
            }
        )

    out = {
        "count": len(diameters_px),
        "fnps": len(diameters_px),
        "follicle_metric_type": "FNPS",
        "diameters_px": diameters_px,
        "items": items,
        "analysis_status": "SUCCEEDED",
        "region_semantics": "UNCONFIRMED",
        "diameter_method": "equivalent_area_diameter",
        "cluster_separated": cluster_separated,
        "cluster_separation_count": cluster_separation_count,
        **_compute_stromal_ovary_ratio(fm, ovary_mask),
        **({"instance_labels_np": _instance_label_image(danh_sach_nhan, raw_items)} if return_instance_labels else {}),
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
    min_saddle_depth_px: float = 2.0,
    min_area_px: int = 12,
    pcos_range_mm: tuple[float, float] = (2.0, 9.0),
    sobel_ksize: int = 3,
    gradient_weight: float = 0.6,
    distance_weight: float = 0.4,
    enable_clahe: bool = False,
    clahe_clip_limit: float = 2.0,
    clahe_grid_size: tuple[int, int] = (8, 8),
    return_instance_labels: bool = False,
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
            min_saddle_depth_px=min_saddle_depth_px,
            min_area_px=min_area_px,
            pcos_range_mm=pcos_range_mm,
            return_instance_labels=return_instance_labels,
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
            "fnps": 0,
            "follicle_metric_type": "FNPS",
            "count_in_range": 0 if chuan_hoa_khoang_cach_diem_anh(pixel_spacing_mm) is not None else None,
            "diameters_px": [],
            "diameters_mm": None,
            "items": [],
            "analysis_status": "SUCCEEDED",
            "region_semantics": "UNCONFIRMED",
            "diameter_method": "equivalent_area_diameter",
            "cluster_separated": False,
            "cluster_separation_count": 0,
            "gradient_guided": True,
            "method": "gradient_watershed",
            **({"instance_labels_np": np.zeros(fm.shape, dtype=np.uint16)} if return_instance_labels else {}),
        }

    # Initial connected components before gradient-watershed separation
    _, num_initial_components = ndi.label(fm > 0)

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

    # Seed from mask geometry so intensity speckle cannot create new regions.
    markers_arr = _watershed_markers(distance, fm, min_saddle_depth_px)

    # Watershed topography: ridges along gradients (septa), basins at distance peaks
    topo = (gradient_weight * grad_norm) - (distance_weight * dist_norm)
    danh_sach_nhan = watershed(topo, markers_arr, mask=fm)
    raw_items, diameters_px = _vung_tu_nhan(danh_sach_nhan, min_area_px, distance)

    raw_items.sort(key=lambda item: (round(item["center"][1] / 30.0), item["center"][0]))
    diameters_px = [float(np.sqrt(4.0 * item["area_px"] / np.pi)) for item in raw_items]

    cluster_separated = bool(len(diameters_px) > 1 and len(diameters_px) > num_initial_components)
    cluster_separation_count = max(0, len(diameters_px) - num_initial_components)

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

        items.append(
            {
                "id": item_id,
                "center": raw["center"],
                "bbox": raw["bbox"],
                "area_px": raw["area_px"],
                "diameter_px": d_px,
                "diameter_mm": d_mm,
                "in_pcos_range": in_pcos,
                "viewer_center": raw["center"],
                "viewer_radius": round(d_px / 2.0, 1),
                "inner_center": raw["inner_center"],
                "outline": raw["outline"],
                "solidity": raw["solidity"],
                "low_solidity": raw["low_solidity"],
            }
        )

    out = {
        "count": len(diameters_px),
        "fnps": len(diameters_px),
        "follicle_metric_type": "FNPS",
        "diameters_px": diameters_px,
        "items": items,
        "analysis_status": "SUCCEEDED",
        "region_semantics": "UNCONFIRMED",
        "diameter_method": "equivalent_area_diameter",
        "cluster_separated": cluster_separated,
        "cluster_separation_count": cluster_separation_count,
        "gradient_guided": True,
        "method": "gradient_watershed",
        **_compute_stromal_ovary_ratio(fm, ovary_mask),
        **({"instance_labels_np": _instance_label_image(danh_sach_nhan, raw_items)} if return_instance_labels else {}),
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

    def extract_features(
        self, img_gray: np.ndarray, binary_mask: np.ndarray, pixel_spacing_mm: float | None = None
    ) -> dict:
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
                    "internal_median_intensity": 0.0,
                    "echogenicity_class": None,
                    "echogenicity_label": None,
                    "posterior_shadow_index": None,
                    "acoustic_pattern": None,
                    "acoustic_pattern_label": None,
                    "internal_solid_components": {
                        "has_solid_component": False,
                        "solid_component_count": 0,
                        "solid_area_px": 0.0,
                        "solid_fraction": 0.0,
                    },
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
        d1_px, d2_px, _, _ = feret_calipers(main_cnt)
        d1_mm = round(d1_px * spacing, 1) if spacing is not None else None
        d2_mm = round(d2_px * spacing, 1) if spacing is not None else None
        area_cm2 = round(area_px * (spacing**2) / 100.0, 2) if spacing is not None else None
        perimeter_px = cv2.arcLength(main_cnt, True)
        perimeter_mm = round(perimeter_px * spacing, 1) if spacing is not None else None

        circularity = round((4 * np.pi * area_px) / (perimeter_px**2), 3) if perimeter_px > 0 else 0.0
        hull = cv2.convexHull(main_cnt)
        hull_area = cv2.contourArea(hull)
        solidity = round(area_px / hull_area, 3) if hull_area > 0 else 0.0

        # Pixel Intensity Statistics inside Lesion
        diem_anh_ton_thuong = img_gray[mat_na > 0]
        mean_val = float(np.mean(diem_anh_ton_thuong))
        std_val = float(np.std(diem_anh_ton_thuong))
        median_val = float(np.median(diem_anh_ton_thuong))

        # Local background reference: perilesional parenchymal ring (dilation 15px minus lesion)
        kernel_peri = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (15, 15))
        dilated_mask = cv2.dilate(mat_na.astype(np.uint8), kernel_peri, iterations=1)
        ring_mask = (dilated_mask > 0) & (mat_na == 0)
        reference_intensity: float | None = None
        if np.any(ring_mask):
            peri_pixels = img_gray[ring_mask]
            if peri_pixels.size >= 25:
                reference_intensity = float(np.median(peri_pixels))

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
            lateral_left = img_gray[below_y_start:below_y_end, max(0, x - 30) : x] if x > 30 else np.array([])
            lateral_right = (
                img_gray[below_y_start:below_y_end, x + bw : min(w, x + bw + 30)] if x + bw + 30 < w else np.array([])
            )

            lat_pixels = []
            if lateral_left.size > 0:
                lat_pixels.append(np.mean(lateral_left))
            if lateral_right.size > 0:
                lat_pixels.append(np.mean(lateral_right))

            if lat_pixels and np.mean(lat_pixels) > 0:
                shadow_index = round(float(np.mean(below_region)) / float(np.mean(lat_pixels)), 2)

        # Raw solid-pixel measurements are kept; the yes/no claim is withheld (see DESCRIPTOR_VALIDATION).
        solid_components = {**detect_internal_solid_components(img_gray, mat_na), "has_solid_component": None}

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
                "reference_tissue_intensity": round(reference_intensity, 1) if reference_intensity is not None else None,
                "relative_echogenicity_ratio": round(mean_val / reference_intensity, 2)
                if reference_intensity is not None and reference_intensity > 0
                else None,
                "posterior_shadow_index": shadow_index,
                "echogenicity_class": None,
                "echogenicity_label": None,
                "acoustic_pattern": "NOT_EVALUATED",
                "acoustic_pattern_label": None,
                "internal_solid_components": solid_components,
                "descriptor_status": "WITHHELD_NOT_VALIDATED",
                "descriptor_validation": DESCRIPTOR_VALIDATION,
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
                "internal_median_intensity": 0.0,
                "echogenicity_class": None,
                "echogenicity_label": None,
                "posterior_shadow_index": None,
                "acoustic_pattern": None,
                "acoustic_pattern_label": None,
                "internal_solid_components": {
                    "has_solid_component": False,
                    "solid_component_count": 0,
                    "solid_area_px": 0.0,
                    "solid_fraction": 0.0,
                },
            },
            "cdss_classification": self._not_evaluated_cdss(),
        }
