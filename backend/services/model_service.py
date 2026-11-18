"""
Model abstraction and registry for the RUO ovarian ultrasound segmentation prototype.
The primary checkpoint and architecture are selected by the hash-verified model manifest.
"""

import json
import math
import os
import tempfile
import threading
import time
from abc import ABC, abstractmethod
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Any

import numpy as np
import torch

from backend.services.inference_engine import InferenceEngine
from backend.services.nnunet_runtime import DEFAULT_MANIFEST, load_research_nnunet, prepare_nnunet_input


class InferenceBusyError(RuntimeError):
    """The bounded inference queue is full or its wait deadline elapsed."""


LoiSuyLuanDangBan = InferenceBusyError


class InferenceAdmission:
    """Bound active and waiting inference requests within one server process."""

    def __init__(self, max_running=1, max_waiting=2, thoi_gian_cho_giay=10.0):
        if (
            type(max_running) is not int
            or not 1 <= max_running <= 64
            or type(max_waiting) is not int
            or not 0 <= max_waiting <= 256
            or isinstance(thoi_gian_cho_giay, bool)
            or not isinstance(thoi_gian_cho_giay, (int, float))
            or not math.isfinite(thoi_gian_cho_giay)
            or not 0 < thoi_gian_cho_giay <= 120
        ):
            raise ValueError("Invalid inference admission limits")
        self._capacity = threading.BoundedSemaphore(max_running + max_waiting)
        self._running = threading.BoundedSemaphore(max_running)
        self.timeout_seconds = float(thoi_gian_cho_giay)

    @contextmanager
    def slot(self):
        if not self._capacity.acquire(blocking=False):
            raise InferenceBusyError("Inference queue is full")
        acquired = False
        try:
            acquired = self._running.acquire(timeout=self.timeout_seconds)
            if not acquired:
                raise InferenceBusyError("Inference queue wait timed out")
            yield
        finally:
            if acquired:
                self._running.release()
            self._capacity.release()


KiemSoatTaiSuyLuan = InferenceAdmission


def _inference_admission_from_environment():
    try:
        return InferenceAdmission(
            max_running=int(os.getenv("APP_INFERENCE_MAX_RUNNING", "1")),
            max_waiting=int(os.getenv("APP_INFERENCE_MAX_WAITING", "2")),
            thoi_gian_cho_giay=float(os.getenv("APP_INFERENCE_WAIT_SECONDS", "10")),
        )
    except (ValueError, TypeError, OverflowError) as exc:
        raise ValueError("Invalid inference admission configuration") from exc


