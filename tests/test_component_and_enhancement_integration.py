"""Comprehensive verification tests for:
1. Multi-component / echogenicity & acoustic pattern classification (A2)
2. Internal solid component / papillary projection detection (A2)
3. Ultrasound domain augmentation & acoustic simulation (A3)
4. Watershed follicle cluster separation tracking (B1)
5. MorphologicalFeatureExtractor acoustic profile integration
"""

import numpy as np

from backend.services.morphology_extractor import (
    MorphologicalFeatureExtractor,
    classify_acoustic_pattern,
    classify_echogenicity,
    detect_internal_solid_components,
    separate_and_count_follicles,
    separate_and_count_follicles_gradient,
)
from backend.services.ultrasound_enhancement import UltrasoundAugmenter

# ==============================================================================
# 1. ECHOGENICITY & ACOUSTIC PATTERN CLASSIFICATION
# ==============================================================================


def test_classify_echogenicity_classes():
    # Anechoic (pure cyst fluid)
    cls, label = classify_echogenicity(mean_intensity=20.0, std_intensity=10.0)
    assert cls == "ANECHOIC"
    assert "Trống âm" in label

    # Hypoechoic (ground glass / endometrioma / mucinous)
    cls, label = classify_echogenicity(mean_intensity=45.0, std_intensity=12.0)
    assert cls == "HYPOECHOIC"
    assert "Hồi âm kém" in label

    # Isoechoic (solid ovarian stroma)
    cls, label = classify_echogenicity(mean_intensity=70.0, std_intensity=15.0)
    assert cls == "ISOECHOIC"
    assert "Đồng hồi âm" in label

    # Hyperechoic (dermoid fat / calcification / bone)
    cls, label = classify_echogenicity(mean_intensity=110.0, std_intensity=20.0)
    assert cls == "HYPERECHOIC"
    assert "Hồi âm dày" in label

    # Mixed Heterogeneous (dermoid with hair/fluid or mixed tumor)
    cls, label = classify_echogenicity(mean_intensity=65.0, std_intensity=40.0)
    assert cls == "MIXED_HETEROGENEOUS"
    assert "hỗn hợp" in label


def test_classify_acoustic_pattern():
    # None input
    pat, label = classify_acoustic_pattern(None)
    assert pat == "NOT_EVALUATED"

    # Posterior shadowing (calcification / dermoid sign in O-RADS)
    pat, label = classify_acoustic_pattern(0.55)
    assert pat == "POSTERIOR_SHADOWING"
    assert "bóng cản âm" in label

    # Posterior enhancement (simple cyst / thin fluid through-transmission)
    pat, label = classify_acoustic_pattern(1.50)
    assert pat == "POSTERIOR_ENHANCEMENT"
    assert "Tăng âm thành sau" in label

    # Neutral
    pat, label = classify_acoustic_pattern(1.05)
    assert pat == "NEUTRAL"
    assert "Không có biến đổi" in label


# ==============================================================================
# 2. INTERNAL SOLID COMPONENT DETECTION
# ==============================================================================


def test_detect_internal_solid_components_empty():
    img = np.zeros((100, 100), dtype=np.uint8)
    mask = np.zeros((100, 100), dtype=np.uint8)
    res = detect_internal_solid_components(img, mask)
    assert res["has_solid_component"] is False
    assert res["solid_component_count"] == 0
    assert res["solid_area_px"] == 0.0


def test_detect_internal_solid_components_pure_fluid():
    img = np.full((120, 120), 25, dtype=np.uint8)  # anechoic
    mask = np.zeros((120, 120), dtype=np.uint8)
    mask[30:90, 30:90] = 1  # 60x60 = 3600 px lesion

    res = detect_internal_solid_components(img, mask)
    assert res["has_solid_component"] is False
    assert res["solid_component_count"] == 0
    assert res["solid_fraction"] == 0.0


def test_detect_internal_solid_components_with_papillary_projection():
    img = np.full((150, 150), 20, dtype=np.uint8)
    mask = np.zeros((150, 150), dtype=np.uint8)
    mask[25:125, 25:125] = 1  # 100x100 = 10000 px cavity

    # Add hyperechoic nodule (intensity 140, 20x20 = 400 px > 15 px, 4% > 3%)
    img[50:70, 50:70] = 140

    res = detect_internal_solid_components(img, mask)
    assert res["has_solid_component"] is True
    assert res["solid_component_count"] >= 1
    assert res["solid_fraction"] >= 0.03
    assert res["solid_area_px"] >= 15.0


# ==============================================================================
# 3. WATERSHED FOLLICLE CLUSTER SEPARATION
# ==============================================================================


def test_follicle_cluster_separation_tracking():
    # Create two touching circular follicles forming 1 connected component
    mask = np.zeros((120, 120), dtype=np.uint8)

    # Draw two adjacent circles with overlapping edge
    import cv2

    cv2.circle(mask, (45, 60), 20, 1, -1)
    cv2.circle(mask, (75, 60), 20, 1, -1)

    # Standard separate_and_count_follicles
    res_std = separate_and_count_follicles(mask, min_saddle_depth_px=1.5, min_area_px=10)
    assert res_std["count"] == 2
    assert res_std["cluster_separated"] is True
    assert res_std["cluster_separation_count"] == 1  # 2 - 1 = 1 separated

    # Empty mask
    empty_mask = np.zeros((100, 100), dtype=np.uint8)
    res_empty = separate_and_count_follicles(empty_mask)
    assert res_empty["count"] == 0
    assert res_empty["cluster_separated"] is False
    assert res_empty["cluster_separation_count"] == 0


