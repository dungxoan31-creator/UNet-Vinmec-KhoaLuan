import cv2
import numpy as np
import pytest

from backend.services.morphology_extractor import separate_and_count_follicles, separate_and_count_follicles_gradient


def test_separate_and_count_follicles_empty():
    mat_na_rong = np.zeros((512, 512), dtype=np.uint8)
    res = separate_and_count_follicles(mat_na_rong)
    assert res["count"] == 0
    assert res["count_in_range"] is None
    assert res["diameters_px"] == []
    assert res["diameters_mm"] is None


def test_separate_and_count_follicles_single():
    mat_na = np.zeros((512, 512), dtype=np.uint8)
    # Circle center (200, 200), radius 10 -> diameter ~ 20px
    cv2.circle(mat_na, (200, 200), 10, 1, -1)

    res = separate_and_count_follicles(mat_na, pixel_spacing_mm=0.2)
    assert res["count"] == 1
    assert len(res["diameters_px"]) == 1
    # Diameter ~ 20px
    assert 18.0 <= res["diameters_px"][0] <= 22.0
    # In mm: 20px * 0.2 = 4.0 mm
    assert 3.6 <= res["diameters_mm"][0] <= 4.4
    # 4.0 mm is in range [2.0, 9.0]
    assert res["count_in_range"] == 1


def test_separate_and_count_follicles_touching_split():
    mat_na = np.zeros((512, 512), dtype=np.uint8)
    # Two touching circles: center1 (200, 200) r=14, center2 (200, 224) r=14 (distance=24 < 28, overlapping)
    cv2.circle(mat_na, (200, 200), 14, 1, -1)
    cv2.circle(mat_na, (200, 224), 14, 1, -1)

    # Standard connectedComponents would see 1 component
    num_cc, _ = cv2.connectedComponents(mat_na)
    assert num_cc == 2  # background + 1 merged blob

    # Watershed separation must split them into 2 distinct follicles!
    res = separate_and_count_follicles(mat_na)
    assert res["count"] == 2
    assert len(res["diameters_px"]) == 2


def test_separate_and_count_follicles_ovary_mask_boundary():
    mat_na_nang_noan = np.zeros((512, 512), dtype=np.uint8)
    # One follicle inside ovary (150, 150), one follicle outside ovary (350, 350)
    cv2.circle(mat_na_nang_noan, (150, 150), 10, 1, -1)
    cv2.circle(mat_na_nang_noan, (350, 350), 10, 1, -1)

    mat_na_buong_trung = np.zeros((512, 512), dtype=np.uint8)
    cv2.circle(mat_na_buong_trung, (150, 150), 40, 1, -1)

    res = separate_and_count_follicles(mat_na_nang_noan, ovary_mask=mat_na_buong_trung)
    assert res["count"] == 1


def test_border_component_keeps_marker_when_an_interior_component_exists():
    mat_na = np.zeros((64, 64), dtype=np.uint8)
    cv2.circle(mat_na, (2, 20), 2, 1, -1)
    cv2.circle(mat_na, (32, 32), 6, 1, -1)

    result = separate_and_count_follicles(mat_na)

    assert cv2.connectedComponents(mat_na)[0] - 1 == 2
    assert result["count"] == 2


def test_separate_and_count_follicles_items_metadata():
    mat_na = np.zeros((512, 512), dtype=np.uint8)
    # Circle 1: center (150, 150), radius 10 -> ~20px
    # Circle 2: center (150, 172), radius 10 -> ~20px (touching, distance 22 < 20)
    # Circle 3: center (300, 300), radius 15 -> ~30px
    cv2.circle(mat_na, (150, 150), 10, 1, -1)
    cv2.circle(mat_na, (150, 172), 10, 1, -1)
    cv2.circle(mat_na, (300, 300), 15, 1, -1)

    # With pixel spacing = 0.25 mm/px:
    # 20px * 0.25 = 5.0 mm (in PCOS range [2.0, 9.0])
    # 30px * 0.25 = 7.5 mm (in PCOS range [2.0, 9.0])
    res = separate_and_count_follicles(mat_na, pixel_spacing_mm=0.25)

    assert res["count"] == 3
    assert "items" in res
    items = res["items"]
    assert len(items) == 3

    # Check structure of each item
    for idx, item in enumerate(items):
        assert item["id"] == idx + 1
        assert "center" in item and len(item["center"]) == 2
        assert "bbox" in item and len(item["bbox"]) == 4
        assert item["area_px"] > 0
        assert item["diameter_px"] > 0
        assert item["diameter_mm"] is not None
        assert item["in_pcos_range"] is True
        assert "viewer_center" in item
        assert "viewer_radius" in item


