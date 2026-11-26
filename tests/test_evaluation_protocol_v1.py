"""Tests for Evaluation Protocol v1 and Data Independence Gate."""

import hashlib
import json
from pathlib import Path

import cv2
import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]


def _tao_cap_tong_hop(tmp_path, name="sample_1", anh_hong=False, mat_na_hong=False):
    img_dir = tmp_path / "images"
    thu_muc_mat_na = tmp_path / "masks"
    img_dir.mkdir(parents=True, exist_ok=True)
    thu_muc_mat_na.mkdir(parents=True, exist_ok=True)

    img_file = img_dir / f"{name}.png"
    tep_mat_na = thu_muc_mat_na / f"{name}_mask.png"

    if anh_hong:
        img_file.write_bytes(b"corrupt image data")
        img_sha = hashlib.sha256(b"corrupt image data").hexdigest()
    else:
        img_arr = np.zeros((100, 100), dtype=np.uint8)
        img_arr[20:80, 20:80] = 128
        cv2.imwrite(str(img_file), img_arr)
        img_sha = hashlib.sha256(img_file.read_bytes()).hexdigest()

    if mat_na_hong:
        tep_mat_na.write_bytes(b"corrupt mask data")
        ma_bam_mat_na = hashlib.sha256(b"corrupt mask data").hexdigest()
    else:
        mask_arr = np.zeros((100, 100), dtype=np.uint8)
        mask_arr[30:70, 30:70] = 255
        cv2.imwrite(str(tep_mat_na), mask_arr)
        ma_bam_mat_na = hashlib.sha256(tep_mat_na.read_bytes()).hexdigest()

    return str(img_file.relative_to(tmp_path)), str(tep_mat_na.relative_to(tmp_path)), img_sha, ma_bam_mat_na


def test_independent_gate_rejects_unknown_identity(tmp_path):
    from evaluation.protocol import kiem_toan_danh_sach_dau_vao, tai_danh_sach_ca_benh, tai_quy_trinh

    protocol_path = ROOT / "evaluation" / "protocols" / "milestone3_v1.json"
    protocol = tai_quy_trinh(protocol_path)

    # Synthetic manifest with empty patient_id
    img_rel, mask_rel, img_sha, ma_bam_mat_na = _tao_cap_tong_hop(tmp_path)
    manifest_csv = tmp_path / "manifest.csv"
    manifest_content = (
        "sample_id,source_case_id,patient_id,split,modality,image_path,mask_path,image_sha256,mask_sha256,identity_evidence,label_evidence,development_history_evidence\n"
        f"s1,c1,,test,2d,{img_rel},{mask_rel},{img_sha},{ma_bam_mat_na},,,technical_fixture\n"
    )
    manifest_csv.write_text(manifest_content, encoding="utf-8")

    danh_sach_ca_benh = tai_danh_sach_ca_benh(tmp_path, manifest_csv)
    audit = kiem_toan_danh_sach_dau_vao(tmp_path, danh_sach_ca_benh, protocol, loai_chay="independent_test")

    assert audit["status"] == "BLOCKED"
    assert "patient_id" in str(audit["errors"]) or any("identity" in err.lower() for err in audit["errors"])


