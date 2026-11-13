"""Test suite for P3: ENL and EPI metrics on denoised ultrasound streams."""

import numpy as np
import pytest

from backend.services.preprocessor import UltrasoundPreprocessor


@pytest.fixture
def preprocessor():
    return UltrasoundPreprocessor()


@pytest.fixture
def synthetic_ultrasound():
    # 300x400 ultrasound-like image: dark background with a brighter noisy oval lesion
    np.random.seed(42)
    img = np.random.normal(30, 8, (300, 400)).astype(np.float32)
    y, x = np.ogrid[:300, :400]
    # Ellipse center (150, 200), radii 60 and 80
    mat_na_ton_thuong = ((y - 150) ** 2) / (60**2) + ((x - 200) ** 2) / (80**2) <= 1.0
    img[mat_na_ton_thuong] = np.random.normal(120, 25, img[mat_na_ton_thuong].shape)
    return np.clip(img, 0, 255).astype(np.uint8)


def test_lee_filter_computes_enl_and_epi(preprocessor, synthetic_ultrasound):
    _, _, transform_params, iqa_report = preprocessor.preprocess_for_inference(
        synthetic_ultrasound,
        denoise_method="lee",
    )

    enl = iqa_report.get("denoise_enl")
    epi = iqa_report.get("denoise_epi")

    assert enl is not None, "denoise_enl should be recorded for Lee filter"
    assert epi is not None, "denoise_epi should be recorded for Lee filter"
    assert isinstance(enl, float)
    assert isinstance(epi, float)
    assert enl > 0.0
    assert -1.0 <= epi <= 1.0
    assert transform_params.get("denoise_enl") == enl
    assert transform_params.get("denoise_epi") == epi


def test_srad_filter_computes_enl_and_epi(preprocessor, synthetic_ultrasound):
    _, _, transform_params, iqa_report = preprocessor.preprocess_for_inference(
        synthetic_ultrasound,
        denoise_method="srad",
    )

    enl = iqa_report.get("denoise_enl")
    epi = iqa_report.get("denoise_epi")

    assert enl is not None, "denoise_enl should be recorded for SRAD filter"
    assert epi is not None, "denoise_epi should be recorded for SRAD filter"
    assert isinstance(enl, float)
    assert isinstance(epi, float)
    assert enl > 0.0
    assert -1.0 <= epi <= 1.0
    assert transform_params.get("denoise_enl") == enl
    assert transform_params.get("denoise_epi") == epi


def test_disabled_denoise_emits_none(preprocessor, synthetic_ultrasound):
    _, _, transform_params, iqa_report = preprocessor.preprocess_for_inference(
        synthetic_ultrasound,
        denoise_method="none",
    )

    assert iqa_report.get("denoise_enl") is None
    assert iqa_report.get("denoise_epi") is None
    assert transform_params.get("denoise_enl") is None
    assert transform_params.get("denoise_epi") is None


def test_degenerate_images_handled_gracefully(preprocessor):
    # All black image
    black_img = np.zeros((200, 200), dtype=np.uint8)
    _, _, transform_black, iqa_black = preprocessor.preprocess_for_inference(
        black_img,
        denoise_method="lee",
    )
    assert "denoise_enl" in iqa_black
    assert "denoise_epi" in iqa_black

    # All white image
    white_img = np.full((200, 200), 255, dtype=np.uint8)
    _, _, transform_white, iqa_white = preprocessor.preprocess_for_inference(
        white_img,
        denoise_method="srad",
    )
    assert "denoise_enl" in iqa_white
    assert "denoise_epi" in iqa_white