def _ellipse(axes, angle):
    mat_na = np.zeros((256, 256), dtype=np.uint8)
    cv2.ellipse(mat_na, (128, 128), axes, angle, 0, 360, 1, -1)
    return mat_na



@pytest.mark.parametrize("angle", [0, 15, 30, 45, 60, 80])
@pytest.mark.parametrize("axes", [(40, 10), (60, 12), (100, 8)])
@pytest.mark.parametrize("counter", ["baseline", "gradient_flat_image"])
def test_single_elongated_region_is_one_candidate(axes, angle, counter):
    # Distance-transform ridges of oval regions have many near-equal maxima; they are one region.
    mat_na = _ellipse(axes, angle)
    if counter == "baseline":
        res = separate_and_count_follicles(mat_na)
    else:
        res = separate_and_count_follicles_gradient(mat_na, img_gray=np.full(mat_na.shape, 40, np.uint8))
    assert res["count"] == 1


def test_rectangle_region_is_one_candidate():
    mat_na = np.zeros((256, 256), dtype=np.uint8)
    mat_na[100:140, 60:200] = 1
    assert separate_and_count_follicles(mat_na)["count"] == 1


@pytest.mark.parametrize(
    "circles, expected",
    [
        ([((128, 100), 10), ((128, 116), 10)], 2),
        ([((100, 128), 20), ((135, 128), 20)], 2),
        ([((100, 100), 13), ((124, 100), 13), ((112, 121), 13)], 3),
        ([((128, 128), 30), ((128, 168), 12)], 2),
    ],
)
def test_overlapping_circles_still_split(circles, expected):
    mat_na = np.zeros((256, 256), dtype=np.uint8)
    for center, radius in circles:
        cv2.circle(mat_na, center, radius, 1, -1)
    assert separate_and_count_follicles(mat_na)["count"] == expected


def test_inner_center_stays_inside_concave_region_and_flags_low_solidity():
    mat_na = np.zeros((100, 100), dtype=np.uint8)
    mat_na[20:80, 20:35] = 1  # C shape: the centroid lies in the empty opening
    mat_na[20:35, 20:80] = 1
    mat_na[65:80, 20:80] = 1
    item = separate_and_count_follicles(mat_na)["items"][0]
    cx, cy = (int(v) for v in item["center"])
    ix, iy = (int(v) for v in item["inner_center"])
    assert mat_na[cy, cx] == 0
    assert mat_na[iy, ix] == 1
    assert item["low_solidity"] is True


def test_round_region_is_not_low_solidity():
    mat_na = np.zeros((100, 100), dtype=np.uint8)
    cv2.circle(mat_na, (50, 50), 12, 1, -1)
    item = separate_and_count_follicles(mat_na)["items"][0]
    assert item["low_solidity"] is False
    assert abs(item["inner_center"][0] - 50) <= 1 and abs(item["inner_center"][1] - 50) <= 1


def test_outline_hugs_region_boundary():
    mat_na = np.zeros((100, 100), dtype=np.uint8)
    cv2.ellipse(mat_na, (50, 50), (20, 8), 0, 0, 360, 1, -1)
    outline = np.array(separate_and_count_follicles(mat_na)["items"][0]["outline"])
    assert len(outline) >= 3
    assert all(mat_na[y, x] == 1 for x, y in outline)  # vertices lie on the region
    assert outline[:, 0].min() == 30 and outline[:, 0].max() == 70