class BaseModelAdapter(ABC):
    """Abstract Base Class for all ultrasound segmentation model adapters."""

    native_loader_available = False
    research_only = False
    metadata_only = False

    def __init__(self, name: str, version: str, architecture: str):
        self.name = name
        self.version = version
        self.architecture = architecture
        self.is_loaded = False

    @abstractmethod
    def tai_trong_so(self, weights_path: str | None = None, device: str = "cpu") -> bool:
        pass

    @abstractmethod
    def predict(
        self,
        tensor_512: torch.Tensor,
        padded_gray: np.ndarray,
        pixel_spacing_mm: float = 0.1,
        scale: float = 1.0,
        generate_overlay: bool = False,
        **kwargs: Any,
    ) -> dict[str, Any]:
        pass

    def get_info(self) -> dict[str, Any]:
        engine = (
            getattr(self, "engine", None) if getattr(self, "engine", None) else getattr(self, "fallback_engine", None)
        )
        checksum = getattr(self, "checksum", None)
        if checksum is None and self.is_loaded and engine is not None:
            checksum = getattr(engine, "model_checksum", None)
        if self.metadata_only:
            integration_status = "METADATA_ONLY"
            integration_reason = "Chỉ lưu metadata; chưa xác minh checkpoint hoặc triển khai suy luận."
        elif not self.native_loader_available:
            integration_status = "NATIVE_NOT_IMPLEMENTED"
            integration_reason = "Adapter tham chiếu; chưa có loader và suy luận độc lập trong máy chủ."
        elif self.research_only:
            integration_status = "LOADED_RESEARCH" if self.is_loaded else "NOT_LOADED"
            integration_reason = "Chỉ kiểm chứng kỹ thuật riêng; chưa đủ bằng chứng để phục vụ luồng bác sĩ."
        else:
            integration_status = "LOADED_SERVING" if self.is_loaded else "NOT_LOADED"
            integration_reason = "Trạng thái kỹ thuật của mô hình được chọn theo manifest; kết quả vẫn thuộc RUO."
        return {
            "name": self.name,
            "version": self.version,
            "architecture": self.architecture,
            "is_loaded": self.is_loaded,
            "checkpoint": getattr(self, "checkpoint", None),
            "checksum": checksum if self.is_loaded else None,
            "threshold": getattr(engine, "threshold", None) if self.is_loaded else None,
            "model_version": getattr(self, "model_version", None),
            "adapter_version": self.version,
            "native_loader_available": self.native_loader_available,
            "research_only": self.research_only,
            "serving_eligible": self.is_loaded and self.native_loader_available and not self.research_only,
            "integration_status": integration_status,
            "integration_reason": integration_reason,
        }

    def _ghi_nhan_du_phong_chinh(self, result: dict[str, Any]) -> dict[str, Any]:
        provenance = result.get("provenance")
        if not isinstance(provenance, dict):
            raise RuntimeError("Primary fallback did not return model provenance.")
        provenance["requested_model_name"] = self.name
        provenance["adapter_mode"] = self.CHE_DO_BO_CHUYEN_DOI
        return result

    def _trang_thai_du_phong(self) -> str:
        engine = getattr(self, "fallback_engine", None)
        architecture = getattr(engine, "ten_kien_truc", None)
        if architecture:
            return f"NOT_LOADED — using manifest-selected primary model: {architecture}"
        return "NOT_LOADED — no manifest-selected primary model is available"


BoChuyenDoiMoHinhCoSo = BaseModelAdapter


class AttentionUNetAdapter(BaseModelAdapter):
    """
    Compatibility adapter for the manifest-selected segmentation checkpoint.
    """

    native_loader_available = True

    def __init__(
        self,
        weights_path: str | None = None,
        device: str | None = None,
        architecture: str = "auto",
        input_normalization: dict | None = None,
        threshold: float | None = None,
        horizontal_flip_tta: bool = False,
        expected_checkpoint_sha256: str | None = None,
        model_version: str | None = None,
    ):
        super().__init__(
            name="Attention U-Net Ovarian Engine",
            version="1.2.0",
            architecture="Attention U-Net (Deep Encoder-Decoder + Dual Attention Gates)",
        )
        self.device = device if device else ("cuda" if torch.cuda.is_available() else "cpu")
        self.weights_path = weights_path
        self.model_architecture = architecture
        self.input_normalization = input_normalization
        self.threshold = threshold
        self.horizontal_flip_tta = bool(horizontal_flip_tta)
        self.expected_checkpoint_sha256 = expected_checkpoint_sha256
        self.model_version = model_version
        engine_kwargs = dict(
            duong_dan_trong_so_mo_hinh=weights_path,
            device=self.device,
            architecture=architecture,
            input_normalization=input_normalization,
            horizontal_flip_tta=self.horizontal_flip_tta,
            expected_checkpoint_sha256=expected_checkpoint_sha256,
            model_version=model_version,
        )
        if threshold is not None:
            engine_kwargs["threshold"] = threshold
        self.engine = InferenceEngine(**engine_kwargs)
        self.device = self.engine.device
        self.name = self.engine.model_name
        self.architecture = self.engine.ten_kien_truc
        self.is_loaded = self.engine.la_mo_hinh_san_sang

    def tai_trong_so(self, weights_path: str | None = None, device: str = "cpu") -> bool:
        self.weights_path = weights_path
        self.device = device
        engine_kwargs = dict(
            duong_dan_trong_so_mo_hinh=weights_path,
            device=device,
            architecture=self.model_architecture,
            input_normalization=self.input_normalization,
            horizontal_flip_tta=self.horizontal_flip_tta,
            expected_checkpoint_sha256=self.expected_checkpoint_sha256,
            model_version=self.model_version,
        )
        if getattr(self, "threshold", None) is not None:
            engine_kwargs["threshold"] = self.threshold
        elif hasattr(self, "engine") and getattr(self.engine, "threshold", None) is not None:
            engine_kwargs["threshold"] = self.engine.threshold
        self.engine = InferenceEngine(**engine_kwargs)
        self.device = self.engine.device
        self.name = self.engine.model_name
        self.architecture = self.engine.ten_kien_truc
        self.is_loaded = self.engine.la_mo_hinh_san_sang
        return self.is_loaded

    def predict(
        self,
        tensor_512: torch.Tensor,
        padded_gray: np.ndarray,
        pixel_spacing_mm: float = 0.1,
        scale: float = 1.0,
        generate_overlay: bool = False,
        use_gradient_watershed: bool = True,
        **kwargs: Any,
    ) -> dict[str, Any]:
        result = self.engine.run_inference(
            tensor_512,
            padded_gray,
            pixel_spacing_mm=pixel_spacing_mm,
            scale=scale,
            generate_overlay=generate_overlay,
            use_gradient_watershed=use_gradient_watershed,
        )
        self.device = self.engine.device
        return result


