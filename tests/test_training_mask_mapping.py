from pathlib import Path

import numpy as np
import pytest

from ai_training.mask_mapping import load_verified_mask


def _touch(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"fixture")
    return path


def test_prefers_binary_mask_after_sha256_equivalence_check(tmp_path):
    source_path = _touch(tmp_path / "42.PNG")
    binary_path = _touch(tmp_path / "42_binary.PNG")
    decoded = {
        source_path: np.array([[0, 255], [0, 255]], dtype=np.uint8),
        binary_path: np.array([[0, 1], [0, 1]], dtype=np.uint8),
    }

    selected_path, mask = load_verified_mask(source_path, lambda path: decoded[Path(path)])

    assert selected_path == binary_path
    assert mask.dtype == np.uint8
    assert set(np.unique(mask)) == {0, 1}


def test_rejects_non_equivalent_binary_variant(tmp_path):
    source_path = _touch(tmp_path / "42.PNG")
    binary_path = _touch(tmp_path / "42_binary.PNG")
    decoded = {
        source_path: np.array([[0, 255], [0, 255]], dtype=np.uint8),
        binary_path: np.array([[0, 1], [0, 0]], dtype=np.uint8),
    }

    with pytest.raises(ValueError, match="not binary-equivalent"):
        load_verified_mask(source_path, lambda path: decoded[Path(path)])


def test_rejects_mask_values_outside_dataset_contract(tmp_path):
    source_path = _touch(tmp_path / "42.PNG")

    with pytest.raises(ValueError, match="non-binary source values"):
        load_verified_mask(
            source_path,
            lambda _: np.array([[0, 128]], dtype=np.uint8),
        )


def test_uses_binary_variant_when_csv_base_variant_is_missing(tmp_path):
    source_path = tmp_path / "42.PNG"
    binary_path = _touch(tmp_path / "42_binary.PNG")
    binary = np.array([[0, 1], [1, 0]], dtype=np.uint8)

    selected_path, mask = load_verified_mask(source_path, lambda _: binary)

    assert selected_path == binary_path
    np.testing.assert_array_equal(mask, binary)


def test_uses_source_variant_when_binary_variant_is_missing(tmp_path):
    source_path = _touch(tmp_path / "42.PNG")
    source = np.array([[0, 255], [255, 0]], dtype=np.uint8)

    selected_path, mask = load_verified_mask(source_path, lambda _: source)

    assert selected_path == source_path
    np.testing.assert_array_equal(mask, source.astype(np.uint8) > 0)


def test_uses_source_variant_for_non_2d_dataset(tmp_path):
    source_path = _touch(tmp_path / "42.PNG")
    _touch(tmp_path / "42_binary.PNG")
    source = np.array([[0, 255], [255, 0]], dtype=np.uint8)
    decoded = {
        source_path: source,
        tmp_path / "42_binary.PNG": np.array([[0, 1], [1, 0]], dtype=np.uint8),
    }

    selected_path, mask = load_verified_mask(source_path, lambda path: decoded[Path(path)], prefer_binary=False)

    assert selected_path == source_path
    np.testing.assert_array_equal(mask, source > 0)
