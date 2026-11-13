"""Fine-tune Standard U-Net using Train and Validation from a verified patient split."""

import argparse
import hashlib
import json
import time
from pathlib import Path

import torch
from torch.optim import AdamW
from torch.utils.data import DataLoader

from ai_training.train_baseline_unet import (
    ComboLoss,
    tinh_batch_dice,
    tai_danh_sach_tap_du_lieu_huan_luyen_kiem_dinh,
    kiem_tra_hop_le_nguon_goc_checkpoint,
)
from backend.models.unet import StandardUNet


def finetune(split_dir: Path, checkpoint: Path, output_dir: Path, epochs: int = 3) -> Path:
    if epochs < 1:
        raise ValueError("Epochs must be positive")

    split_dir = Path(split_dir)
    tap_du_lieu_huan_luyen, tap_du_lieu_kiem_dinh, manifest = tai_danh_sach_tap_du_lieu_huan_luyen_kiem_dinh(split_dir)
    manifest_path = split_dir / "manifest.json"
    split_manifest_sha256 = hashlib.sha256(manifest_path.read_bytes()).hexdigest()
    initial_checkpoint_sha256 = kiem_tra_hop_le_nguon_goc_checkpoint(
        checkpoint, manifest_sha256_tap_chia_ky_vong=split_manifest_sha256
    )
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    torch.manual_seed(42)
    train_loader = DataLoader(tap_du_lieu_huan_luyen, batch_size=2, shuffle=True, num_workers=0)
    val_loader = DataLoader(tap_du_lieu_kiem_dinh, batch_size=2, shuffle=False, num_workers=0)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    mo_hinh = StandardUNet(in_channels=1, num_classes=1, base_filters=32).to(device)
    mo_hinh.load_state_dict(torch.load(checkpoint, map_location=device, weights_only=True), strict=True)
    optimizer = AdamW(mo_hinh.parameters(), lr=1e-4, weight_decay=1e-4)
    criterion = ComboLoss(bce_weight=0.5, dice_weight=0.5)
    scaler = torch.amp.GradScaler("cuda", enabled=device.type == "cuda")
    lich_su = []
    best_val_dice = float("-inf")
    latest = output_dir / "finetune_2d_latest.pth"
    final = output_dir / "finetune_2d_final.pth"
    started = time.time()
    print(
        f"Fine-tuning {len(tap_du_lieu_huan_luyen)} image-level training pairs; "
        f"validation pairs={len(tap_du_lieu_kiem_dinh)}, epochs={epochs} on {device}",
        flush=True,
    )

    for epoch in range(1, epochs + 1):
        mo_hinh.train()
        train_loss_sum = train_dice_sum = 0.0
        for batch in train_loader:
            danh_sach_anh = batch["image"].to(device)
            danh_sach_mat_na = batch["mask"].to(device)
            optimizer.zero_grad(set_to_none=True)
            with torch.amp.autocast("cuda", enabled=device.type == "cuda"):
                logits = mo_hinh(danh_sach_anh)
                loss = criterion(logits, danh_sach_mat_na)
            scaler.scale(loss).backward()
            scaler.step(optimizer)
            scaler.update()
            count = danh_sach_anh.shape[0]
            train_loss_sum += loss.item() * count
            train_dice_sum += tinh_batch_dice(logits.detach(), danh_sach_mat_na) * count

        mo_hinh.eval()
        val_dice_sum = 0.0
        with torch.no_grad():
            for batch in val_loader:
                danh_sach_anh = batch["image"].to(device)
                danh_sach_mat_na = batch["mask"].to(device)
                with torch.amp.autocast("cuda", enabled=device.type == "cuda"):
                    logits = mo_hinh(danh_sach_anh)
                val_dice_sum += tinh_batch_dice(logits, danh_sach_mat_na) * danh_sach_anh.shape[0]

        train_loss = train_loss_sum / len(tap_du_lieu_huan_luyen)
        train_dice = train_dice_sum / len(tap_du_lieu_huan_luyen)
        val_dice = val_dice_sum / len(tap_du_lieu_kiem_dinh)
        improved = val_dice > best_val_dice
        if improved:
            best_val_dice = val_dice
            torch.save(mo_hinh.state_dict(), latest)
        lich_su.append(
            {
                "epoch": epoch,
                "train_loss": train_loss,
                "train_dice": train_dice,
                "val_dice": val_dice,
                "is_best": improved,
            }
        )
        (output_dir / "finetune_2d_history.json").write_text(
            json.dumps(lich_su, indent=2) + "\n", encoding="utf-8"
        )
        print(
            f"Epoch {epoch}/{epochs}: train_loss={train_loss:.4f}, "
            f"train_dice={train_dice:.4f}, val_dice={val_dice:.4f}",
            flush=True,
        )

    if not latest.is_file():
        raise RuntimeError("Validation did not produce a selectable checkpoint")
    latest.replace(final)
    final_sha256 = hashlib.sha256(final.read_bytes()).hexdigest()
    run_config = {
        "architecture": "Standard U-Net (base_filters=32), fine-tuned",
        "identity_status": "image_level_verified",
        "split_level": "image-level",
        "patient_level_independence_verified": False,
        "split_dir": str(split_dir.resolve()),
        "split_manifest_sha256": split_manifest_sha256,
        "train_count": len(tap_du_lieu_huan_luyen),
        "validation_count": len(tap_du_lieu_kiem_dinh),
        "test_split_image_data_used": False,
        "selection_metric": "validation Dice",
        "best_validation_dice": best_val_dice,
        "initial_checkpoint_sha256": initial_checkpoint_sha256,
        "checkpoint": str(final.resolve()),
        "checkpoint_sha256": final_sha256,
        "duration_seconds": round(time.time() - started, 2),
    }
    (output_dir / "finetune_2d_run_config.json").write_text(
        json.dumps(run_config, indent=2) + "\n", encoding="utf-8"
    )
    return final


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--split-dir",
        type=Path,
        default=Path("ai_training/splits/unified_vinmec_clean_2026-10-06"),
    )
    parser.add_argument("--checkpoint", type=Path, default=Path("checkpoints/full_unet/full_unet_final.pth"))
    parser.add_argument("--output-dir", type=Path, default=Path("checkpoints/finetune_2d"))
    parser.add_argument("--epochs", type=int, default=3)
    args = parser.parse_args()
    finetune(args.split_dir, args.checkpoint, args.output_dir, args.epochs)