def test_follicle_gradient_guided_cluster_separation():
    # Synthetic grayscale image with dark cyst centers and bright septum
    img_gray = np.full((120, 120), 100, dtype=np.uint8)
    mask = np.zeros((120, 120), dtype=np.uint8)

    import cv2

    cv2.circle(mask, (40, 60), 22, 1, -1)
    cv2.circle(mask, (80, 60), 22, 1, -1)

    # Cyst cavities are dark (20)
    img_gray[mask > 0] = 20
    # Septum between them is brighter (80)
    img_gray[40:80, 58:62] = 80

    res_grad = separate_and_count_follicles_gradient(
        follicle_mask=mask,
        img_gray=img_gray,
        min_saddle_depth_px=1.0,
        min_area_px=10,
    )
    assert res_grad["gradient_guided"] is True
    assert res_grad["count"] >= 2
    assert res_grad["cluster_separated"] is True
    assert res_grad["cluster_separation_count"] >= 1


# ==============================================================================
# 4. ULTRASOUND DOMAIN AUGMENTER & ACOUSTIC SIMULATION
# ==============================================================================


def test_ultrasound_augmenter_speckle_noise():
    img = np.full((100, 100), 120, dtype=np.uint8)
    noisy = UltrasoundAugmenter.add_speckle_noise(img, variance=0.05, seed=42)

    assert noisy.shape == img.shape
    assert noisy.dtype == np.uint8
    # Noise should induce non-zero variance
    assert float(np.std(noisy)) > 5.0
    # Zero variance returns exact copy
    no_noise = UltrasoundAugmenter.add_speckle_noise(img, variance=0.0)
    np.testing.assert_array_equal(img, no_noise)


def test_ultrasound_augmenter_acoustic_shadow():
    img = np.full((120, 120), 150, dtype=np.uint8)
    shadowed = UltrasoundAugmenter.simulate_acoustic_shadow(
        img,
        shadow_x_range=(40, 80),
        start_y=60,
        attenuation_factor=0.30,
    )

    assert shadowed.shape == img.shape
    assert shadowed.dtype == np.uint8

    # Top region above start_y remains unchanged
    np.testing.assert_array_equal(shadowed[:55, :], img[:55, :])

    # Bottom shadow region (y > 70, x between 45 and 75) should be noticeably darker
    shadow_val = np.mean(shadowed[80:110, 45:75])
    lateral_val = np.mean(shadowed[80:110, 10:35])
    assert shadow_val < lateral_val * 0.55


def test_ultrasound_augmenter_acoustic_enhancement():
    img = np.full((120, 120), 80, dtype=np.uint8)
    enhanced = UltrasoundAugmenter.simulate_acoustic_enhancement(
        img,
        enhancement_x_range=(40, 80),
        start_y=50,
        boost_factor=1.40,
    )

    assert enhanced.shape == img.shape
    # Enhanced region should be brighter than lateral background
    enh_val = np.mean(enhanced[70:100, 45:75])
    lateral_val = np.mean(enhanced[70:100, 10:35])
    assert enh_val > lateral_val * 1.20


def test_ultrasound_augmenter_gain_variation():
    img = np.full((50, 50), 100, dtype=np.uint8)
    boosted = UltrasoundAugmenter.simulate_gain_variation(img, gain_factor=1.2, bias=10.0)
    assert np.all(boosted == 130)


def test_ultrasound_augmenter_denoising_benchmark():
    img = np.full((80, 80), 100, dtype=np.uint8)
    noisy = UltrasoundAugmenter.add_speckle_noise(img, variance=0.04, seed=42)
    stats = UltrasoundAugmenter.evaluate_denoising_performance(noisy, img)

    assert "edge_preservation_index" in stats
    assert "enl_original" in stats
    assert "enl_denoised" in stats
    assert "snr_gain_db" in stats
    assert "psnr_db" in stats
    assert "ssim" in stats


# ==============================================================================
# 5. MORPHOLOGICAL FEATURE EXTRACTOR INTEGRATION
# ==============================================================================


def test_morphology_extractor_acoustic_profile_integration():
    extractor = MorphologicalFeatureExtractor()

    # Case 1: Empty mask
    img_gray = np.full((100, 100), 50, dtype=np.uint8)
    empty_mask = np.zeros((100, 100), dtype=np.uint8)
    res_empty = extractor.extract_features(img_gray, empty_mask)

    assert res_empty["has_lesion"] is False
    profile_empty = res_empty["acoustic_profile"]
    assert profile_empty["echogenicity_class"] is None
    assert profile_empty["internal_solid_components"]["has_solid_component"] is False

    # Case 2: Anechoic cyst with posterior enhancement
    # Create anechoic cyst (intensity 15)
    img_cyst = np.full((160, 160), 60, dtype=np.uint8)
    mask_cyst = np.zeros((160, 160), dtype=np.uint8)
    mask_cyst[30:90, 40:120] = 1
    img_cyst[mask_cyst > 0] = 15

    # Posterior enhancement region below cyst (brighter than lateral 60)
    img_cyst[90:130, 40:120] = 110

    res_cyst = extractor.extract_features(img_cyst, mask_cyst, pixel_spacing_mm=0.1)
    assert res_cyst["has_lesion"] is True
    profile = res_cyst["acoustic_profile"]

    assert profile["echogenicity_class"] == "ANECHOIC"
    assert "Trống âm" in profile["echogenicity_label"]
    assert profile["posterior_shadow_index"] is not None
    assert profile["posterior_shadow_index"] > 1.2
    assert profile["acoustic_pattern"] == "POSTERIOR_ENHANCEMENT"
    assert profile["internal_solid_components"]["has_solid_component"] is False
