"""Module 3 candidate: ResNet34, identical runtime preprocessing, stronger training recipe.

Protocol: the 469-image validation list is never read during training.
--holdout carves a stratified inner validation from the 1000 train images (diagnostic only);
the final candidate trains on all 1000 for a fixed schedule and keeps the LAST epoch.
"""
import argparse
import hashlib
import json
import random
import sys
import time
from pathlib import Path

import cv2
import numpy as np
import torch
import torch.nn as nn
from torch.utils.data import DataLoader, Dataset, WeightedRandomSampler

ROOT = Path(r"E:\UNet-Vinmec-KhoaLuan")
sys.path.insert(0, str(ROOT))
from ai_training.train_classifier_8class import (
    compute_multiclass_metrics,
    phan_tich_danh_sach_nhan_lop,
    xay_dung_mo_hinh_bo_phan_loai,
)
from backend.services.pcos_classifier import tensor_pcos_letterbox

MEAN = np.array((0.485, 0.456, 0.406), np.float32); STD = np.array((0.229, 0.224, 0.225), np.float32)


def letterbox_rgb_u8(path, size):
    # Same steps as runtime tensor_pcos_letterbox, stopping before normalisation.
    img = cv2.imread(str(path), cv2.IMREAD_COLOR)
    lab = cv2.cvtColor(img, cv2.COLOR_BGR2LAB)
    lab[:, :, 0] = cv2.createCLAHE(2.0, (8, 8)).apply(lab[:, :, 0])
    rgb = cv2.cvtColor(lab, cv2.COLOR_LAB2RGB)
    h, w = rgb.shape[:2]; s = min(size / w, size / h)
    nw, nh = max(1, round(w * s)), max(1, round(h * s))
    r = cv2.resize(rgb, (nw, nh), interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_LINEAR)
    c = np.zeros((size, size, 3), np.uint8); x, y = (size - nw) // 2, (size - nh) // 2
    c[y:y + nh, x:x + nw] = r
    return c


def augment(img):
    size = img.shape[0]
    if random.random() < 0.5:
        img = img[:, ::-1]
    ang = random.uniform(-15, 15); sc = random.uniform(0.85, 1.15)
    tx, ty = random.uniform(-0.08, 0.08) * size, random.uniform(-0.08, 0.08) * size
    M = cv2.getRotationMatrix2D((size / 2, size / 2), ang, sc); M[:, 2] += (tx, ty)
    img = cv2.warpAffine(np.ascontiguousarray(img), M, (size, size), flags=cv2.INTER_LINEAR, borderValue=0)
    f = img.astype(np.float32)
    f = f * random.uniform(0.8, 1.2) + random.uniform(-20, 20)
    if random.random() < 0.3:
        g = random.uniform(0.7, 1.4); f = 255.0 * np.power(np.clip(f, 0, 255) / 255.0, g)
    if random.random() < 0.3:
        f = f * np.random.gamma(8.0, 1 / 8.0, size=f.shape[:2])[..., None]  # multiplicative speckle
    if random.random() < 0.2:
        f = cv2.GaussianBlur(f, (0, 0), random.uniform(0.5, 1.2))
    return np.clip(f, 0, 255).astype(np.uint8)


class DS(Dataset):
    def __init__(self, recs, size, train):
        self.r, self.size, self.train = recs, size, train
        self.cached = [letterbox_rgb_u8(r["image_path"], size) for r in recs]
    def __len__(self):
        return len(self.r)
    def __getitem__(self, i):
        img = self.cached[i].copy()
        if self.train:
            img = augment(img)
        x = (img.astype(np.float32) / 255.0 - MEAN) / STD
        return torch.from_numpy(x.transpose(2, 0, 1).copy()), self.r[i]["label"]


