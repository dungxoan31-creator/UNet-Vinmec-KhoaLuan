"""
Model abstraction and registry for the RUO ovarian ultrasound segmentation prototype.
The primary checkpoint and architecture are selected by the hash-verified model manifest.
"""

import hashlib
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


class InferenceBusyError(RuntimeError):
    """The bounded inference queue is full or its wait deadline elapsed."""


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
        return {
            "name": self.name,
            "version": self.version,
            "architecture": self.architecture,
            "is_loaded": self.is_loaded,
            "checkpoint": getattr(self, "checkpoint", None),
            "checksum": checksum if self.is_loaded else None,
            "threshold": getattr(engine, "threshold", None) if self.is_loaded else None,
        }

    def _ghi_nhan_du_phong_chinh(self, result: dict[str, Any]) -> dict[str, Any]:
        provenance = result.get("provenance")
        if not isinstance(provenance, dict):
            raise RuntimeError("Primary fallback did not return model provenance.")
        provenance["requested_model_name"] = self.name
        provenance["adapter_mode"] = self.ADAPTER_MODE
        return result

    def _trang_thai_du_phong(self) -> str:
        engine = getattr(self, "fallback_engine", None)
        architecture = getattr(engine, "architecture_name", None)
        if architecture:
            return f"NOT_LOADED — using manifest-selected primary model: {architecture}"
        return "NOT_LOADED — no manifest-selected primary model is available"