class _ReferenceModelAdapter(BaseModelAdapter):
    """Shared behavior of the eight metadata-only reference architectures."""

    def tai_trong_so(self, weights_path: str | None = None, device: str = "cpu") -> bool:
        self.is_loaded = False
        return False

    def get_info(self) -> dict[str, Any]:
        info = super().get_info()
        info["adapter_mode"] = self.CHE_DO_BO_CHUYEN_DOI
        info["checkpoint_status"] = self._trang_thai_du_phong()
        return info

    def predict(
        self,
        tensor_512: torch.Tensor,
        padded_gray: np.ndarray,
        pixel_spacing_mm: float = 0.1,
        scale: float = 1.0,
        generate_overlay: bool = False,
        **kwargs: Any,
    ) -> dict[str, Any]:
        if self.fallback_engine:
            result = self.fallback_engine.run_inference(
                tensor_512,
                padded_gray,
                pixel_spacing_mm=pixel_spacing_mm,
                scale=scale,
                generate_overlay=generate_overlay,
                **kwargs,
            )
            return self._ghi_nhan_du_phong_chinh(result)
        raise RuntimeError(
            f"{self.name}: The manifest-selected primary engine is unavailable; "
            f"native {self._native_reference} inference is not implemented."
        )


class S4MAdapter(_ReferenceModelAdapter):
    """
    Adapter for S4M / VINMEC multi-organ ultrasound segmentation framework.
    STATUS: FALLBACK_TO_PRIMARY_MODEL — native S4M loading and inference are not implemented.
    Uses the manifest-selected primary engine when called directly.
    """

    CHE_DO_BO_CHUYEN_DOI = "FALLBACK_TO_PRIMARY_MODEL"

    _native_reference = "S4M"

    def __init__(self, fallback_engine: InferenceEngine | None = None):
        super().__init__(
            name="S4M Ultrasound Foundation Model",
            version="1.0.0",
            architecture="S4M: 4-points to Segment Anything (CAMMA)",
        )
        self.fallback_engine = fallback_engine
        # is_loaded reflects whether a NATIVE checkpoint is present, not fallback availability
        self.is_loaded = False


class UltraSAMAdapter(_ReferenceModelAdapter):
    """
    Adapter for UltraSAM / UltraSAM3 zero-shot promptable segmentation.
    STATUS: FALLBACK_TO_PRIMARY_MODEL — native UltraSAM loading and inference are not implemented.
    Uses the manifest-selected primary engine when called directly.
    """

    CHE_DO_BO_CHUYEN_DOI = "FALLBACK_TO_PRIMARY_MODEL"

    _native_reference = "UltraSAM"

    def __init__(self, fallback_engine: InferenceEngine | None = None):
        super().__init__(
            name="UltraSAM Foundation Model", version="3.0.0", architecture="UltraSAM Segment Anything for Ultrasound"
        )
        self.fallback_engine = fallback_engine
        self.is_loaded = False


