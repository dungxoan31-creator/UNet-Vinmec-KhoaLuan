"""Reference adapters keep honest metadata and identical direct-call behavior."""

import pytest

from backend.services import model_service

REFERENCES = [
    ("s4m", "S4M"),
    ("ultrasam", "UltraSAM"),
    ("ds2net", "DS2Net"),
    ("sovaseg", "SovaSeg"),
    ("tinyusfm", "TinyUSFM"),
    ("csasegnet", "CSA-SegNet"),
    ("medsam", "MedSAM"),
    ("mednext", "MedNeXt"),
]


@pytest.mark.parametrize("key,native_name", REFERENCES)
def test_reference_metadata_and_unavailable_error(key, native_name):
    adapter = model_service._ReferenceModelAdapter(key)
    assert adapter.tai_trong_so("not-a-model.pth") is False
    info = adapter.get_info()
    assert info["is_loaded"] is False
    assert info["serving_eligible"] is False
    assert info["integration_status"] == "NATIVE_NOT_IMPLEMENTED"
    assert info["adapter_mode"] == "FALLBACK_TO_PRIMARY_MODEL"
    assert info["checkpoint_status"] == "NOT_LOADED — no manifest-selected primary model is available"
    with pytest.raises(RuntimeError) as error:
        adapter.predict(None, None)
    assert str(error.value) == (
        f"{adapter.name}: The manifest-selected primary engine is unavailable; "
        f"native {native_name} inference is not implemented."
    )


@pytest.mark.parametrize("key,native_name", REFERENCES)
def test_direct_fallback_preserves_arguments_and_primary_provenance(key, native_name):
    class Primary:
        ten_kien_truc = "selected-primary"

        def run_inference(self, *args, **kwargs):
            assert args == ("tensor", "pixels")
            assert kwargs == {"pixel_spacing_mm": 0.05, "scale": 2, "generate_overlay": True, "custom": True}
            return {"provenance": {"model_name": "selected-primary"}, "measurements": {"calibrated": True}}

    adapter = model_service._ReferenceModelAdapter(key, fallback_engine=Primary())
    result = adapter.predict("tensor", "pixels", pixel_spacing_mm=0.05, scale=2, generate_overlay=True, custom=True)
    assert result["provenance"] == {
        "model_name": "selected-primary",
        "requested_model_name": adapter.name,
        "adapter_mode": "FALLBACK_TO_PRIMARY_MODEL",
    }
    assert result["measurements"] == {"calibrated": True}
    assert adapter.get_info()["checkpoint_status"].endswith("selected-primary")
