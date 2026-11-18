"""Bounded single-image research fit; does not register or deploy a model.

Run with ``python -m ai_training.finetune_follicle_case --help``.
"""

import argparse
import hashlib
import json
import time
from pathlib import Path

import cv2
import numpy as np
import torch

from ai_training.loss import ComboLoss
from ai_training.train_boosted_unetplusplus import build_boosted_model
from backend.services.inference_engine import _tai_checkpoint_da_xac_minh
from backend.services.morphology_extractor import separate_and_count_follicles
from backend.services.preprocessor import UltrasoundPreprocessor

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_METADATA = ROOT / "checkpoints/unetplusplus_resnet34_scse_overfit/run_config.json"


def sha256(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def load_confirmed_pair(image_path, mask_path, confirmation_path):
    """Validate the exact source files before allocating a model or output folder."""
    image = cv2.imread(str(image_path), cv2.IMREAD_COLOR)
    mask = cv2.imread(str(mask_path), cv2.IMREAD_UNCHANGED)
    if image is None or mask is None:
        raise ValueError("Image and semantic mask must both decode")
    if mask.ndim != 2 or mask.dtype != np.uint8 or image.shape[:2] != mask.shape:
        raise ValueError("Mask must be aligned source-coordinate uint8 grayscale")
    if not np.isin(mask, (0, 255)).all() or not np.any(mask == 255):
        raise ValueError("Semantic mask must contain foreground and only values 0/255")
    confirmation = json.loads(Path(confirmation_path).read_text(encoding="utf-8"))
    if confirmation.get("status") != "CLINICIAN_CONFIRMED_AS_REPORTED_BY_USER":
        raise ValueError("Single-case research requires user-reported clinician confirmation")
    for key, path in (("image_sha256", image_path), ("mask_sha256", mask_path)):
        if confirmation.get(key) != sha256(path):
            raise ValueError(f"Confirmation is not bound to this source: {key}")
    return image, mask, confirmation


def load_initial_metadata(metadata_path, checkpoint_path=None):
    metadata_path = Path(metadata_path)
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    if "scse" not in metadata.get("architecture", "").lower():
        raise ValueError("Initial metadata must describe scSE U-Net++")
    # Recorded absolute Windows paths may refer to a previous workspace.
    recorded_name = str(metadata["best_checkpoint"]).replace("\\", "/").split("/")[-1]
    checkpoint = Path(checkpoint_path) if checkpoint_path else metadata_path.parent / recorded_name
    if sha256(checkpoint) != metadata["best_checkpoint_sha256"]:
        raise ValueError("Initial checkpoint checksum mismatch")
    normalization = metadata["gray_normalization"]
    mean, std = float(normalization["mean"]), float(normalization["std"])
    threshold = float(metadata["threshold"])
    if not np.isfinite([mean, std, threshold]).all() or std <= 0 or not 0 < threshold < 1:
        raise ValueError("Invalid fixed normalization or probability threshold")
    return checkpoint, metadata, mean, std, threshold


def score_mask(prediction, reference):
    prediction, reference = prediction > 0, reference > 0
    intersection = int((prediction & reference).sum())
    denominator = int(prediction.sum() + reference.sum())
    union = int((prediction | reference).sum())
    return {
        "dice": 2 * intersection / denominator if denominator else 1.0,
        "iou": intersection / union if union else 1.0,
        "predicted_region_count": separate_and_count_follicles(prediction)["count"],
        "reference_region_count": separate_and_count_follicles(reference)["count"],
    }


def run(args):
    from backend.services.follicle_artifacts import export_follicle_artifacts

    if not 1 <= args.steps <= 180:
        raise ValueError("Optimizer steps must be between 1 and 180")
    image, reference, confirmation = load_confirmed_pair(args.image, args.mask, args.confirmation)
    checkpoint, metadata, mean, std, threshold = load_initial_metadata(args.initial_metadata, args.initial_checkpoint)
    output = Path(args.output)
    if output.exists():
        raise FileExistsError("Use a new experiment output directory")
    selection_path = ROOT / "evaluation/selected_model.json"
    selection_hash = sha256(selection_path) if selection_path.exists() else None
    torch.manual_seed(42)
    np.random.seed(42)
    torch.set_num_threads(4)
    device = torch.device(args.device or ("cuda" if torch.cuda.is_available() else "cpu"))
    if device.type == "cuda":
        torch.cuda.manual_seed_all(42)
        torch.backends.cudnn.benchmark = False
        torch.backends.cudnn.deterministic = True
    preprocessor = UltrasoundPreprocessor()
    tensor, _, transform, _ = preprocessor.preprocess_for_inference(image, enable_caliper_removal=False)
    x = ((tensor - mean) / std).to(device)
    target, _ = preprocessor.letterbox_resize((reference > 0).astype(np.uint8), la_mat_na=True)
    y = torch.from_numpy(target).float()[None, None].to(device)
    model = build_boosted_model(pretrained_weights=None)
    initial_hash, state = _tai_checkpoint_da_xac_minh(checkpoint, "cpu", metadata["best_checkpoint_sha256"])
    model.load_state_dict(state, strict=True)
    del state
    for parameter in model.encoder.parameters():
        parameter.requires_grad_(False)
    model.to(device).eval()  # Keep BatchNorm statistics frozen on this one image.
    optimizer = torch.optim.AdamW([p for p in model.parameters() if p.requires_grad], lr=2e-4, weight_decay=1e-4)
    criterion = ComboLoss()
    scaler = torch.amp.GradScaler("cuda", enabled=device.type == "cuda")

    def evaluate():
        with torch.inference_mode(), torch.amp.autocast("cuda", enabled=device.type == "cuda"):
            probability = model(x).sigmoid()
            if not args.no_tta:
                flipped = model(torch.flip(x, (-1,))).sigmoid()
                probability = (probability + torch.flip(flipped, (-1,))) / 2
        if not torch.isfinite(probability).all():
            raise RuntimeError("Nonfinite model output")
        binary = (probability[0, 0].float().cpu().numpy() >= threshold).astype(np.uint8)
        source_mask = preprocessor.inverse_letterbox_mask(binary, transform).astype(np.uint8) * 255
        return score_mask(source_mask, reference), source_mask

    def save_checkpoint():
        torch.save({k: v.detach().cpu() for k, v in model.state_dict().items()}, output / "best_training_fit.pth")

    def write_json(name, value):
        (output / name).write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    baseline, before_mask = evaluate()
    output.mkdir(parents=True, exist_ok=False)
    config = {
        "experiment": "single_case_follicle_scse_decoder_finetune",
        "architecture": "unetplusplus_resnet34_scse",
        "decoder_attention_type": "scse",
        "training_samples": 1,
        "validation_samples": 0,
        "test_samples": 0,
        "evaluation_scope": "TRAINING_IMAGE_ONLY",
        "generalization_validated": False,
        "region_semantics": "UNCONFIRMED",
        "calibrated": False,
        "annotation_confirmation": confirmation,
        "official_training_eligible": False,
        "initial_checkpoint": str(checkpoint),
        "initial_checkpoint_sha256": initial_hash,
        "initial_metadata": str(args.initial_metadata),
        "initial_metadata_sha256": sha256(args.initial_metadata),
        "initial_checkpoint_training_scope": "full_cohort_overfit; initialization only; no independent validation claim",
        "source_image_sha256": sha256(args.image),
        "reference_mask_sha256": sha256(args.mask),
        "input_normalization": {"mean": mean, "std": std},
        "preprocessing": "preprocess_for_inference; caliper removal disabled; nearest-neighbor mask letterbox 512",
        "frozen_modules": ["encoder", "all BatchNorm running statistics"],
        "loss": "0.5 BCEWithLogitsLoss + 0.5 SoftDiceLoss",
        "optimizer": "AdamW",
        "learning_rate": 2e-4,
        "weight_decay": 1e-4,
        "seed": 42,
        "batch_size": 1,
        "maximum_optimizer_steps": args.steps,
        "threshold": threshold,
        "horizontal_flip_tta": not args.no_tta,
        "augmentation": "alternate native and matching horizontal flip",
        "checkpoint_selection": "highest training-image Dice including initialization; no count criterion",
        "early_stop": None,
        "device": str(device),
        "deployment_status": "NOT_DEPLOYED",
        "disease_classifier_changed": False,
    }
    write_json("run_config.json", config)
    export_follicle_artifacts(output, image, before_mask, "before")
    export_follicle_artifacts(output, image, reference, "reference")
    best_dice, best_step, history = baseline["dice"], 0, []
    save_checkpoint()
    started = time.perf_counter()
    for step in range(1, args.steps + 1):
        inputs, targets = (torch.flip(x, (-1,)), torch.flip(y, (-1,))) if step % 2 == 0 else (x, y)
        optimizer.zero_grad(set_to_none=True)
        with torch.amp.autocast("cuda", enabled=device.type == "cuda"):
            loss = criterion(model(inputs), targets)
        if not torch.isfinite(loss):
            raise RuntimeError("Nonfinite training loss")
        scaler.scale(loss).backward()
        scaler.step(optimizer)
        scaler.update()
        if step % 10 == 0 or step == args.steps:
            metrics, _ = evaluate()
            row = {"step": step, "loss": float(loss.detach()), **metrics}
            history.append(row)
            write_json("history.json", history)
            print(json.dumps(row), flush=True)
            if metrics["dice"] > best_dice:
                best_dice, best_step = metrics["dice"], step
                save_checkpoint()
    model.load_state_dict(
        torch.load(output / "best_training_fit.pth", map_location=device, weights_only=True), strict=True
    )
    final, after_mask = evaluate()
    analysis = export_follicle_artifacts(output, image, after_mask, "after")
    report = {
        "evaluation_scope": "TRAINING_IMAGE_ONLY",
        "generalization_validated": False,
        "region_semantics": "UNCONFIRMED",
        "calibrated": False,
        "before": baseline,
        "after": final,
        "best_step": best_step,
        "optimizer_steps": args.steps,
        "duration_seconds": round(time.perf_counter() - started, 2),
        "checkpoint_sha256": sha256(output / "best_training_fit.pth"),
        "serving_selection_unchanged": sha256(selection_path) == selection_hash if selection_hash else None,
        "count_absolute_error": abs(final["predicted_region_count"] - final["reference_region_count"]),
        "deployment_status": "NOT_DEPLOYED",
        "disease_classifier_changed": False,
        "artifact_count": analysis["count"],
    }
    write_json("training_fit_report.json", report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", type=Path, required=True)
    parser.add_argument("--mask", type=Path, required=True)
    parser.add_argument("--confirmation", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--initial-metadata", type=Path, default=DEFAULT_METADATA)
    parser.add_argument("--initial-checkpoint", type=Path)
    parser.add_argument("--steps", type=int, default=180)
    parser.add_argument("--device")
    parser.add_argument("--no-tta", action="store_true")
    print(json.dumps(run(parser.parse_args())), flush=True)


if __name__ == "__main__":
    main()
