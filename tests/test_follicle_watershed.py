import cv2
import numpy as np

from backend.services.morphology_extractor import separate_and_count_follicles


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
    res = separate_and_count_follicles(mat_na, min_distance_px=8)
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
    res = separate_and_count_follicles(mat_na, pixel_spacing_mm=0.25, min_distance_px=6)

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