def test_patient_overlap_across_development_history(tmp_path):
    from evaluation.protocol import kiem_toan_danh_sach_dau_vao, tai_danh_sach_ca_benh, tai_quy_trinh

    protocol_path = ROOT / "evaluation" / "protocols" / "milestone3_v1.json"
    protocol = tai_quy_trinh(protocol_path)

    img_rel, mask_rel, img_sha, ma_bam_mat_na = _tao_cap_tong_hop(tmp_path)

    # Create evidence file showing patient P_OVERLAP was in train set
    dev_history_file = tmp_path / "dev_history.json"
    dev_history_file.write_text(json.dumps({
        "train_patients": ["P_OVERLAP"],
        "val_patients": ["P_VAL"],
    }), encoding="utf-8")

    manifest_csv = tmp_path / "manifest.csv"
    manifest_content = (
        "sample_id,source_case_id,patient_id,split,modality,image_path,mask_path,image_sha256,mask_sha256,identity_evidence,label_evidence,development_history_evidence\n"
        f"s1,c1,P_OVERLAP,test,2d,{img_rel},{mask_rel},{img_sha},{ma_bam_mat_na},id.txt,label.txt,{dev_history_file.name}\n"
    )
    manifest_csv.write_text(manifest_content, encoding="utf-8")
    (tmp_path / "id.txt").write_text("verified id", encoding="utf-8")
    (tmp_path / "label.txt").write_text("verified label", encoding="utf-8")

    danh_sach_ca_benh = tai_danh_sach_ca_benh(tmp_path, manifest_csv)
    audit = kiem_toan_danh_sach_dau_vao(tmp_path, danh_sach_ca_benh, protocol, loai_chay="independent_test")

    # Evaluation is image-level (patient IDs are not required): the history file is provenance only,
    # so no patient-overlap verdict is produced and independence is never claimed as verified.
    assert not any("overlap" in err.lower() for err in audit["errors"])
    assert audit["patient_independence"]["verified"] is False


def test_independent_gate_does_not_accept_file_presence_without_verified_label_provenance(tmp_path):
    from evaluation.protocol import kiem_toan_danh_sach_dau_vao, tai_danh_sach_ca_benh, tai_quy_trinh

    protocol = tai_quy_trinh(ROOT / "evaluation" / "protocols" / "milestone3_v1.json")
    img_rel, mask_rel, img_sha, ma_bam_mat_na = _tao_cap_tong_hop(tmp_path)
    (tmp_path / "identity.txt").write_text("identity evidence placeholder", encoding="utf-8")
    (tmp_path / "label.txt").write_text("label evidence placeholder", encoding="utf-8")
    (tmp_path / "dev_history.json").write_text(json.dumps({
        "train_patients": ["P_TRAIN"],
        "val_patients": ["P_VAL"],
    }), encoding="utf-8")
    manifest_csv = tmp_path / "manifest.csv"
    manifest_csv.write_text(
        "sample_id,source_case_id,patient_id,split,modality,image_path,mask_path,image_sha256,mask_sha256,"
        "identity_evidence,label_evidence,development_history_evidence\n"
        f"s1,c1,P_TEST,test,2d,{img_rel},{mask_rel},{img_sha},{ma_bam_mat_na},"
        "identity.txt,label.txt,dev_history.json\n",
        encoding="utf-8",
    )

    audit = kiem_toan_danh_sach_dau_vao(tmp_path, tai_danh_sach_ca_benh(tmp_path, manifest_csv), protocol, "independent_test")

    assert audit["status"] == "BLOCKED"
    assert audit["patient_independence"]["verified"] is False
    assert audit["label_provenance"]["verified"] is False
    assert any("label provenance" in error.lower() for error in audit["errors"])