def evaluate(model, recs, dev, tta=False):
    model.eval(); logits = []
    with torch.inference_mode():
        for r in recs:
            img = cv2.imread(str(r["image_path"]), cv2.IMREAD_COLOR)
            x = tensor_pcos_letterbox(img).to(dev)  # exact runtime path
            lo = model(x).float()
            if tta:
                lo = (lo.softmax(1) + model(torch.flip(x, dims=[3])).float().softmax(1)).log()
            logits.append(lo.cpu())
    return torch.cat(logits)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True); ap.add_argument("--epochs", type=int, default=40)
    ap.add_argument("--bs", type=int, default=16); ap.add_argument("--lr", type=float, default=3e-4)
    ap.add_argument("--wd", type=float, default=0.05); ap.add_argument("--ls", type=float, default=0.1)
    ap.add_argument("--size", type=int, default=256); ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--holdout", type=float, default=0.0)
    ap.add_argument("--fold", type=int, default=-1)
    a = ap.parse_args()
    random.seed(a.seed); np.random.seed(a.seed); torch.manual_seed(a.seed)
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    recs = phan_tich_danh_sach_nhan_lop(ROOT / "dataset/metadata/vinmec_2d_train_cls.txt", ROOT / "dataset/2d/images")
    hold = []
    if a.holdout > 0:
        rng = random.Random(1234); by = {}
        for r in recs: by.setdefault(r["label"], []).append(r)
        tr = []
        for k, v in sorted(by.items()):
            v = sorted(v, key=lambda r: r["image_id"]); rng.shuffle(v); n = max(2, round(len(v) * a.holdout))
            hold += v[:n]; tr += v[n:]
        recs = tr
    if a.fold >= 0:  # stratified 5-fold OOF
        rng = random.Random(1234); by = {}; tr = []
        for r in recs: by.setdefault(r["label"], []).append(r)
        for k, v in sorted(by.items()):
            v = sorted(v, key=lambda r: r["image_id"]); rng.shuffle(v)
            for i, r in enumerate(v): (hold if i % 5 == a.fold else tr).append(r)
        recs = tr
    counts = np.bincount([r["label"] for r in recs], minlength=8)
    w = [1.0 / counts[r["label"]] for r in recs]
    sampler = WeightedRandomSampler(w, num_samples=len(recs), replacement=True, generator=torch.Generator().manual_seed(a.seed))
    dl = DataLoader(DS(recs, a.size, True), batch_size=a.bs, sampler=sampler, num_workers=0, drop_last=True)
    dev = torch.device("cuda")
    model = xay_dung_mo_hinh_bo_phan_loai(8, 3, pretrained=True).to(dev)
    head = list(model.fc.parameters()); body = [p for n, p in model.named_parameters() if not n.startswith("fc.")]
    opt = torch.optim.AdamW([{"params": body, "lr": a.lr / 3}, {"params": head, "lr": a.lr}], weight_decay=a.wd)
    steps = a.epochs * len(dl)
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=[a.lr / 3, a.lr], total_steps=steps, pct_start=0.1)
    crit = nn.CrossEntropyLoss(label_smoothing=a.ls); scaler = torch.amp.GradScaler()
    hist = []
    for ep in range(1, a.epochs + 1):
        model.train(); t = time.time(); tot = 0.0
        for x, y in dl:
            x, y = x.to(dev, non_blocking=True), y.to(dev)
            opt.zero_grad(set_to_none=True)
            with torch.autocast("cuda", dtype=torch.float16):
                loss = crit(model(x), y)
            scaler.scale(loss).backward(); scaler.step(opt); scaler.update(); sched.step()
            tot += loss.item() * x.shape[0]
        row = {"epoch": ep, "loss": round(tot / (len(dl) * a.bs), 4), "sec": round(time.time() - t, 1)}
        if hold and (ep % 5 == 0 or ep == a.epochs):
            m = compute_multiclass_metrics(evaluate(model, hold, dev), torch.tensor([r["label"] for r in hold]))
            row.update(acc=m["accuracy"], mf1=m["macro_f1"], bacc=m["balanced_accuracy"])
        hist.append(row); print(json.dumps(row), flush=True)
    sd = {k: v.detach().cpu() for k, v in model.state_dict().items()}
    torch.save(sd, out / "vinmec_resnet34_8class_last.pth")
    res = {"args": vars(a), "train_n": len(recs), "holdout_n": len(hold), "history": hist}
    if hold:
        y = torch.tensor([r["label"] for r in hold])
        res["holdout_last"] = compute_multiclass_metrics(evaluate(model, hold, dev), y)
        lt = evaluate(model, hold, dev, tta=True)
        res["holdout_last_tta"] = compute_multiclass_metrics(lt, y)
        np.save(out / "oof_tta_probs.npy", lt.exp().numpy() / 2); np.save(out / "oof_labels.npy", y.numpy())
    res["sha256"] = hashlib.sha256((out / "vinmec_resnet34_8class_last.pth").read_bytes()).hexdigest()
    (out / "result.json").write_text(json.dumps(res, indent=1))
    print("DONE", res.get("holdout_last", {}).get("accuracy"), res.get("holdout_last_tta", {}).get("accuracy"))


if __name__ == "__main__":
    main()