class DS2NetAdapter(_ReferenceModelAdapter):
    """
    Adapter for DS²Net dual-stream ultrasound network.
    STATUS: FALLBACK_TO_PRIMARY_MODEL — native DS²Net loading and inference are not implemented.
    Reference: cv516Buaa/VINMEC_DS2Net (Apache-2.0). Dual-stream for OTU-2D + OTU-CEUS.
    Uses the manifest-selected primary engine when called directly.
    """

    CHE_DO_BO_CHUYEN_DOI = "FALLBACK_TO_PRIMARY_MODEL"

    _native_reference = "DS2Net"

    def __init__(self, fallback_engine: InferenceEngine | None = None):
        super().__init__(
            name="DS²Net Dual-Stream Lesion Network",
            version="1.1.0",
            architecture="DS²Net (Dual Spatial & Spectral Stream Architecture)",
        )
        self.fallback_engine = fallback_engine
        self.is_loaded = False


class SovaSegAdapter(_ReferenceModelAdapter):
    """
    Adapter for SovaSeg specialized ovarian follicle and cyst segmentation.
    STATUS: FALLBACK_TO_PRIMARY_MODEL — native SovaSeg loading and inference are not implemented.
    Uses the manifest-selected primary engine when called directly.
    """

    CHE_DO_BO_CHUYEN_DOI = "FALLBACK_TO_PRIMARY_MODEL"

    _native_reference = "SovaSeg"

    def __init__(self, fallback_engine: InferenceEngine | None = None):
        super().__init__(
            name="SovaSeg-Net Specialized Ovarian Engine",
            version="1.0.5",
            architecture="SovaSeg Boundary-Aware ResU-Net",
        )
        self.fallback_engine = fallback_engine
        self.is_loaded = False


class TinyUSFMAdapter(_ReferenceModelAdapter):
    """
    Adapter for TinyUSFM compact ultrasound foundation model (5.5M params).
    Reference: MacDunno/TinyUSFM (Apache-2.0).
    STATUS: FALLBACK_TO_PRIMARY_MODEL — native TinyUSFM loading uses the manifest-selected primary engine
    when called directly, with native prototype available in scripts/prototype_tinyusfm_adapter.py.
    """

    CHE_DO_BO_CHUYEN_DOI = "FALLBACK_TO_PRIMARY_MODEL"

    _native_reference = "TinyUSFM"

    def __init__(self, engine_du_phong: InferenceEngine | None = None):
        super().__init__(
            name="TinyUSFM Compact Foundation Model",
            version="1.0.0",
            architecture="TinyUSFM ViT-Tiny (5.5M Params + FPN Head)",
        )
        self.fallback_engine = engine_du_phong
        self.is_loaded = False


class CSASegNetAdapter(_ReferenceModelAdapter):
    """
    Adapter for CSA-SegNet Channel and Spatial Attention Network.
    Reference: phamthiloanhd/CSA-SegNet (Academic RUO).
    STATUS: FALLBACK_TO_PRIMARY_MODEL — native prototype available in scripts/prototype_csa_attention.py.
    """

    CHE_DO_BO_CHUYEN_DOI = "FALLBACK_TO_PRIMARY_MODEL"

    _native_reference = "CSA-SegNet"

    def __init__(self, engine_du_phong: InferenceEngine | None = None):
        super().__init__(
            name="CSA-SegNet Attention Network",
            version="1.0.0",
            architecture="CSA-SegNet Dual Attention + SPPF Bottleneck",
        )
        self.fallback_engine = engine_du_phong
        self.is_loaded = False


class MedSAMAdapter(_ReferenceModelAdapter):
    """
    Adapter for MedSAM Medical Interactive Foundation Model.
    Reference: bowang-lab/MedSAM (Apache-2.0).
    STATUS: FALLBACK_TO_PRIMARY_MODEL — native prototype available in scripts/prototype_medsam_adapter.py.
    """

    CHE_DO_BO_CHUYEN_DOI = "FALLBACK_TO_PRIMARY_MODEL"

    _native_reference = "MedSAM"

    def __init__(self, engine_du_phong: InferenceEngine | None = None):
        super().__init__(
            name="MedSAM Interactive Foundation Model",
            version="1.0.0",
            architecture="MedSAM ViT-B Promptable Segmentation",
        )
        self.fallback_engine = engine_du_phong
        self.is_loaded = False


