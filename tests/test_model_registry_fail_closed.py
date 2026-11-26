import pytest
from fastapi import HTTPException

from backend.services.model_service import (
    BoChuyenDoiMoHinhUngVien,
    SoDangKyMoHinh,
    _ReferenceModelAdapter,
)


@pytest.mark.parametrize(
    "adapter_factory",
    [
        lambda: _ReferenceModelAdapter("s4m", fallback_engine=object()),
        lambda: _ReferenceModelAdapter("ultrasam", fallback_engine=object()),
        lambda: _ReferenceModelAdapter("ds2net", fallback_engine=object()),
        lambda: _ReferenceModelAdapter("sovaseg", fallback_engine=object()),
        lambda: BoChuyenDoiMoHinhUngVien(name="Research candidate", checkpoint="candidate.pth"),
    ],
)
def test_unimplemented_adapter_does_not_claim_existing_file_is_loaded(tmp_path, adapter_factory):
    checkpoint = tmp_path / "placeholder.pth"
    checkpoint.write_bytes(b"not a loaded model")
    adapter = adapter_factory()

    assert adapter.tai_trong_so(str(checkpoint)) is False
    assert adapter.is_loaded is False
    assert adapter.get_info()["is_loaded"] is False


def test_registry_rejects_unknown_explicit_model_key_without_running_primary():
    class PrimaryAdapter:
        is_loaded = True

        def __init__(self):
            self.calls = 0

        def predict(self, *_args, **_kwargs):
            self.calls += 1
            return {"provenance": {"model_name": "selected primary"}}

    primary = PrimaryAdapter()
    registry = SoDangKyMoHinh.__new__(SoDangKyMoHinh)
    registry.adapters = {"attention_unet": primary}
    registry.khoa_mo_hinh_chinh = "attention_unet"

    with pytest.raises(ValueError, match="Unknown model key"):
        registry.predict(None, None, model_key="misspelled_candidate")

    assert primary.calls == 0


def test_registry_rejects_metadata_only_candidate_without_running_primary():
    class PrimaryAdapter:
        is_loaded = True

        def __init__(self):
            self.calls = 0

        def predict(self, *_args, **_kwargs):
            self.calls += 1
            return {"provenance": {"model_name": "selected primary"}}

    primary = PrimaryAdapter()
    candidate = BoChuyenDoiMoHinhUngVien(name="Research candidate", checkpoint="candidate.pth")
    registry = SoDangKyMoHinh.__new__(SoDangKyMoHinh)
    registry.adapters = {"attention_unet": primary, "candidate": candidate}
    registry.khoa_mo_hinh_chinh = "attention_unet"
    from backend.services.model_service import InferenceAdmission

    registry._admission = InferenceAdmission()

    with pytest.raises(RuntimeError, match="not loaded for inference"):
        registry.predict(None, None, model_key="candidate")

    assert primary.calls == 0


def test_v1_segment_returns_503_when_selected_checkpoint_is_unavailable(monkeypatch):
    import asyncio
    from io import BytesIO

    from PIL import Image

    from backend.app.routers import v1_endpoints

    class UnloadedAdapter:
        is_loaded = False

    monkeypatch.setattr(v1_endpoints.model_registry, "lay_bo_chuyen_doi_chinh", lambda: UnloadedAdapter())
    monkeypatch.setattr(
        v1_endpoints.preprocessor,
        "validate_ultrasound_suitability",
        lambda _image: {"is_suitable": True},
    )
    image_buffer = BytesIO()
    Image.new("L", (8, 8), color=0).save(image_buffer, format="PNG")
    upload = v1_endpoints.UploadFile(filename="synthetic.png", file=BytesIO(image_buffer.getvalue()))

    with pytest.raises(HTTPException) as error:
        asyncio.run(v1_endpoints.segment_image_v1(file=upload, image_id=None, db=None))

    assert error.value.status_code == 503
    assert error.value.detail == "Checkpoint mô hình chưa được nạp hoặc không khớp SHA-256 đã chọn."


@pytest.mark.parametrize("model_key", ["s4m", "ultrasam", "ds2net", "sovaseg"])
def test_primary_fallback_preserves_actual_model_provenance(model_key):
    actual_provenance = {
        "model_name": "U-Net++ + ResNet34 ImageNet encoder",
        "model_version": "candidate-build-2026-10-19",
    }

    class PrimaryEngine:
        ten_kien_truc = actual_provenance["model_name"]

        def run_inference(self, *_args, **_kwargs):
            return {"provenance": dict(actual_provenance)}

    adapter = _ReferenceModelAdapter(model_key, fallback_engine=PrimaryEngine())
    result = adapter.predict(None, None)

    assert result["provenance"]["model_name"] == actual_provenance["model_name"]
    assert result["provenance"]["model_version"] == actual_provenance["model_version"]
    assert result["provenance"]["requested_model_name"] == adapter.name
    assert result["provenance"]["adapter_mode"] == "FALLBACK_TO_PRIMARY_MODEL"
    assert adapter.get_info()["checkpoint_status"].endswith(actual_provenance["model_name"])
