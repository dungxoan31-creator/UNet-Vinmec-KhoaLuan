import numpy as np
import pytest

from backend.services.segmentation_candidates import xay_dung_ung_vien_mat_na


def candidate(mask, **overrides):
    parameters = {
        "min_component_area": 0,
        "closing_kernel_size": 0,
        "fill_holes": False,
        "smoothing_kernel_size": None,
    }
    parameters.update(overrides)
    return xay_dung_ung_vien_mat_na(mask, **parameters)


def test_component_filter_uses_explicit_area():
    mat_na = np.zeros((512, 512), dtype=np.uint8)
    mat_na[100:110, 100:110] = 1
    mat_na[300, 300:302] = 1

    result = candidate(mat_na, min_component_area=3)

    assert result[100:110, 100:110].sum() == 100
    assert result[300, 300:302].sum() == 0
    assert result.sum() == 100


def test_hole_fill_is_opt_in():
    mat_na = np.zeros((512, 512), dtype=np.uint8)
    mat_na[100:111, 100:111] = 1
    mat_na[105, 105] = 0

    unchanged = candidate(mat_na, fill_holes=False)
    filled = candidate(mat_na, fill_holes=True)

    assert unchanged[105, 105] == 0
    assert filled[105, 105] == 1
    assert unchanged.sum() == 120
    assert filled.sum() == 121


def test_closing_is_disabled_at_zero():
    mat_na = np.zeros((512, 512), dtype=np.uint8)
    mat_na[100:111, 100:111] = 1
    mat_na[105, 105] = 0

    result = candidate(mat_na, closing_kernel_size=0)

    np.testing.assert_array_equal(result, mat_na)


def test_border_component_is_preserved():
    mat_na = np.zeros((512, 512), dtype=np.uint8)
    mat_na[0:2, 0:2] = 1
    mat_na[20:22, 20:22] = 1

    result = candidate(mat_na, min_component_area=5)

    assert result[0:2, 0:2].sum() == 4
    assert result[20:22, 20:22].sum() == 0
    assert result.sum() == 4


@pytest.mark.parametrize("value", [0, 1])
def test_empty_and_full_masks_are_noops(value):
    mat_na = np.full((512, 512), value, dtype=np.uint8)

    result = candidate(
        mat_na,
        min_component_area=262144,
        closing_kernel_size=3,
        fill_holes=True,
        smoothing_kernel_size=3,
    )

    np.testing.assert_array_equal(result, mat_na)
    assert result.dtype == np.uint8
    assert not np.shares_memory(result, mat_na)


@pytest.mark.parametrize(
    "mask",
    [
        np.zeros((511, 512), dtype=np.uint8),
        np.zeros((512, 512, 1), dtype=np.uint8),
        np.full((512, 512), 2, dtype=np.uint8),
        np.full((512, 512), np.nan, dtype=np.float32),
        np.full((512, 512), np.inf, dtype=np.float32),
        np.full((512, 512), "0", dtype=object),
    ],
)
def test_invalid_shape_or_values_raise(mask):
    with pytest.raises(ValueError):
        candidate(mask)


@pytest.mark.parametrize(
    "parameters",
    [
        {"min_component_area": -1},
        {"min_component_area": 262145},
        {"min_component_area": True},
        {"closing_kernel_size": 1},
        {"closing_kernel_size": 2},
        {"closing_kernel_size": 32},
        {"closing_kernel_size": True},
        {"fill_holes": 1},
        {"smoothing_kernel_size": 1},
        {"smoothing_kernel_size": 2},
        {"smoothing_kernel_size": 33},
        {"smoothing_kernel_size": True},
    ],
)
def test_invalid_shape_or_values_raise_for_parameters(parameters):
    mat_na = np.zeros((512, 512), dtype=np.uint8)
    with pytest.raises(ValueError):
        candidate(mat_na, **parameters)


def test_input_is_not_mutated():
    mat_na = np.zeros((512, 512), dtype=np.uint8)
    mat_na[100:111, 100:111] = 1
    mat_na[105, 105] = 0
    original = mat_na.copy()

    result = candidate(
        mat_na,
        min_component_area=2,
        closing_kernel_size=3,
        fill_holes=True,
        smoothing_kernel_size=3,
    )

    np.testing.assert_array_equal(mat_na, original)
    assert result.dtype == np.uint8
    assert result.shape == (512, 512)
    assert not np.shares_memory(result, mat_na)