class MedNeXtAdapter(_ReferenceModelAdapter):
    """
    Adapter for MedNeXt Medical ConvNeXt architecture.
    Reference: MIC-DKFZ/MedNeXt (Apache-2.0).
    Features 7x7 Depthwise Conv, Inverted Bottleneck, and Global Response Normalization (GRN).
    STATUS: FALLBACK_TO_PRIMARY_MODEL — native prototype available in scripts/prototype_mednext_block.py.
    """

    CHE_DO_BO_CHUYEN_DOI = "FALLBACK_TO_PRIMARY_MODEL"

    _native_reference = "MedNeXt"

    def __init__(self, engine_du_phong: InferenceEngine | None = None):
        super().__init__(
            name="MedNeXt Medical ConvNeXt",
            version="1.0.0",
            architecture="MedNeXt 7x7 Depthwise Inverted Bottleneck",
        )
        self.fallback_engine = engine_du_phong
        self.is_loaded = False


class NNUNetAdapter(BaseModelAdapter):
    """
    Opt-in adapter for nnU-Net 2D PlainConvUNet (trained on VINMEC).
    Reference: MIC-DKFZ/nnUNet (Apache-2.0) + dynamic_network_architectures.
    Default status: NOT loaded. Opt-in via the standalone technical checker;
    native weights are research-only and are never eligible for clinical serving.
    """

    native_loader_available = True
    research_only = True

    CHE_DO_BO_CHUYEN_DOI = "FALLBACK_TO_PRIMARY_MODEL"

    CHECKPOINT_MAC_DINH = os.path.join(
        os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
        "nnUNet_results",
        "Dataset101_VINMEC",
        "nnUNetTrainer__nnUNetPlans__2d",
        "fold_0",
        "checkpoint_best.safetensors",
    )

    def __init__(
        self,
        fallback_engine: InferenceEngine | None = None,
        weights_path: str | None = None,
        device: str | None = None,
        threshold: float = 0.5,
        manifest_path: str | None = None,
    ):
        super().__init__(
            name="nnU-Net 2D PlainConvUNet",
            version="2.0.0",
            architecture="PlainConvUNet 2D (nnU-Net Plans)",
        )
        self.fallback_engine = fallback_engine
        self.duong_dan_trong_so_mac_dinh = weights_path or self.CHECKPOINT_MAC_DINH
        self.device = device if device else ("cuda" if torch.cuda.is_available() else "cpu")
        self.threshold = float(threshold)
        if not math.isfinite(self.threshold) or not 0 < self.threshold < 1:
            raise ValueError("nnU-Net threshold must be finite and between zero and one")
        self.manifest_path = manifest_path or str(DEFAULT_MANIFEST)
        self._explicit_weights_path = weights_path
        self.research_manifest: dict[str, Any] = {}
        self.model_version = None
        self.last_load_error = None
        self.is_loaded = False
        self.model: torch.nn.Module | None = None
        self.checkpoint = None
        self.checksum = None

    def unload(self) -> None:
        """Release this research model without touching the primary engine or files."""
        self.is_loaded = False
        self.model = None
        self.checkpoint = None
        self.checksum = None
        self.model_version = None
        self.research_manifest = {}
        self.CHE_DO_BO_CHUYEN_DOI = "FALLBACK_TO_PRIMARY_MODEL"

    def tai_trong_so(self, weights_path: str | None = None, device: str = "cpu") -> bool:
        self.unload()
        self.last_load_error = None
        try:
            model, manifest, checksum = load_research_nnunet(
                self.manifest_path,
                weights_path or self._explicit_weights_path,
                device,
            )
            self.model = model
            self.device = device
            self.research_manifest = manifest
            self.model_version = manifest["model_version"]
            self.checkpoint = manifest["resolved_checkpoint"]
            self.checksum = checksum
            self.is_loaded = True
            self.CHE_DO_BO_CHUYEN_DOI = "NATIVE"
            return True
        except Exception as exc:
            self.unload()
            self.last_load_error = f"{type(exc).__name__}: {exc}"
            return False

    def get_info(self) -> dict[str, Any]:
        info = super().get_info()
        info["adapter_mode"] = getattr(self, "CHE_DO_BO_CHUYEN_DOI", "FALLBACK_TO_PRIMARY_MODEL")
        if not self.is_loaded:
            info["checkpoint_status"] = self._trang_thai_du_phong()
        else:
            info["checkpoint_status"] = f"LOADED — native checkpoint: {self.checkpoint}"
            info["checksum"] = self.checksum
            info["threshold"] = self.threshold
        return info

    def predict(
        self,
        tensor_512: torch.Tensor,
        padded_gray: np.ndarray,
        pixel_spacing_mm: float = 0.1,
        scale: float = 1.0,
        generate_overlay: bool = False,
        **kwargs: Any,
    ) -> dict[str, Any]:
        if not self.is_loaded or self.model is None:
            if self.fallback_engine:
                res = self.fallback_engine.run_inference(
                    tensor_512,
                    padded_gray,
                    pixel_spacing_mm=pixel_spacing_mm,
                    scale=scale,
                    generate_overlay=generate_overlay,
                    **kwargs,
                )
                return self._ghi_nhan_du_phong_chinh(res)
            raise RuntimeError(f"{self.name}: Checkpoint is not loaded and no fallback engine is available.")

        t0 = time.perf_counter()
        x = prepare_nnunet_input(padded_gray).to(self.device)
        with torch.inference_mode():
            out = self.model(x)

        logits = out[0] if isinstance(out, (list, tuple)) else out
        if logits.shape != (1, 2, 512, 512) or not torch.isfinite(logits).all().item():
            raise RuntimeError("Native nnU-Net must return finite 1x2x512x512 logits")
        probs = torch.softmax(logits, dim=1)
        fg_prob = probs[:, 1, :, :].squeeze(0).cpu().numpy()
        mat_na_nhi_phan = (fg_prob >= self.threshold).astype(np.uint8)

        if mat_na_nhi_phan.sum() > 0:
            do_tin_cay = float(np.mean(fg_prob[mat_na_nhi_phan > 0]))
        else:
            do_tin_cay = float(1.0 - np.mean(fg_prob))

        forward_ms = (time.perf_counter() - t0) * 1000.0
        processing_time_ms = int(round(forward_ms))

        danh_sach_phep_do = {}
        if self.fallback_engine is not None:
            danh_sach_phep_do = self.fallback_engine.trich_xuat_danh_sach_caliper_va_danh_sach_phep_do(
                mat_na_nhi_phan,
                pixel_spacing_mm=pixel_spacing_mm,
                img_gray=padded_gray,
            )
            rle = self.fallback_engine.mask_to_rle(mat_na_nhi_phan)
        else:
            rle = InferenceEngine.mask_to_rle(mat_na_nhi_phan)

        return {
            "mask": mat_na_nhi_phan,
            "binary_mask_np": mat_na_nhi_phan,
            "rle_mask": rle,
            "confidence": round(do_tin_cay, 3),
            "confidence_score": round(do_tin_cay, 3),
            "processing_time_ms": processing_time_ms,
            "model_name": "nnunet_2d",
            "provenance": {
                "model_name": "nnunet_2d",
                "model_version": self.model_version,
                "model_checksum": self.checksum,
                "checkpoint_sha256": self.checksum,
                "plans_sha256": self.research_manifest["plans_sha256"],
                "input_profile": self.research_manifest["input_profile"],
                "research_only": True,
                "adapter_mode": "NATIVE",
                "device": str(self.device),
                "threshold": self.threshold,
                "architecture": self.architecture,
            },
            "measurements": danh_sach_phep_do,
            "timings": {
                "model_forward_ms": round(forward_ms, 2),
            },
        }


