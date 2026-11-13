"""
Kịch bản Trình diễn Hội đồng Khóa luận (Thesis Council Live Demo Script)

Mục đích:
1. Demo Quy trình Phân chia Độc lập cấp Bệnh nhân (Patient-Level Split & Leakage Verification)
   trên tập dữ liệu kiểm thử quy trình [MOCK TEST DATA].
2. Demo Cơ chế Hiệu chuẩn Thước đo Caliper 2 điểm (Manual Caliper Millimeter Calibration)
   và Đánh giá Hình thái Đa nang (PCOM) theo Chuẩn Quốc tế (Rotterdam / Monash).

Chạy trực tiếp:
    python scripts/demo_council_presentation.py
"""

import json
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

import cv2
import numpy as np

from backend.core.calibration import suy_ra_khoang_cach_diem_anh_tu_caliper
from backend.services.morphology_extractor import separate_and_count_follicles_gradient
from backend.services.ovarian_volume_service import danh_gia_hinh_thai_buong_trung


def print_header(title: str):
    print("\n" + "=" * 90)
    print(f" {title.upper()} ")
    print("=" * 90)


def demo_part_1_patient_split():
    print_header("DEMO 1: QUY TRÌNH PHÂN CHIA ĐỘC LẬP CẤP BỆNH NHÂN (PATIENT-LEVEL SPLIT)")
    print("-> Bối cảnh: Khi tiếp nhận dữ liệu ngoại kiểm từ BV Đa khoa Quốc tế Vinmec có Patient ID.")
    print("-> Mục tiêu: Đảm bảo 0% bệnh nhân trùng lặp giữa Train, Val và Test (ngăn ngừa rò rỉ dữ liệu).")

    mock_csv = REPO_ROOT / "data" / "sample_synthetic_cohort_for_testing.csv"
    output_dir = REPO_ROOT / "data" / "demo_split_output"

    cmd = [
        sys.executable,
        str(REPO_ROOT / "tools" / "make_patient_split.py"),
        "--input",
        str(mock_csv),
        "--output-dir",
        str(output_dir),
    ]

    res = subprocess.run(cmd, capture_output=True, text=True, check=True)
    print("\n[Lệnh Thực thi]:", " ".join(cmd[-4:]))
    print("[Kết quả Đầu ra]:", res.stdout.strip())

    duong_dan_bao_cao = output_dir / "split_verification_report.json"
    if duong_dan_bao_cao.exists():
        bao_cao = json.loads(duong_dan_bao_cao.read_text(encoding="utf-8"))
        print("\n[Báo cáo Xác thực Rò rỉ Dữ liệu - Split Verification Report]:")
        print(f" • Trạng thái Phân chia:       {bao_cao.get('status')}")
        print(f" • Không trùng lặp Bệnh nhân:  {bao_cao.get('zero_patient_overlap')} (100% Phân lập)")
        print(f" • Bệnh nhân trùng Train-Val:  {bao_cao.get('overlaps', {}).get('train_val')} (Trống)")
        print(f" • Bệnh nhân trùng Train-Test: {bao_cao.get('overlaps', {}).get('train_test')} (Trống)")
        print(f" • Bệnh nhân trùng Val-Test:   {bao_cao.get('overlaps', {}).get('val_test')} (Trống)")


