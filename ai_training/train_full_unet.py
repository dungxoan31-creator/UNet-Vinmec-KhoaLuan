"""Train Standard U-Net on an image-level Train/Validation split."""

import argparse
import hashlib
import json
import time
from pathlib import Path

import torch
from torch.optim import AdamW
from torch.optim.lr_scheduler import CosineAnnealingLR
from torch.utils.data import DataLoader

from ai_training.train_baseline_unet import ComboLoss, tinh_batch_dice, tai_danh_sach_tap_du_lieu_huan_luyen_kiem_dinh
from backend.models.unet import StandardUNet


def huan_luyen_day_du(thu_muc_tap_chia: Path, thu_muc_dau_ra: Path, epochs: int = 12, kich_thuoc_batch: int = 2) -> Path:
    if epochs < 1 or kich_thuoc_batch < 1:
        raise ValueError("Epochs and batch size must be positive")

    thu_muc_tap_chia = Path(thu_muc_tap_chia)
    tap_du_lieu_huan_luyen, tap_du_lieu_kiem_dinh, manifest = tai_danh_sach_tap_du_lieu_huan_luyen_kiem_dinh(thu_muc_tap_chia)
    thu_muc_dau_ra = Path(thu_muc_dau_ra)
    thu_muc_dau_ra.mkdir(parents=True, exist_ok=True)
    train_loader = DataLoader(tap_du_lieu_huan_luyen, batch_size=kich_thuoc_batch, shuffle=True, num_workers=0)
    val_loader = DataLoader(tap_du_lieu_kiem_dinh, batch_size=kich_thuoc_batch, shuffle=False, num_workers=0)

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    mo_hinh = StandardUNet(in_channels=1, num_classes=1, base_filters=32).to(device)
    criterion = ComboLoss(bce_weight=0.5, dice_weight=0.5)
    optimizer = AdamW(mo_hinh.parameters(), lr=1e-3, weight_decay=1e-4)
    scheduler = CosineAnnealingLR(optimizer, T_max=epochs, eta_min=1e-6)
    scaler = torch.amp.GradScaler("cuda", enabled=device.type == "cuda")
    duong_dan_lich_su = thu_muc_dau_ra / "full_unet_training_history.json"
    latest = thu_muc_dau_ra / "full_unet_latest.pth"
    final = thu_muc_dau_ra / "full_unet_final.pth"
    lich_su = []
    best_val_dice = float("-inf")
    started = time.time()
    print(
        f"Training {len(tap_du_lieu_huan_luyen)} image-level training pairs on {device}; "
        f"validation pairs={len(tap_du_lieu_kiem_dinh)}, {epochs} epochs, batch size {kich_thuoc_batch}",
        flush=True,
    )

    for epoch in range(1, epochs + 1):
        mo_hinh.train()
        train_loss_sum = train_dice_sum = 0.0
        optimizer_steps = 0
        for batch in train_loader:
            danh_sach_anh = batch["image"].to(device)
            danh_sach_mat_na = batch["mask"].to(device)
            optimizer.zero_grad(set_to_none=True)
            with torch.amp.autocast("cuda", enabled=device.type == "cuda"):
                logits = mo_hinh(danh_sach_anh)
                loss = criterion(logits, danh_sach_mat_na)
            scaler.scale(loss).backward()
            previous_scale = scaler.get_scale()
            scaler.step(optimizer)
            scaler.update()
            optimizer_steps += scaler.get_scale() >= previous_scale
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

        if optimizer_steps:
            scheduler.step()
        train_loss = train_loss_sum / len(tap_du_lieu_huan_luyen)
        train_dice = train_dice_sum / len(tap_du_lieu_huan_luyen)
        val_dice = val_dice_sum / len(tap_du_lieu_kiem_dinh)
        improved = val_dice > best_val_dice
        if improved:
            best_val_dice = val_dice
            torch.save(mo_hinh.state_dict(), latest)
        ban_ghi = {
            "epoch": epoch,
            "train_loss": train_loss,
            "train_dice": train_dice,
            "val_dice": val_dice,
            "is_best": improved,
        }
        lich_su.append(ban_ghi)
        duong_dan_lich_su.write_text(json.dumps(lich_su, indent=2) + "\n", encoding="utf-8")
        print(
            f"Epoch {epoch}/{epochs}: loss={train_loss:.4f}, "
            f"train_dice={train_dice:.4f}, val_dice={val_dice:.4f}",
            flush=True,
        )

    if not latest.is_file():
        raise RuntimeError("Validation did not produce a selectable checkpoint")
    latest.replace(final)
    digest = hashlib.sha256(final.read_bytes()).hexdigest()
    manifest_path = thu_muc_tap_chia / "manifest.json"
    run_config = {
        "architecture": "Standard U-Net (base_filters=32)",
        "identity_status": "image_level_verified",
        "split_level": "image-level",
        "patient_level_independence_verified": False,
        "split_dir": str(thu_muc_tap_chia.resolve()),
        "split_manifest_sha256": hashlib.sha256(manifest_path.read_bytes()).hexdigest(),
        "train_count": len(tap_du_lieu_huan_luyen),
        "validation_count": len(tap_du_lieu_kiem_dinh),
        "test_split_image_data_used": False,
        "selection_metric": "validation Dice",
        "best_validation_dice": best_val_dice,
        "checkpoint": str(final.resolve()),
        "checkpoint_sha256": digest,
        "duration_seconds": round(time.time() - started, 2),
    }
    (thu_muc_dau_ra / "full_unet_run_config.json").write_text(
        json.dumps(run_config, indent=2) + "\n", encoding="utf-8"
    )
    print(f"Finished in {(time.time() - started) / 60:.1f} min; checkpoint={final}; sha256={digest}", flush=True)
    return final


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--split-dir",
        type=Path,
        default=Path("ai_training/splits/unified_vinmec_clean_2026-10-06"),
    )
    parser.add_argument("--output-dir", type=Path, default=Path("checkpoints/full_unet"))
    parser.add_argument("--epochs", type=int, default=12)
    parser.add_argument("--batch-size", type=int, default=2)
    args = parser.parse_args()
    huan_luyen_day_du(args.split_dir, args.output_dir, args.epochs, args.batch_size)