class BoChuyenDoiMoHinhUngVien(BaseModelAdapter):
    """
    Metadata-only entry for candidate or external checkpoints; no inference loader is implemented.
    """

    metadata_only = True

    def __init__(
        self,
        name: str,
        version: str = "1.0.0",
        architecture: str = "Candidate Checkpoint",
        checkpoint: str | None = None,
    ):
        super().__init__(name=name, version=version, architecture=architecture)
        self.checkpoint = checkpoint
        self.is_loaded = False

    def tai_trong_so(self, weights_path: str | None = None, device: str = "cpu") -> bool:
        self.is_loaded = False
        return False

    def predict(self, *args, **kwargs):
        raise RuntimeError(f"Candidate model {self.name} is not loaded for inference.")


def _get_candidate_models_file() -> str:
    env_dir = os.environ.get("APP_DATA_DIR")
    project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
    if env_dir:
        data_dir = (
            os.path.abspath(env_dir) if os.path.isabs(env_dir) else os.path.abspath(os.path.join(project_root, env_dir))
        )
    else:
        data_dir = os.path.join(project_root, "data")
    return os.path.join(data_dir, "candidate_models.json")


class SoDangKyMoHinh:
    """
    Central registry for the manifest-selected serving model and metadata-only candidates.
    """

    def __init__(self, checkpoint_path: str | None = None, lua_chon_mo_hinh: dict | None = None):
        self._admission = _inference_admission_from_environment()
        self.adapters: dict[str, BaseModelAdapter] = {}
        self.khoa_mo_hinh_chinh = "attention_unet"
        self.ensemble_enabled = False

        # Register all supported model architectures
        self.lua_chon_mo_hinh = lua_chon_mo_hinh or {}
        lua_chon_mo_hinh = self.lua_chon_mo_hinh
        primary_adapter = AttentionUNetAdapter(
            weights_path=checkpoint_path,
            architecture=lua_chon_mo_hinh.get("architecture", "auto"),
            input_normalization=lua_chon_mo_hinh.get("input_normalization"),
            threshold=lua_chon_mo_hinh.get("threshold"),
            horizontal_flip_tta=lua_chon_mo_hinh.get("horizontal_flip_tta", False),
            expected_checkpoint_sha256=lua_chon_mo_hinh.get("checkpoint_sha256"),
            model_version=lua_chon_mo_hinh.get("model_version"),
        )
        primary_engine = primary_adapter.engine

        self.register_adapter("attention_unet", primary_adapter)
        self.register_adapter("s4m", S4MAdapter(fallback_engine=primary_engine))
        self.register_adapter("ultrasam", UltraSAMAdapter(fallback_engine=primary_engine))
        self.register_adapter("ds2net", DS2NetAdapter(fallback_engine=primary_engine))
        self.register_adapter("sovaseg", SovaSegAdapter(fallback_engine=primary_engine))
        self.register_adapter("tinyusfm", TinyUSFMAdapter(engine_du_phong=primary_engine))
        self.register_adapter("csasegnet", CSASegNetAdapter(engine_du_phong=primary_engine))
        self.register_adapter("medsam", MedSAMAdapter(engine_du_phong=primary_engine))
        self.register_adapter("mednext", MedNeXtAdapter(engine_du_phong=primary_engine))
        self.register_adapter("nnunet", NNUNetAdapter(fallback_engine=primary_engine))

        # File presence and a claimed hash do not mean native weights were loaded.
        # Only each adapter's loader may establish its readiness and provenance.

        self.tai_danh_sach_ung_vien_da_luu_ben_vung()

    def tai_danh_sach_ung_vien_da_luu_ben_vung(self) -> None:
        filepath = _get_candidate_models_file()
        if os.path.isfile(filepath):
            try:
                with open(filepath, encoding="utf-8") as f:
                    candidates = json.load(f)
                    if isinstance(candidates, list):
                        for c in candidates:
                            k = c.get("key")
                            if k and k not in self.adapters:
                                self.adapters[k] = BoChuyenDoiMoHinhUngVien(
                                    name=c.get("name", k),
                                    version=c.get("version", "1.0.0"),
                                    architecture=c.get("architecture", "Candidate Checkpoint"),
                                    checkpoint=c.get("checkpoint"),
                                )
            except Exception:
                pass

    def luu_danh_sach_ung_vien_da_luu_ben_vung(self) -> None:
        filepath = _get_candidate_models_file()
        candidates = []
        for k, v in self.adapters.items():
            if isinstance(v, BoChuyenDoiMoHinhUngVien):
                candidates.append(
                    {
                        "key": k,
                        "name": v.name,
                        "version": v.version,
                        "architecture": v.architecture,
                        "checkpoint": getattr(v, "checkpoint", None),
                    }
                )
        directory = os.path.dirname(filepath)
        os.makedirs(directory, exist_ok=True)
        temporary_path = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w", encoding="utf-8", dir=directory, prefix=".candidate-models-", suffix=".tmp", delete=False
            ) as stream:
                temporary_path = stream.name
                json.dump(candidates, stream, ensure_ascii=False, indent=2)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary_path, filepath)
        except Exception:
            if temporary_path:
                try:
                    os.remove(temporary_path)
                except OSError:
                    pass
            raise

    def register_adapter(self, key: str, adapter: BaseModelAdapter, allow_overwrite: bool = False):
        if not allow_overwrite and key in self.adapters:
            raise ValueError(f"Model key '{key}' is already registered and cannot be overwritten.")
        self.adapters[key] = adapter

    def get_adapter(self, key: str) -> BaseModelAdapter | None:
        return self.adapters.get(key)

    def lay_bo_chuyen_doi_chinh(self) -> BaseModelAdapter:
        adapter = self.adapters.get(self.khoa_mo_hinh_chinh)
        if adapter is None:
            return self.adapters["attention_unet"]
        return adapter

    def predict(
        self,
        tensor_512: torch.Tensor,
        padded_gray: np.ndarray,
        pixel_spacing_mm: float = 0.1,
        model_key: str | None = None,
        scale: float = 1.0,
        generate_overlay: bool = False,
        use_gradient_watershed: bool = True,
        **kwargs: Any,
    ) -> dict[str, Any]:
        if model_key is None:
            adapter = self.lay_bo_chuyen_doi_chinh()
        else:
            adapter = self.adapters.get(model_key)
            if adapter is None:
                raise ValueError(f"Unknown model key '{model_key}'.")
            if getattr(adapter, "CHE_DO_BO_CHUYEN_DOI", None) == "FALLBACK_TO_PRIMARY_MODEL":
                raise ValueError(
                    f"Model '{model_key}' has no native loaded implementation; use the selected primary model."
                )

        if getattr(adapter, "research_only", False):
            raise ValueError("Selected model is research-only; use the standalone technical verification command.")

        with self._admission.slot():
            return adapter.predict(
                tensor_512,
                padded_gray,
                pixel_spacing_mm=pixel_spacing_mm,
                scale=scale,
                generate_overlay=generate_overlay,
                use_gradient_watershed=use_gradient_watershed,
                **kwargs,
            )

    def get_admin_overview(self) -> dict[str, Any]:
        """Provides operational metrics for Admin / Engineering view."""
        self.tai_danh_sach_ung_vien_da_luu_ben_vung()
        primary = self.adapters.get(self.khoa_mo_hinh_chinh)
        engine = getattr(primary, "engine", None)
        selected_device = getattr(engine, "device", None)
        if selected_device is None:
            uses_cuda = torch.cuda.is_available()
        else:
            uses_cuda = str(selected_device).startswith("cuda")
        device_name = "CUDA (NVIDIA GPU)" if uses_cuda else "CPU Execution Provider"
        models_info = []
        for ma_mo_hinh, adapter in self.adapters.items():
            model_info = adapter.get_info()
            model_info["model_id"] = ma_mo_hinh
            model_info["is_candidate"] = isinstance(adapter, BoChuyenDoiMoHinhUngVien)
            models_info.append(model_info)
        architecture = primary.engine.ten_kien_truc if primary and primary.is_loaded else None
        if architecture and models_info:
            models_info[0]["name"] = architecture
            models_info[0]["architecture"] = architecture

        return {
            "active_primary_model": architecture,
            "fallback_model": architecture,
            "ensemble_enabled": self.ensemble_enabled,
            "execution_device": device_name,
            "registered_models": models_info,
            "test_set_dsc": None,
            "test_set_iou": None,
            "mean_inference_latency_ms": None,
            "last_updated": datetime.now(UTC).isoformat(),
        }


# Backward compatibility alias
ModelRegistry = SoDangKyMoHinh