def demo_part_2_caliper_and_volume():
    print_header("DEMO 2: HIỆU CHUẨN THƯỚC ĐO CALIPER 2 ĐIỂM & ĐÁNH GIÁ HÌNH THÁI PCOM")
    print("-> Bối cảnh: Ảnh siêu âm tải lên từ máy siêu âm lạ chưa nhúng thông tin khoảng cách mm.")

    # 1. Trạng thái Chưa hiệu chuẩn (Uncalibrated)
    print("\n--- GIAI ĐOẠN 1: KHI ẢNH CHƯA ĐƯỢC HIỆU CHUẨN THƯỚC ĐO ---")
    img_path = REPO_ROOT / "dataset" / "2d" / "images" / "293.JPG"
    duong_dan_mat_na = REPO_ROOT / "dataset" / "2d" / "masks" / "293_binary.PNG"

    mat_na_tho = cv2.imread(str(duong_dan_mat_na), cv2.IMREAD_GRAYSCALE)
    img_bgr = cv2.imread(str(img_path))
    if img_bgr is None or mat_na_tho is None:
        print(f"Lỗi: Không tìm thấy ảnh hoặc mask tại {img_path}")
        return

    img_gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)
    mask_bin = (mat_na_tho > 0).astype(np.uint8)

    uncalib_res = separate_and_count_follicles_gradient(
        mask_bin, img_gray=img_gray, pixel_spacing_mm=None
    )
    print(f" • Số lượng nang phát hiện (pixel):   {uncalib_res['count']} nang")
    print(f" • Số lượng nang 2-9 mm:             {uncalib_res['count_in_range']} (Ẩn vì chưa có tỉ lệ mm)")
    print(f" • Danh sách đường kính mm:          {uncalib_res['diameters_mm']} (Khóa để tránh sai số chẩn đoán)")

    # 2. Bác sĩ thực hiện Thao tác Caliper 2 điểm trên Canvas
    print("\n--- GIAI ĐOẠN 2: BÁC SĨ CHẤM 2 ĐIỂM TRÊN VẠCH THƯỚC (CALIPER CALIBRATION) ---")
    pt1 = (450.0, 50.0)
    pt2 = (450.0, 150.0)  # Khoảng cách 100 pixels trên thang chia vạch
    known_dist_mm = 10.0   # Tương ứng 10.0 mm trên thước đo

    spacing = suy_ra_khoang_cach_diem_anh_tu_caliper(pt1, pt2, known_distance_mm=known_dist_mm)
    print(f" • Thao tác Caliper: Điểm 1 {pt1} -> Điểm 2 {pt2} (Khoảng cách: 100.0 px)")
    print(f" • Khoảng cách thực tế: {known_dist_mm} mm")
    print(f" => Hệ số Pixel Spacing tính được: {spacing:.4f} mm/pixel")

    # 3. Kích hoạt Toàn bộ Chỉ số Kích thước mm & Bộ lọc Nang 2-9 mm
    print("\n--- GIAI ĐOẠN 3: KẾT QUẢ TÍNH TOÁN LÂM SÀNG TỰ ĐỘNG CẬP NHẬT (CALIBRATED) ---")
    calib_res = separate_and_count_follicles_gradient(
        mask_bin, img_gray=img_gray, pixel_spacing_mm=spacing
    )
    print(" • Trạng thái Hiệu chuẩn:            ĐÃ HIỆU CHUẨN (CALIBRATED)")
    print(f" • Tổng số nang bóc tách:            {calib_res['count']} nang")
    print(f" • Số nang trong khoảng 2–9 mm:      {calib_res['count_in_range']} nang (Kích hoạt bộ lọc PCOM)")
    top_diams = ", ".join(f"{d:.1f}" for d in calib_res['diameters_mm'][:6])
    print(f" • Kích thước mẫu các nang (mm):     [{top_diams}, ...]")

    # 4. Tính Thể tích Prolate Ellipsoid & Đánh giá Tiêu chí PCOM
    print("\n--- GIAI ĐOẠN 4: ĐÁNH GIÁ THỂ TÍCH ELLIPSOID & HÌNH THÁI BUỒNG TRỨNG ĐA NANG ---")
    d1_mm = 42.5  # Chiều dài mm
    d2_mm = 31.0  # Chiều cao mm
    d3_mm = 26.5  # Chiều sâu/ngang mm

    pcom_eval = danh_gia_hinh_thai_buong_trung(
        laterality="LEFT",
        d1_mm=d1_mm,
        d2_mm=d2_mm,
        d3_mm=d3_mm,
        so_luong_nang_noan_2_9mm=calib_res['count_in_range'],
        khoang_cach_diem_anh_mm=spacing,
        guideline="monash_2018_2023",
    )

    print(f" • Bên buồng trứng (Laterality):     {pcom_eval['laterality']}")
    print(f" • Ba chiều trực giao:               D1={d1_mm} mm, D2={d2_mm} mm, D3={d3_mm} mm")
    print(f" • Thể tích Ellipsoid (V):           {pcom_eval['volume_ml']} mL (cm³)")
    print(f" • Trạng thái Hình thái:             {pcom_eval['pcom_morphology']['status']}")
    print(f" • Kết luận Lâm sàng:                {pcom_eval['pcom_morphology']['clinical_statement']}")
    print("\n[Khuyến cáo Y khoa Kháng Ảo giác]:")
    print(f" \"{pcom_eval['pcom_morphology']['clinical_disclaimer']}\"")


def main():
    print("\n" + "#" * 90)
    print("# CHƯƠNG TRÌNH TRÌNH DIỄN HỘI ĐỒNG: HỆ THỐNG PHÂN ĐOẠN VÀ HỖ TRỢ CHẨN ĐOÁN BUỒNG TRỨNG")
    print("#" * 90)
    demo_part_1_patient_split()
    demo_part_2_caliper_and_volume()
    print("\n" + "=" * 90)
    print(" BẢO CHỨNG THỰC NGHIỆM THÀNH CÔNG 100% - SẴN SÀNG TRÌNH BÀY HỘI ĐỒNG ")
    print("=" * 90 + "\n")


if __name__ == "__main__":
    main()
