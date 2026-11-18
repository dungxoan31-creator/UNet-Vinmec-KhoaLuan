"""Native nnU-Net technical runtime, independent of app/DB and clinical serving.

The 512 letterbox profile is a local research adaptation, not a claim of parity
with nnU-Net's native sliding-window predictor or an accuracy validation.
"""

import hashlib
import json
from pathlib import Path
from typing import Any

import numpy as np
import torch

DEFAULT_MANIFEST = Path(__file__).resolve().parents[2] / "evaluation/model_zoo/nnunet.json"
INPUT_PROFILE = "letterbox_512_zscore_research_v1"


def _bounded_bytes(path: Path, limit: int) -> bytes:
    with path.open("rb") as stream:
        content = stream.read(limit + 1)
    if len(content) > limit:
        raise ValueError("Model artifact exceeds the supported size limit")
    return content


def _verified_bytes(path: Path, expected: Any, limit: int) -> bytes:
    if not isinstance(expected, str) or len(expected) != 64:
        raise ValueError("Missing or invalid SHA-256 in research manifest")
    content = _bounded_bytes(path, limit)
    if hashlib.sha256(content).hexdigest() != expected:
        raise ValueError("Model artifact SHA-256 mismatch")
    return content


def _build_nnunet(plans: dict) -> torch.nn.Module:
    from dynamic_network_architectures.architectures.unet import PlainConvUNet

    config = plans["configurations"]["2d"]
    if config["normalization_schemes"] != ["ZScoreNormalization"] or config["use_mask_for_norm"] != [False]:
        raise ValueError("Unsupported nnU-Net normalization contract")
    architecture = config["architecture"]
    if architecture["network_class_name"] != "dynamic_network_architectures.architectures.unet.PlainConvUNet":
        raise ValueError("Only native 2D PlainConvUNet plans are supported")
    kwargs = dict(architecture["arch_kwargs"])
    # Never import executable paths supplied by JSON. Only these operators are supported.
    operators = {
        "conv_op": ("torch.nn.modules.conv.Conv2d", torch.nn.Conv2d),
        "norm_op": ("torch.nn.modules.instancenorm.InstanceNorm2d", torch.nn.InstanceNorm2d),
        "nonlin": ("torch.nn.LeakyReLU", torch.nn.LeakyReLU),
        "dropout_op": (None, None),
    }
    for key, (expected, operator) in operators.items():
        if kwargs.get(key) != expected:
            raise ValueError(f"Unsupported nnU-Net operator: {key}")
        kwargs[key] = operator
    if not 2 <= kwargs["n_stages"] <= 8 or any(not 1 <= n <= 512 for n in kwargs["features_per_stage"]):
        raise ValueError("Unsupported nnU-Net network size")
    return PlainConvUNet(**kwargs, input_channels=1, num_classes=2, deep_supervision=True)


def _restore_shared_state(model: torch.nn.Module, state: dict[str, torch.Tensor]) -> None:
    """Restore only true parameter aliases omitted by nnU-Net safetensors exports.

    This does not fill missing weights with initialization. Every distinct
    parameter still needs checkpoint data, and conflicting aliases are rejected.
    """
    aliases: dict[int, list[str]] = {}
    for key, value in model.state_dict(keep_vars=True).items():
        aliases.setdefault(id(value), []).append(key)
    for names in aliases.values():
        supplied = [state[name] for name in names if name in state]
        if not supplied:
            continue  # strict=True below reports the missing parameter.
        if any(not torch.equal(supplied[0], value) for value in supplied[1:]):
            raise ValueError("Checkpoint contains conflicting shared parameter aliases")
        for name in names:
            state.setdefault(name, supplied[0])
    model.load_state_dict(state, strict=True)


def load_research_nnunet(
    manifest_path: str | Path = DEFAULT_MANIFEST,
    checkpoint_path: str | None = None,
    device: str = "cpu",
) -> tuple[torch.nn.Module, dict[str, Any], str]:
    from safetensors.torch import load

    if device not in ("cpu", "cuda"):
        raise ValueError("Supported research devices: cpu, cuda")
    path = Path(manifest_path).resolve()
    manifest = json.loads(_bounded_bytes(path, 64 * 1024))
    if (
        manifest.get("model_id") != "nnunet"
        or manifest.get("research_only") is not True
        or manifest.get("input_profile") != INPUT_PROFILE
        or not isinstance(manifest.get("model_version"), str)
        or not manifest["model_version"].strip()
    ):
        raise ValueError("Invalid nnU-Net research manifest contract")
    plans_path = path.parent / manifest["plans"]
    checkpoint = Path(checkpoint_path) if checkpoint_path else path.parent / manifest["checkpoint"]
    plans_bytes = _verified_bytes(plans_path, manifest["plans_sha256"], 1024 * 1024)
    checkpoint_bytes = _verified_bytes(checkpoint, manifest["checkpoint_sha256"], 1024 * 1024 * 1024)
    # Hash and deserialize the same immutable bytes to avoid file replacement races.
    plans = json.loads(plans_bytes)
    state = load(checkpoint_bytes)
    state = {key: value for key, value in state.items() if not key.startswith(("optimizer_state", "__"))}
    if not state or any(not torch.isfinite(value).all().item() for value in state.values()):
        raise ValueError("Checkpoint must contain finite native network weights")
    model = _build_nnunet(plans)
    _restore_shared_state(model, state)
    model.to(device)
    model.eval()
    manifest["resolved_checkpoint"] = str(checkpoint.resolve())
    return model, manifest, hashlib.sha256(checkpoint_bytes).hexdigest()


def prepare_nnunet_input(gray: np.ndarray) -> torch.Tensor:
    if gray.shape != (512, 512) or not np.issubdtype(gray.dtype, np.number):
        raise ValueError("Research nnU-Net expects a numeric 512x512 grayscale letterbox")
    image = gray.astype(np.float32, copy=True)
    if not np.isfinite(image).all() or image.min() < 0 or image.max() > 255:
        raise ValueError("Research nnU-Net expects finite grayscale values in [0, 255]")
    image -= image.mean()
    image /= max(float(image.std()), 1e-8)
    return torch.from_numpy(image).unsqueeze(0).unsqueeze(0)