class AttentionUNetAdapter(BaseModelAdapter):
    """
    Compatibility adapter for the manifest-selected segmentation checkpoint.
    """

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
            model_weights_path=weights_path,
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
        self.architecture = self.engine.architecture_name
        self.is_loaded = self.engine.is_model_ready

    def tai_trong_so(self, weights_path: str | None = None, device: str = "cpu") -> bool:
        self.weights_path = weights_path
        self.device = device
        engine_kwargs = dict(
            model_weights_path=weights_path,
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
        self.architecture = self.engine.architecture_name
        self.is_loaded = self.engine.is_model_ready
        return self.is_loaded

    def predict(
        self,
        tensor_512: torch.Tensor,
        padded_gray: np.ndarray,
        pixel_spacing_mm: float = 0.1,
        scale: float = 1.0,
        generate_overlay: bool = False,
        use_gradient_watershed: bool = False,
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


class S4MAdapter(BaseModelAdapter):
    """
    Adapter for S4M / MMOTU multi-organ ultrasound segmentation framework.
    STATUS: FALLBACK_TO_PRIMARY_MODEL — native S4M loading and inference are not implemented.
    Uses the manifest-selected primary engine when called directly.
    """

    ADAPTER_MODE = "FALLBACK_TO_PRIMARY_MODEL"

    def __init__(self, fallback_engine: InferenceEngine | None = None):
        super().__init__(
            name="S4M Ultrasound Foundation Model",
            version="1.0.0",
            architecture="S4M Multi-Scale Cross-Attention Transformer",
        )
        self.fallback_engine = fallback_engine
        # is_loaded reflects whether a NATIVE checkpoint is present, not fallback availability
        self.is_loaded = False

    def tai_trong_so(self, weights_path: str | None = None, device: str = "cpu") -> bool:
        """S4M loading is unsupported; an existing path is not evidence of loaded weights."""
        self.is_loaded = False
        return False

    def get_info(self) -> dict[str, Any]:
        info = super().get_info()
        info["adapter_mode"] = self.ADAPTER_MODE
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
            res = self.fallback_engine.run_inference(
                tensor_512,
                padded_gray,
                pixel_spacing_mm=pixel_spacing_mm,
                scale=scale,
                generate_overlay=generate_overlay,
                **kwargs,
            )
            return self._ghi_nhan_du_phong_chinh(res)
        raise RuntimeError(
            f"{self.name}: The manifest-selected primary engine is unavailable; "
            "native S4M inference is not implemented."
        )


class UltraSAMAdapter(BaseModelAdapter):
    """
    Adapter for UltraSAM / UltraSAM3 zero-shot promptable segmentation.
    STATUS: FALLBACK_TO_PRIMARY_MODEL — native UltraSAM loading and inference are not implemented.
    Uses the manifest-selected primary engine when called directly.
    """

    ADAPTER_MODE = "FALLBACK_TO_PRIMARY_MODEL"

    def __init__(self, fallback_engine: InferenceEngine | None = None):
        super().__init__(
            name="UltraSAM Foundation Model", version="3.0.0", architecture="UltraSAM Segment Anything for Ultrasound"
        )
        self.fallback_engine = fallback_engine
        self.is_loaded = False

    def tai_trong_so(self, weights_path: str | None = None, device: str = "cpu") -> bool:
        """UltraSAM loading is unsupported; an existing path is not evidence of loaded weights."""
        self.is_loaded = False
        return False

    def get_info(self) -> dict[str, Any]:
        info = super().get_info()
        info["adapter_mode"] = self.ADAPTER_MODE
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
            res = self.fallback_engine.run_inference(
                tensor_512,
                padded_gray,
                pixel_spacing_mm=pixel_spacing_mm,
                scale=scale,
                generate_overlay=generate_overlay,
                **kwargs,
            )
            return self._ghi_nhan_du_phong_chinh(res)
        raise RuntimeError(
            f"{self.name}: The manifest-selected primary engine is unavailable; "
            "native UltraSAM inference is not implemented."
        )


class DS2NetAdapter(BaseModelAdapter):
    """
    Adapter for DS²Net dual-stream ultrasound network.
    STATUS: FALLBACK_TO_PRIMARY_MODEL — native DS²Net loading and inference are not implemented.
    Reference: cv516Buaa/MMOTU_DS2Net (Apache-2.0). Dual-stream for OTU-2D + OTU-CEUS.
    Uses the manifest-selected primary engine when called directly.
    """

    ADAPTER_MODE = "FALLBACK_TO_PRIMARY_MODEL"

    def __init__(self, fallback_engine: InferenceEngine | None = None):
        super().__init__(
            name="DS²Net Dual-Stream Lesion Network",
            version="1.1.0",
            architecture="DS²Net (Dual Spatial & Spectral Stream Architecture)",
        )
        self.fallback_engine = fallback_engine
        self.is_loaded = False

    def tai_trong_so(self, weights_path: str | None = None, device: str = "cpu") -> bool:
        """DS2Net loading is unsupported; an existing path is not evidence of loaded weights."""
        self.is_loaded = False
        return False

    def get_info(self) -> dict[str, Any]:
        info = super().get_info()
        info["adapter_mode"] = self.ADAPTER_MODE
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
            res = self.fallback_engine.run_inference(
                tensor_512,
                padded_gray,
                pixel_spacing_mm=pixel_spacing_mm,
                scale=scale,
                generate_overlay=generate_overlay,
                **kwargs,
            )
            return self._ghi_nhan_du_phong_chinh(res)
        raise RuntimeError(
            f"{self.name}: The manifest-selected primary engine is unavailable; "
            "native DS2Net inference is not implemented."
        )


class SovaSegAdapter(BaseModelAdapter):
    """
    Adapter for SovaSeg specialized ovarian follicle and cyst segmentation.
    STATUS: FALLBACK_TO_PRIMARY_MODEL — native SovaSeg loading and inference are not implemented.
    Uses the manifest-selected primary engine when called directly.
    """

    ADAPTER_MODE = "FALLBACK_TO_PRIMARY_MODEL"

    def __init__(self, fallback_engine: InferenceEngine | None = None):
        super().__init__(
            name="SovaSeg-Net Specialized Ovarian Engine",
            version="1.0.5",
            architecture="SovaSeg Boundary-Aware ResU-Net",
        )
        self.fallback_engine = fallback_engine
        self.is_loaded = False

    def tai_trong_so(self, weights_path: str | None = None, device: str = "cpu") -> bool:
        """SovaSeg loading is unsupported; an existing path is not evidence of loaded weights."""
        self.is_loaded = False
        return False

    def get_info(self) -> dict[str, Any]:
        info = super().get_info()
        info["adapter_mode"] = self.ADAPTER_MODE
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
            res = self.fallback_engine.run_inference(
                tensor_512,
                padded_gray,
                pixel_spacing_mm=pixel_spacing_mm,
                scale=scale,
                generate_overlay=generate_overlay,
                **kwargs,
            )
            return self._ghi_nhan_du_phong_chinh(res)
        raise RuntimeError(
            f"{self.name}: The manifest-selected primary engine is unavailable; "
            "native SovaSeg inference is not implemented."
        )


class TinyUSFMAdapter(BaseModelAdapter):
    """
    Adapter for TinyUSFM compact ultrasound foundation model (5.5M params).
    Reference: MacDunno/TinyUSFM (Apache-2.0).
    STATUS: FALLBACK_TO_PRIMARY_MODEL — native TinyUSFM loading uses the manifest-selected primary engine
    when called directly, with native prototype available in scripts/prototype_tinyusfm_adapter.py.
    """

    ADAPTER_MODE = "FALLBACK_TO_PRIMARY_MODEL"

    def __init__(self, engine_du_phong: InferenceEngine | None = None):
        super().__init__(
            name="TinyUSFM Compact Foundation Model",
            version="1.0.0",
            architecture="TinyUSFM ViT-Tiny (5.5M Params + FPN Head)",
        )
        self.fallback_engine = engine_du_phong
        self.is_loaded = False

    def tai_trong_so(self, weights_path: str | None = None, device: str = "cpu") -> bool:
        """Native TinyUSFM weights loader."""
        self.is_loaded = False
        return False

    def get_info(self) -> dict[str, Any]:
        info = super().get_info()
        info["adapter_mode"] = self.ADAPTER_MODE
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
            res = self.fallback_engine.run_inference(
                tensor_512,
                padded_gray,
                pixel_spacing_mm=pixel_spacing_mm,
                scale=scale,
                generate_overlay=generate_overlay,
                **kwargs,
            )
            return self._ghi_nhan_du_phong_chinh(res)
        raise RuntimeError(
            f"{self.name}: The manifest-selected primary engine is unavailable; "
            "native TinyUSFM inference is not implemented."
        )


class CSASegNetAdapter(BaseModelAdapter):
    """
    Adapter for CSA-SegNet Channel and Spatial Attention Network.
    Reference: phamthiloanhd/CSA-SegNet (Academic RUO).
    STATUS: FALLBACK_TO_PRIMARY_MODEL — native prototype available in scripts/prototype_csa_attention.py.
    """

    ADAPTER_MODE = "FALLBACK_TO_PRIMARY_MODEL"

    def __init__(self, engine_du_phong: InferenceEngine | None = None):
        super().__init__(
            name="CSA-SegNet Attention Network",
            version="1.0.0",
            architecture="CSA-SegNet Dual Attention + SPPF Bottleneck",
        )
        self.fallback_engine = engine_du_phong
        self.is_loaded = False

    def tai_trong_so(self, weights_path: str | None = None, device: str = "cpu") -> bool:
        self.is_loaded = False
        return False

    def get_info(self) -> dict[str, Any]:
        info = super().get_info()
        info["adapter_mode"] = self.ADAPTER_MODE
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
            res = self.fallback_engine.run_inference(
                tensor_512,
                padded_gray,
                pixel_spacing_mm=pixel_spacing_mm,
                scale=scale,
                generate_overlay=generate_overlay,
                **kwargs,
            )
            return self._ghi_nhan_du_phong_chinh(res)
        raise RuntimeError(
            f"{self.name}: The manifest-selected primary engine is unavailable; "
            "native CSA-SegNet inference is not implemented."
        )


class MedSAMAdapter(BaseModelAdapter):
    """
    Adapter for MedSAM Medical Interactive Foundation Model.
    Reference: bowang-lab/MedSAM (Apache-2.0).
    STATUS: FALLBACK_TO_PRIMARY_MODEL — native prototype available in scripts/prototype_medsam_adapter.py.
    """

    ADAPTER_MODE = "FALLBACK_TO_PRIMARY_MODEL"

    def __init__(self, engine_du_phong: InferenceEngine | None = None):
        super().__init__(
            name="MedSAM Interactive Foundation Model",
            version="1.0.0",
            architecture="MedSAM ViT-B Promptable Segmentation",
        )
        self.fallback_engine = engine_du_phong
        self.is_loaded = False

    def tai_trong_so(self, weights_path: str | None = None, device: str = "cpu") -> bool:
        self.is_loaded = False
        return False

    def get_info(self) -> dict[str, Any]:
        info = super().get_info()
        info["adapter_mode"] = self.ADAPTER_MODE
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
            res = self.fallback_engine.run_inference(
                tensor_512,
                padded_gray,
                pixel_spacing_mm=pixel_spacing_mm,
                scale=scale,
                generate_overlay=generate_overlay,
                **kwargs,
            )
            return self._ghi_nhan_du_phong_chinh(res)
        raise RuntimeError(
            f"{self.name}: The manifest-selected primary engine is unavailable; "
            "native MedSAM inference is not implemented."
        )


class MedNeXtAdapter(BaseModelAdapter):
    """
    Adapter for MedNeXt Medical ConvNeXt architecture.
    Reference: MIC-DKFZ/MedNeXt (Apache-2.0).
    Features 7x7 Depthwise Conv, Inverted Bottleneck, and Global Response Normalization (GRN).
    STATUS: FALLBACK_TO_PRIMARY_MODEL — native prototype available in scripts/prototype_mednext_block.py.
    """

    ADAPTER_MODE = "FALLBACK_TO_PRIMARY_MODEL"

    def __init__(self, engine_du_phong: InferenceEngine | None = None):
        super().__init__(
            name="MedNeXt Medical ConvNeXt",
            version="1.0.0",
            architecture="MedNeXt 7x7 Depthwise Inverted Bottleneck",
        )
        self.fallback_engine = engine_du_phong
        self.is_loaded = False

    def tai_trong_so(self, weights_path: str | None = None, device: str = "cpu") -> bool:
        self.is_loaded = False
        return False

    def get_info(self) -> dict[str, Any]:
        info = super().get_info()
        info["adapter_mode"] = self.ADAPTER_MODE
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
            res = self.fallback_engine.run_inference(
                tensor_512,
                padded_gray,
                pixel_spacing_mm=pixel_spacing_mm,
                scale=scale,
                generate_overlay=generate_overlay,
                **kwargs,
            )
            return self._ghi_nhan_du_phong_chinh(res)
        raise RuntimeError(
            f"{self.name}: The manifest-selected primary engine is unavailable; "
            "native MedNeXt inference is not implemented."
        )


class NNUNetAdapter(BaseModelAdapter):
    """
    Opt-in adapter for nnU-Net 2D PlainConvUNet (trained on MMOTU).
    Reference: MIC-DKFZ/nnUNet (Apache-2.0) + dynamic_network_architectures.
    Default status: NOT loaded. Opt-in via tai_trong_so() or explicit registry activation.
    """

    ADAPTER_MODE = "FALLBACK_TO_PRIMARY_MODEL"

    DEFAULT_CHECKPOINT = os.path.join(
        os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
        "nnUNet_results",
        "Dataset101_MMOTU",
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
    ):
        super().__init__(
            name="nnU-Net 2D PlainConvUNet",
            version="2.0.0",
            architecture="PlainConvUNet 2D (nnU-Net Plans)",
        )
        self.fallback_engine = fallback_engine
        self.default_weights_path = weights_path or self.DEFAULT_CHECKPOINT
        self.device = device if device else ("cuda" if torch.cuda.is_available() else "cpu")
        self.threshold = float(threshold)
        self.is_loaded = False
        self.model = None
        self.checkpoint = None
        self.checksum = None

    def tai_trong_so(self, weights_path: str | None = None, device: str = "cpu") -> bool:
        duong_dan = weights_path or self.default_weights_path
        if not duong_dan or not os.path.isfile(duong_dan):
            self.is_loaded = False
            self.ADAPTER_MODE = "FALLBACK_TO_PRIMARY_MODEL"
            return False

        if device:
            self.device = device

        try:
            from dynamic_network_architectures.architectures.unet import PlainConvUNet
            from safetensors.torch import load_file

            mo_hinh = PlainConvUNet(
                input_channels=1,
                n_stages=8,
                features_per_stage=[32, 64, 128, 256, 512, 512, 512, 512],
                conv_op=torch.nn.Conv2d,
                kernel_sizes=[[3, 3]] * 8,
                strides=[[1, 1]] + [[2, 2]] * 7,
                n_conv_per_stage=[2] * 8,
                num_classes=2,
                n_conv_per_stage_decoder=[2] * 7,
                conv_bias=True,
                norm_op=torch.nn.InstanceNorm2d,
                norm_op_kwargs={"eps": 1e-05, "affine": True},
                dropout_op=None,
                nonlin=torch.nn.LeakyReLU,
                nonlin_kwargs={"inplace": True},
                deep_supervision=True,
            )

            state = load_file(duong_dan)
            net_state = {
                k: v for k, v in state.items() if not k.startswith("optimizer_state") and not k.startswith("__")
            }
            mo_hinh.load_state_dict(net_state, strict=False)
            mo_hinh.to(self.device)
            mo_hinh.eval()

            self.model = mo_hinh
            self.checkpoint = duong_dan
            with open(duong_dan, "rb") as f:
                self.checksum = hashlib.sha256(f.read()).hexdigest()
            self.is_loaded = True
            self.ADAPTER_MODE = "NATIVE"
            return True
        except Exception:
            self.is_loaded = False
            self.ADAPTER_MODE = "FALLBACK_TO_PRIMARY_MODEL"
            return False

    def get_info(self) -> dict[str, Any]:
        info = super().get_info()
        info["adapter_mode"] = getattr(self, "ADAPTER_MODE", "FALLBACK_TO_PRIMARY_MODEL")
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
        x = tensor_512.to(self.device)
        with torch.no_grad():
            out = self.model(x)

        logits = out[0] if isinstance(out, (list, tuple)) else out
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
                "model_version": self.version,
                "model_checksum": self.checksum,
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

    def __init__(self, checkpoint_path: str | None = None, model_selection: dict | None = None):
        self._admission = _inference_admission_from_environment()
        self.adapters: dict[str, BaseModelAdapter] = {}
        self.primary_model_key = "attention_unet"
        self.ensemble_enabled = False

        # Register all supported model architectures
        self.model_selection = model_selection or {}
        model_selection = self.model_selection
        primary_adapter = AttentionUNetAdapter(
            weights_path=checkpoint_path,
            architecture=model_selection.get("architecture", "auto"),
            input_normalization=model_selection.get("input_normalization"),
            threshold=model_selection.get("threshold"),
            horizontal_flip_tta=model_selection.get("horizontal_flip_tta", False),
            expected_checkpoint_sha256=model_selection.get("checkpoint_sha256"),
            model_version=model_selection.get("model_version"),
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
        adapter = self.adapters.get(self.primary_model_key)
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
        use_gradient_watershed: bool = False,
        **kwargs: Any,
    ) -> dict[str, Any]:
        if model_key is None:
            adapter = self.lay_bo_chuyen_doi_chinh()
        else:
            adapter = self.adapters.get(model_key)
            if adapter is None:
                raise ValueError(f"Unknown model key '{model_key}'.")
            if getattr(adapter, "ADAPTER_MODE", None) == "FALLBACK_TO_PRIMARY_MODEL":
                raise ValueError(
                    f"Model '{model_key}' has no native loaded implementation; use the selected primary model."
                )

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
        primary = self.adapters.get(self.primary_model_key)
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
        architecture = primary.engine.architecture_name if primary and primary.is_loaded else None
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
