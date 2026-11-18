"""Reference adapters keep honest metadata and identical direct-call behavior."""

import pytest

from backend.services import model_service

REFERENCES = [
    ("S4MAdapter", "S4M"),
    ("UltraSAMAdapter", "UltraSAM"),
    ("DS2NetAdapter", "DS2Net"),
    ("SovaSegAdapter", "SovaSeg"),
    ("TinyUSFMAdapter", "TinyUSFM"),
    ("CSASegNetAdapter", "CSA-SegNet"),
    ("MedSAMAdapter", "MedSAM"),
    ("MedNeXtAdapter", "MedNeXt"),
]


@pytest.mark.parametrize("class_name,native_name", REFERENCES)
def test_reference_metadata_and_unavailable_error(class_name, native_name):
    adapter = getattr(model_service, class_name)()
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


@pytest.mark.parametrize("class_name,native_name", REFERENCES)
def test_direct_fallback_preserves_arguments_and_primary_provenance(class_name, native_name):
    class Primary:
        ten_kien_truc = "selected-primary"

        def run_inference(self, *args, **kwargs):
            assert args == ("tensor", "pixels")
            assert kwargs == {"pixel_spacing_mm": 0.05, "scale": 2, "generate_overlay": True, "custom": True}
            return {"provenance": {"model_name": "selected-primary"}, "measurements": {"calibrated": True}}

    adapter = getattr(model_service, class_name)(Primary())
    result = adapter.predict("tensor", "pixels", pixel_spacing_mm=0.05, scale=2, generate_overlay=True, custom=True)
    assert result["provenance"] == {
        "model_name": "selected-primary",
        "requested_model_name": adapter.name,
        "adapter_mode": "FALLBACK_TO_PRIMARY_MODEL",
    }
    assert result["measurements"] == {"calibrated": True}
    assert adapter.get_info()["checkpoint_status"].endswith("selected-primary")