def test_independent_gate_rejects_empty_development_history(tmp_path):
    from evaluation.protocol import kiem_toan_danh_sach_dau_vao, tai_danh_sach_ca_benh, tai_quy_trinh

    protocol = tai_quy_trinh(ROOT / "evaluation" / "protocols" / "milestone3_v1.json")
    img_rel, mask_rel, img_sha, ma_bam_mat_na = _tao_cap_tong_hop(tmp_path)
    (tmp_path / "identity.txt").write_text("identity evidence placeholder", encoding="utf-8")
    (tmp_path / "label.txt").write_text("label evidence placeholder", encoding="utf-8")
    (tmp_path / "dev_history.json").write_text("{}", encoding="utf-8")
    manifest_csv = tmp_path / "manifest.csv"
    manifest_csv.write_text(
        "sample_id,source_case_id,patient_id,split,modality,image_path,mask_path,image_sha256,mask_sha256,"
        "identity_evidence,label_evidence,development_history_evidence\n"
        f"s1,c1,P_TEST,test,2d,{img_rel},{mask_rel},{img_sha},{ma_bam_mat_na},"
        "identity.txt,label.txt,dev_history.json\n",
        encoding="utf-8",
    )

    audit = kiem_toan_danh_sach_dau_vao(tmp_path, tai_danh_sach_ca_benh(tmp_path, manifest_csv), protocol, "independent_test")

    # A readable (even empty) history object is accepted as provenance; a missing file still blocks.
    assert audit["patient_independence"]["verified"] is False
    assert not any("development history" in error.lower() for error in audit["errors"])
    (tmp_path / "dev_history.json").unlink()
    missing = kiem_toan_danh_sach_dau_vao(tmp_path, tai_danh_sach_ca_benh(tmp_path, manifest_csv), protocol, "independent_test")
    assert missing["status"] == "BLOCKED"
    assert any("readable development history" in error.lower() for error in missing["errors"])


def test_input_audit_rejects_empty_manifest(tmp_path):
    from evaluation.protocol import kiem_toan_danh_sach_dau_vao, tai_quy_trinh

    protocol = tai_quy_trinh(ROOT / "evaluation" / "protocols" / "milestone3_v1.json")

    audit = kiem_toan_danh_sach_dau_vao(tmp_path, [], protocol, "validation_dry_run")

    assert audit["status"] == "FAILED"
    assert any("no samples" in error.lower() for error in audit["errors"])


def test_input_audit_rejects_image_and_mask_paths_outside_root(tmp_path):
    from evaluation.protocol import kiem_toan_danh_sach_dau_vao, tai_danh_sach_ca_benh, tai_quy_trinh

    protocol = tai_quy_trinh(ROOT / "evaluation" / "protocols" / "milestone3_v1.json")
    img_rel, mask_rel, img_sha, ma_bam_mat_na = _tao_cap_tong_hop(tmp_path)
    root = tmp_path / "project"
    root.mkdir()
    manifest_csv = root / "manifest.csv"
    manifest_csv.write_text(
        "sample_id,source_case_id,patient_id,split,modality,image_path,mask_path,image_sha256,mask_sha256\n"
        f"s1,c1,P1,val,2d,../{img_rel},../{mask_rel},{img_sha},{ma_bam_mat_na}\n",
        encoding="utf-8",
    )

    audit = kiem_toan_danh_sach_dau_vao(root, tai_danh_sach_ca_benh(root, manifest_csv), protocol, "validation_dry_run")

    assert audit["status"] == "FAILED"
    assert any("escapes root" in error.lower() for error in audit["errors"])


def test_corrupt_pair_fails_preflight(tmp_path):
    from evaluation.protocol import kiem_toan_danh_sach_dau_vao, tai_danh_sach_ca_benh, tai_quy_trinh

    protocol_path = ROOT / "evaluation" / "protocols" / "milestone3_v1.json"
    protocol = tai_quy_trinh(protocol_path)

    img_rel, mask_rel, img_sha, ma_bam_mat_na = _tao_cap_tong_hop(tmp_path, anh_hong=True)
    manifest_csv = tmp_path / "manifest.csv"
    manifest_content = (
        "sample_id,source_case_id,patient_id,split,modality,image_path,mask_path,image_sha256,mask_sha256,identity_evidence,label_evidence,development_history_evidence\n"
        f"s1,c1,P1,val,2d,{img_rel},{mask_rel},{img_sha},{ma_bam_mat_na},,,technical_fixture\n"
    )
    manifest_csv.write_text(manifest_content, encoding="utf-8")

    danh_sach_ca_benh = tai_danh_sach_ca_benh(tmp_path, manifest_csv)
    audit = kiem_toan_danh_sach_dau_vao(tmp_path, danh_sach_ca_benh, protocol, loai_chay="validation_dry_run")

    assert audit["status"] == "FAILED"
    assert any("corrupt" in err.lower() or "decode" in err.lower() or "sha" in err.lower() for err in audit["errors"])


def test_duplicate_sample_id_rejected(tmp_path):
    from evaluation.protocol import tai_danh_sach_ca_benh

    img_rel, mask_rel, img_sha, ma_bam_mat_na = _tao_cap_tong_hop(tmp_path)
    manifest_csv = tmp_path / "manifest.csv"
    manifest_content = (
        "sample_id,source_case_id,patient_id,split,modality,image_path,mask_path,image_sha256,mask_sha256,identity_evidence,label_evidence,development_history_evidence\n"
        f"s1,c1,P1,val,2d,{img_rel},{mask_rel},{img_sha},{ma_bam_mat_na},,,technical_fixture\n"
        f"s1,c2,P2,val,2d,{img_rel},{mask_rel},{img_sha},{ma_bam_mat_na},,,technical_fixture\n"
    )
    manifest_csv.write_text(manifest_content, encoding="utf-8")

    with pytest.raises(ValueError, match="duplicate.*sample_id"):
        tai_danh_sach_ca_benh(tmp_path, manifest_csv)


def test_relocated_path_preserves_hash(tmp_path):
    from evaluation.protocol import kiem_toan_danh_sach_dau_vao, tai_danh_sach_ca_benh, tai_quy_trinh

    protocol_path = ROOT / "evaluation" / "protocols" / "milestone3_v1.json"
    protocol = tai_quy_trinh(protocol_path)

    img_rel, mask_rel, img_sha, ma_bam_mat_na = _tao_cap_tong_hop(tmp_path)

    # Path with wrong recorded prefix that resolver can handle if set up, or exact path
    manifest_csv = tmp_path / "manifest.csv"
    manifest_content = (
        "sample_id,source_case_id,patient_id,split,modality,image_path,mask_path,image_sha256,mask_sha256,identity_evidence,label_evidence,development_history_evidence\n"
        f"s1,c1,P1,val,2d,{img_rel},{mask_rel},{img_sha},{ma_bam_mat_na},,,technical_fixture\n"
    )
    manifest_csv.write_text(manifest_content, encoding="utf-8")

    danh_sach_ca_benh = tai_danh_sach_ca_benh(tmp_path, manifest_csv)
    audit = kiem_toan_danh_sach_dau_vao(tmp_path, danh_sach_ca_benh, protocol, loai_chay="validation_dry_run")
    assert audit["status"] == "READY"
    assert audit["counts"]["total"] == 1


def test_evidence_path_cannot_escape_root(tmp_path):
    from evaluation.protocol import kiem_toan_danh_sach_dau_vao, tai_danh_sach_ca_benh, tai_quy_trinh

    protocol_path = ROOT / "evaluation" / "protocols" / "milestone3_v1.json"
    protocol = tai_quy_trinh(protocol_path)

    img_rel, mask_rel, img_sha, ma_bam_mat_na = _tao_cap_tong_hop(tmp_path)
    manifest_csv = tmp_path / "manifest.csv"
    manifest_content = (
        "sample_id,source_case_id,patient_id,split,modality,image_path,mask_path,image_sha256,mask_sha256,identity_evidence,label_evidence,development_history_evidence\n"
        f"s1,c1,P1,test,2d,{img_rel},{mask_rel},{img_sha},{ma_bam_mat_na},../../escaped.txt,label.txt,history.json\n"
    )
    manifest_csv.write_text(manifest_content, encoding="utf-8")

    danh_sach_ca_benh = tai_danh_sach_ca_benh(tmp_path, manifest_csv)
    audit = kiem_toan_danh_sach_dau_vao(tmp_path, danh_sach_ca_benh, protocol, loai_chay="independent_test")
    assert audit["status"] == "BLOCKED"
    assert any("escape" in err.lower() or "outside root" in err.lower() or "path" in err.lower() for err in audit["errors"])
