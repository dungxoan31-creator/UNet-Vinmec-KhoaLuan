# SỔ TAY QUY CHUẨN KHÓA LUẬN (3 CHƯƠNG) – ĐỀ TÀI AI & HỆ THỐNG Y TẾ
> **Áp dụng cho đề tài:** Xây dựng trạm làm việc (Workstation) hỗ trợ phân đoạn u buồng trứng và phân tầng nguy cơ O-RADS/IOTA từ ảnh siêu âm ứng dụng mô hình Deep Learning U-Net++ ResNet-34 scSE và cơ chế Human-in-the-Loop.
> **Cơ sở codebase:** Workspace `UNet-Vinmec-KhoaLuan` (FastAPI, SQLite WAL, PyTorch, React).
> **Định dạng cấu trúc:** Khóa luận tốt nghiệp chuẩn 3 chương (Viện CNTT & Kinh tế số / Khoa Tin học Kinh tế – NEU).

---

## 1. TỔNG QUAN VỀ BỐ CỤC 3 CHƯƠNG VÀ MẠCH TRUY VẾT HỌC THUẬT

Khóa luận được tổ chức theo mạch logic 3 chương chặt chẽ, bảo đảm nguyên tắc truy vết: **Vấn đề y tế $\rightarrow$ Yêu cầu hệ thống $\rightarrow$ Giải pháp AI & Kiến trúc phần mềm $\rightarrow$ Hiện thực hóa & Đánh giá thực nghiệm**.

```
[Chương 1: Bối cảnh lâm sàng & Vấn đề chẩn đoán siêu âm u buồng trứng]
                           │
                           ▼
[Chương 2: Cơ sở lý thuyết y khoa (O-RADS/IOTA) & Phương pháp Deep Learning (U-Net++ scSE)]
                           │
                           ▼
[Chương 3: Phân tích, Thiết kế, Xây dựng trạm làm việc HITL & Đánh giá thực nghiệm]
```

| Chương | Tiêu đề đề xuất | Nội dung trọng tâm |
|---|---|---|
| **Chương 1** | **Tổng quan về bài toán hỗ trợ chẩn đoán u buồng trứng và bối cảnh nghiên cứu** | Bối cảnh y tế tại Việt Nam/Vinmec; dịch tễ học u buồng trứng; vai trò siêu âm phụ khoa; những khó khăn trong chẩn đoán hình ảnh (phụ thuộc kinh nghiệm bác sĩ, tỷ lệ nhầm lẫn); tính cấp thiết; mục tiêu nghiên cứu; đối tượng và phạm vi (Workstation RUO - Research Use Only); phương pháp nghiên cứu. |
| **Chương 2** | **Cơ sở lý thuyết và Phương pháp nghiên cứu** | **Y khoa:** Phân tầng nguy cơ O-RADS US v2022, mô hình IOTA (Simple Rules, ADNEX), quy tắc nang sinh lý $< 30\text{ mm}$.<br>**Trí tuệ nhân tạo:** Kiến trúc U-Net++, Backbone ResNet-34, cơ chế chú ý không gian và kênh song song scSE, hàm mất mát Combo Loss ($L_{\text{Dice}} + L_{\text{BCE}}$), tiền xử lý Letterbox $512\times 512$, kỹ thuật đo Caliper $D_1/D_2$.<br>**Phần mềm & Y tế:** Mô hình tương tác Human-in-the-Loop (HITL), quy định an toàn dữ liệu y tế (băm HMAC-SHA256, Append-Only Audit Log có Trigger bảo vệ). |
| **Chương 3** | **Phân tích, Thiết kế, Xây dựng hệ thống và Đánh giá thực nghiệm** | **Phân tích:** Khảo sát bài toán trạm làm việc, mô hình 2 Actor (`DOCTOR`, `ADMIN`), ca sử dụng Use Case, sơ đồ hoạt động Activity.<br>**Thiết kế:** Kiến trúc hệ thống 3 tầng (FastAPI/React), thiết kế CSDL quan hệ (ERD), sơ đồ tuần tự (Sequence) cho suy luận AI và hiệu chỉnh cọ/tẩy Caliper.<br>**Hiện thực hóa:** Giao diện Workstation, cổng chặn an toàn RUO (HTTP 501 Report Gate).<br>**Thực nghiệm & Đánh giá:** Kết quả huấn luyện U-Net++ trên tập Vinmec/MMOTU, ma trận nhầm lẫn, sai số Caliper, kiểm thử ca bệnh thực tế. |

---

## 2. DANH MỤC CÁC SƠ ĐỒ BẮT BUỘC THEO TỪNG CHƯƠNG (3 CHƯƠNG)

Toàn bộ báo cáo 3 chương cần khoảng **18 – 24 sơ đồ kỹ thuật** (không tính ảnh chụp màn hình):

### 2.1. Sơ đồ thuộc Chương 1
1. **Hình 1.1: Sơ đồ quy trình thăm khám và hội chẩn siêu âm phụ khoa hiện trạng**: Thể hiện luồng khám từ bệnh nhân tiếp nhận $\rightarrow$ bác sĩ siêu âm $\rightarrow$ ghi nhận kết quả thủ công $\rightarrow$ các điểm nghẽn (dễ sót tổn thương nhỏ, chủ quan của người đọc).

### 2.2. Sơ đồ thuộc Chương 2 (Cơ sở lý thuyết & Phương pháp)
2. **Hình 2.1: Sơ đồ cây quyết định phân tầng nguy cơ O-RADS US v2022**: Nhánh phân loại từ nang sinh lý ($<30\text{ mm}$), nang lành tính (O-RADS 2) đến ác tính cao (O-RADS 5).
3. **Hình 2.2: Sơ đồ quy trình xử lý dữ liệu và huấn luyện tổng thể (End-to-End AI Pipeline)**: Thu nhận ảnh siêu âm $\rightarrow$ Khử trùng SHA-256 $\rightarrow$ Tiền xử lý Letterbox $512\times 512$ (giữ nguyên tỷ lệ khung hình) $\rightarrow$ Augmentation (cấm VerticalFlip, cấm méo hình học) $\rightarrow$ Huấn luyện U-Net++ $\rightarrow$ Xuất mặt nạ $\{0, 1\}$.
4. **Hình 2.3: Sơ đồ kiến trúc mạng U-Net++ kết hợp Backbone ResNet-34**: Thể hiện các nút lồng ghép $X^{i,j}$ và kết nối dày đặc (dense skip connections).
5. **Hình 2.4: Chi tiết cấu trúc khối Spatial and Channel Squeeze & Excitation (scSE)**: Nhánh sSE (Spatial) và cSE (Channel) xử lý song song và cộng gộp.
6. **Hình 2.5: Sơ đồ giải thuật trích xuất đường kính Caliper tự động ($D_1/D_2$)**: Mặt nạ nhị phân $\rightarrow$ Contour Extraction $\rightarrow$ Trục dài nhất $D_1$ $\rightarrow$ Trục vuông góc lớn nhất $D_2$ $\rightarrow$ Ánh xạ tỷ lệ pixel/mm.
7. **Hình 2.6: Sơ đồ nguyên lý tương tác Human-in-the-Loop (HITL)**: Mô hình bác sĩ giữ quyền quyết định cao nhất (AI gợi ý $\rightarrow$ Bác sĩ chỉnh sửa cọ/tẩy $\rightarrow$ Phê duyệt $\rightarrow$ Khóa RUO).

### 2.3. Sơ đồ thuộc Chương 3 (Phân tích, Thiết kế, Cài đặt & Đánh giá)
8. **Hình 3.1: Sơ đồ ca sử dụng tổng quát (Use Case Diagram)**:
   * **Ràng buộc:** Duy nhất 2 Actor: `DOCTOR` (khám ca, tải ảnh, phân đoạn AI, chỉnh cọ/tẩy, chỉnh Caliper, đánh giá O-RADS, xuất dữ liệu nghiên cứu) và `ADMIN` (quản trị tài khoản, quản lý trọng số model, xem log kiểm toán Append-Only, sao lưu). *Tuyệt đối không có Technician*.
9. **Hình 3.2: Sơ đồ hoạt động (Activity Diagram)**: Quy trình phiên làm việc của Bác sĩ trên Workstation (Đăng nhập $\rightarrow$ Mở ca $\rightarrow$ AI chạy nền $\rightarrow$ Hiệu chỉnh mask $\rightarrow$ Xác nhận O-RADS).
10. **Hình 3.3: Sơ đồ kiến trúc hệ thống tổng thể (System Architecture)**: Kiến trúc phân tầng gồm Client UI (React), Application API (FastAPI Python 3.12), AI Inference Engine (PyTorch), Data Layer (SQLite WAL, busy_timeout=10000, Local Storage).
11. **Hình 3.4: Sơ đồ tuần tự suy luận AI (Sequence Diagram - AI Inference)**: `Doctor` $\rightarrow$ `Frontend` $\rightarrow$ `FastAPI Router` $\rightarrow$ `Preprocess Service (Letterbox)` $\rightarrow$ `PyTorch U-Net++` $\rightarrow$ `Caliper Service` $\rightarrow$ Trả kết quả hiển thị.
12. **Hình 3.5: Sơ đồ tuần tự hiệu chỉnh và lưu trữ (Sequence Diagram - Review & Audit)**: Bác sĩ chỉnh mask cọ/tẩy $\rightarrow$ Gửi bản sửa `DoctorAnnotation` $\rightarrow$ Lưu DB $\rightarrow$ Ghi sự kiện vào Append-Only `AuditLog`.
13. **Hình 3.6: Sơ đồ tuần tự cổng chặn an toàn RUO (Sequence Diagram - RUO Report Gate)**: Yêu cầu xuất phiếu khám chính thức `POST /api/generate-report` $\rightarrow$ Hệ thống phản hồi `HTTP 501 Not Implemented` kèm cảnh báo RUO.
14. **Hình 3.7: Sơ đồ Thực thể Liên kết (ERD - Crow's Foot)**: Mô hình hóa các thực thể dữ liệu khớp với CSDL SQLite thực tế.
15. **Hình 3.8: Sơ đồ lớp chi tiết Backend (Class Diagram)**: Cấu trúc tầng Routers, Services (`InferenceEngine`, `CDSSService`, `CalibrationService`, `ReviewService`), DB Models.
16. **Hình 3.9: Sơ đồ triển khai phần mềm (Deployment Diagram)**: Triển khai trên môi trường Windows Localhost (Python 3.12, Uvicorn, SQLite WAL, Vite SPA).
17. **Hình 3.10 – 3.13: Các đồ thị đánh giá thực nghiệm (Charts)**:
    * Đồ thị đường cong huấn luyện (Training & Validation Loss / Dice qua các epoch).
    * Biểu đồ so sánh định lượng (U-Net Baseline vs U-Net++ ResNet-34 scSE).
    * Đồ thị phân tán sai số Caliper (Bác sĩ đo vs AI tự động đo).
    * Ma trận nhầm lẫn phân loại O-RADS.

---

## 3. THIẾT KẾ CƠ SỞ DỮ LIỆU THUẦN VIỆT (KHỚP 100% CODEBASE `backend/db/database.py`)

Theo quy chuẩn học thuật của **Hội đồng chấm khóa luận NEU (Khoa Tin học Kinh tế / Viện CNTT & Kinh tế số)**, các thực thể trong **Sơ đồ ERD** và bảng thiết kế CSDL trong báo cáo cần được chuẩn hóa bằng **Tiếng Việt**, đồng thời phải bảo đảm tính chân thực 100% với mã nguồn triển khai thực tế.

Các câu lệnh DDL sinh từ model hiện hành được lưu tại tệp [backend/db/schema_tieng_viet.sql](file:///E:/UNet-Vinmec-KhoaLuan/backend/db/schema_tieng_viet.sql). Bản sao DB demo đo ngày 2026-11-12 sau Mục A có 27 bảng, 82 ca (`studies`), 14 dòng `ui_events` và 31 dòng `hitl_events`; đây là số liệu của snapshot DB demo, không phải số bảng trong metadata hiện hành. Dưới đây là đặc tả các bảng dữ liệu cốt lõi phục vụ trực tiếp cho Báo cáo Chương 3:

### Bảng 1: `NGUOI_DUNG` (Quản lý tài khoản hệ thống)
*Ánh xạ 1:1 từ bảng `users` trong `backend/db/database.py`*
| Tên trường Tiếng Việt | Tên trường Codebase | Kiểu dữ liệu | Ràng buộc | Diễn giải nghiệp vụ y tế |
|---|---|---|---|---|
| `ma_dinh_danh` | `id` | VARCHAR(36) | PK | Khóa chính UUID của người dùng |
| `ten_dang_nhap` | `username` | VARCHAR(50) | NOT NULL, UNIQUE | Tên đăng nhập tài khoản |
| `email` | `email` | VARCHAR(254) | NULLABLE | Thư điện tử liên hệ |
| `da_xac_thuc_email` | `email_verified` | BOOLEAN | NOT NULL | Cờ xác thực hộp thư |
| `dinh_danh_google_subject`| `google_subject` | VARCHAR(255) | NULLABLE | Định danh OAuth2 Google |
| `mat_khau_ma_hoa` | `password_hash` | VARCHAR(255) | NULLABLE | Mật khẩu băm an toàn (Argon2 / BCrypt) |
| `ho_va_ten` | `full_name` | VARCHAR(100) | NOT NULL | Họ tên đầy đủ bác sĩ / quản trị viên |
| `vai_tro` | `role` | VARCHAR(20) | NULLABLE | Vai trò: `DOCTOR` hoặc `ADMIN` |
| `khoa_phong` | `department` | VARCHAR(100) | NULLABLE | Khoa Chẩn đoán hình ảnh / Sản phụ khoa |
| `chuc_danh` | `title` | VARCHAR(50) | NULLABLE | Chức danh chuyên môn (BSCKI, ThS, TS) |
| `benh_vien` | `hospital` | VARCHAR(100) | NULLABLE | Bệnh viện công tác (Vinmec) |
| `ma_co_so` | `facility_id` | VARCHAR(36) | FK $\rightarrow$ `CO_SO_Y_TE` | Mã cơ sở trực thuộc |
| `la_quan_tri_toan_cuc` | `is_global_admin` | BOOLEAN | NOT NULL | Quyền quản trị hệ thống cấp cao |
| `trang_thai_hoat_dong`| `is_active` | BOOLEAN | NULLABLE | Trạng thái tài khoản (1: mở, 0: khóa) |
| `bat_buoc_doi_mat_khau`| `must_change_password`| BOOLEAN | NOT NULL | Yêu cầu đổi mật khẩu lần đầu |
| `thoi_diem_tao` | `created_at` | DATETIME | DEFAULT NOW | Thời điểm khởi tạo tài khoản |

### Bảng 2: `BENH_NHAN` (Quản lý hồ sơ bệnh nhân ẩn danh)
*Ánh xạ 1:1 từ bảng `patients` trong `backend/db/database.py`*
| Tên trường Tiếng Việt | Tên trường Codebase | Kiểu dữ liệu | Ràng buộc | Diễn giải nghiệp vụ y tế |
|---|---|---|---|---|
| `ma_dinh_danh` | `id` | VARCHAR(36) | PK | Khóa chính UUID bệnh nhân |
| `ma_benh_nhan_an_danh`| `anonymized_pid` | VARCHAR(64) | NOT NULL, UNIQUE | Mã PID ẩn danh hiển thị trên giao diện |
| `ma_bam_hmac_pid_nguon`| `source_pid_hmac` | VARCHAR(64) | NULLABLE, UNIQUE | Mã băm HMAC-SHA256 bảo vệ danh tính thật |
| `khoa_key_id_hmac` | `pid_hmac_key_id` | VARCHAR(64) | NULLABLE | Định danh khóa bí mật dùng để băm |
| `phien_ban_pham_vi_hmac`| `pid_hmac_scope_version`| INTEGER | NOT NULL | Phiên bản xoay vòng khóa bí mật |
| `ma_co_so` | `facility_id` | VARCHAR(36) | FK $\rightarrow$ `CO_SO_Y_TE` | Cơ sở tiếp nhận bệnh nhân |
| `nhom_tuoi` | `age_bucket` | VARCHAR(20) | NULLABLE | Khoảng tuổi (ví dụ: '20-29', '50-59') |
| `tinh_trang_man_kinh` | `menopausal_status`| VARCHAR(20) | NULLABLE | Tiền mãn kinh / Hậu mãn kinh (đánh giá O-RADS) |
| `thoi_diem_tao` | `created_at` | DATETIME | DEFAULT NOW | Thời điểm tiếp nhận hồ sơ |

### Bảng 3: `CA_KHAM_SIEU_AM` (Ca khám siêu âm buồng trứng)
*Ánh xạ 1:1 từ bảng `studies` trong `backend/db/database.py`*
| Tên trường Tiếng Việt | Tên trường Codebase | Kiểu dữ liệu | Ràng buộc | Diễn giải nghiệp vụ y tế |
|---|---|---|---|---|
| `ma_dinh_danh` | `id` | VARCHAR(36) | PK | Khóa chính UUID ca khám siêu âm |
| `ma_benh_nhan` | `patient_id` | VARCHAR(36) | FK $\rightarrow$ `BENH_NHAN` | Bệnh nhân được thực hiện siêu âm |
| `ma_danh_ba_benh_nhan`| `patient_directory_id`| VARCHAR(36) | FK $\rightarrow$ `DANH_BA` | Liên kết danh bạ tiếp nhận cơ sở |
| `tuoi_benh_nhan` | `patient_age` | VARCHAR(20) | NULLABLE | Tuổi bệnh nhân tại thời điểm khám |
| `ma_nghien_cuu_ca_kham`| `study_code` | VARCHAR(64) | NULLABLE | Mã định danh ca nghiên cứu |
| `so_thu_tu_kham` | `visit_no` | VARCHAR(6) | NULLABLE, UNIQUE | Số thứ tự khám trong ngày (VIS-xxxx) |
| `ngay_kham` | `study_date` | VARCHAR(20) | NOT NULL | Ngày thực hiện chụp siêu âm |
| `trang_thai` | `status` | VARCHAR(30) | NOT NULL | Trạng thái: PENDING, IN_PROGRESS, REVIEWED |
| `hang_may_sieu_am` | `device_vendor` | VARCHAR(50) | NULLABLE | Hãng sản xuất máy siêu âm (GE, Philips...) |
| `loai_dau_do` | `probe_type` | VARCHAR(50) | NULLABLE | Loại đầu dò: Ngả âm đạo (TVUS) / Ngả bụng |
| `ben_buong_trung` | `ovary_side` | VARCHAR(10) | NOT NULL | Bên tổn thương: 'LEFT', 'RIGHT', 'BILATERAL' |
| `trang_thai_buong_trung_doi_ben`| `contralateral_status`| VARCHAR(30)| NOT NULL | Trạng thái buồng trứng đối bên |
| `chi_dinh_lam_sang` | `clinical_indication`| TEXT | NULLABLE | Lý do khám, triệu chứng đau vùng chậu |
| `lan_hieu_chinh_duyet`| `review_revision`| INTEGER | NOT NULL | Số phiên bản hiệu chỉnh chuyên môn |
| `ma_dot_kham` | `visit_id` | VARCHAR(36) | FK $\rightarrow$ `DOT_KHAM` | Đợt tiếp nhận ca khám |
| `ma_co_so` | `facility_id` | VARCHAR(36) | FK $\rightarrow$ `CO_SO_Y_TE` | Cơ sở y tế triển khai |
| `ma_bac_si_phu_trach`| `assignee_id` | VARCHAR(36) | FK $\rightarrow$ `NGUOI_DUNG` | Bác sĩ chuyên trách chẩn đoán |
| `thoi_diem_tao` | `created_at` | DATETIME | DEFAULT NOW | Thời điểm tạo ca khám |

### Bảng 4: `ANH_SIEU_AM` (Lưu trữ ảnh siêu âm và thông số kỹ thuật)
*Ánh xạ 1:1 từ bảng `images` trong `backend/db/database.py`*
| Tên trường Tiếng Việt | Tên trường Codebase | Kiểu dữ liệu | Ràng buộc | Diễn giải nghiệp vụ y tế |
|---|---|---|---|---|
| `ma_dinh_danh` | `id` | VARCHAR(36) | PK | Khóa chính UUID của ảnh |
| `ma_ca_kham` | `study_id` | VARCHAR(36) | FK $\rightarrow$ `CA_KHAM_SIEU_AM`| Ca khám chứa ảnh siêu âm |
| `ten_tep_anh` | `filename` | VARCHAR(255) | NOT NULL | Tên tệp ảnh gốc tải lên |
| `ben_ton_thuong` | `laterality` | VARCHAR(1) | NULLABLE | Bên tổn thương ('L', 'R') |
| `duong_dan_tep_goc` | `raw_path` | VARCHAR(500) | NOT NULL | Đường dẫn tuyệt đối lưu ảnh trên đĩa cứng |
| `ma_bam_sha256_noi_dung_goc`| `source_content_sha256`| VARCHAR(64)| NULLABLE | Mã băm SHA-256 chống trùng lặp dữ liệu |
| `trang_thai_chat_luong_anh`| `quality_status`| VARCHAR(24) | NOT NULL | Đánh giá chất lượng: 'ACCEPTABLE', 'POOR' |
| `chieu_rong_pixel` | `width` | INTEGER | NULLABLE | Chiều rộng ảnh gốc (pixels) |
| `chieu_cao_pixel` | `height` | INTEGER | NULLABLE | Chiều cao ảnh gốc (pixels) |
| `khoang_cach_pixel_mm`| `pixel_spacing_mm`| FLOAT | NULLABLE | Tỷ lệ khoảng cách vật lý (mm trên mỗi pixel) |
| `nguon_thang_do_calibration`| `calibration_source`| VARCHAR(16)| NULLABLE | Nguồn thước đo: 'MANUAL', 'OCR_BAR' |
| `la_mat_na_trong` | `is_empty_mask` | BOOLEAN | NULLABLE | Cờ đánh dấu ảnh âm tính (không có u) |
| `tap_du_lieu_chia` | `dataset_split` | VARCHAR(20) | NULLABLE | Phân tập nghiên cứu: 'TRAIN', 'VAL', 'TEST' |
| `thoi_diem_tai_len` | `created_at` | DATETIME | DEFAULT NOW | Thời điểm nạp ảnh vào trạm |

### Bảng 5: `DU_DOAN_AI` (Kết quả suy luận phân đoạn U-Net++ ResNet-34 scSE)
*Ánh xạ 1:1 từ bảng `predictions` trong `backend/db/database.py`*
| Tên trường Tiếng Việt | Tên trường Codebase | Kiểu dữ liệu | Ràng buộc | Diễn giải nghiệp vụ y tế |
|---|---|---|---|---|
| `ma_dinh_danh` | `id` | VARCHAR(36) | PK | Khóa chính lần dự đoán AI |
| `ma_anh` | `image_id` | VARCHAR(36) | FK $\rightarrow$ `ANH_SIEU_AM`| Ảnh siêu âm được đưa vào mô hình |
| `phien_ban_mo_hinh` | `model_version` | VARCHAR(100)| NULLABLE | Tên phiên bản trọng số U-Net++ scSE |
| `thoi_gian_suy_luan_ms`| `inference_time_ms`| INTEGER | NULLABLE | Thời gian thực thi mạng (mili-giây) |
| `diem_tin_cay` | `confidence_score`| FLOAT | NULLABLE | Điểm xác suất / độ tin cậy của tổn thương |
| `diem_chat_luong_iqa` | `iqa_score` | FLOAT | NULLABLE | Điểm đánh giá chất lượng ảnh Image Quality |
| `mat_na_tho_rle_json` | `raw_mask_rle` | JSON | NOT NULL | Mặt nạ phân đoạn nhị phân nén Run-Length Encoding |
| `thong_so_do_dac_json`| `measurements` | JSON | NOT NULL | Kích thước tự động đo: Caliper D1, D2, Diện tích |
| `nguon_goc_mo_hinh_json`| `provenance_json`| JSON | NULLABLE | Siêu dữ liệu nguồn gốc mô hình & môi trường chạy |
| `ban_do_khong_chac_chan_blob`| `uncertainty_map_png`| BLOB | NULLABLE | Bản đồ bất định (Uncertainty Map) dạng ảnh PNG |
| `thoi_diem_du_doan` | `created_at` | DATETIME | DEFAULT NOW | Thời điểm AI hoàn thành suy luận |

### Bảng 6: `DANH_GIA_BAC_SI` (Bản duyệt và hiệu chỉnh Human-in-the-Loop)
*Ánh xạ 1:1 từ bảng `reviews` trong `backend/db/database.py`*
| Tên trường Tiếng Việt | Tên trường Codebase | Kiểu dữ liệu | Ràng buộc | Diễn giải nghiệp vụ y tế |
|---|---|---|---|---|
| `ma_dinh_danh` | `id` | VARCHAR(36) | PK | Khóa chính của bản duyệt ca |
| `ma_anh` | `image_id` | VARCHAR(36) | FK $\rightarrow$ `ANH_SIEU_AM`| Ảnh siêu âm tương ứng |
| `ma_du_doan` | `prediction_id`| VARCHAR(36) | FK $\rightarrow$ `DU_DOAN_AI` | Kết quả AI được bác sĩ rà soát |
| `ma_bac_si` | `doctor_id` | VARCHAR(64) | NULLABLE | Mã bác sĩ thực hiện duyệt ca |
| `hanh_dong_bac_si` | `doctor_action` | VARCHAR(30) | NULLABLE | Thao tác: 'CONFIRMED', 'EDITED', 'REJECTED' |
| `mat_na_xac_thuc_rle_json`| `verified_mask_rle`| JSON | NOT NULL | Mặt nạ nhị phân sau khi bác sĩ dùng cọ/tẩy sửa |
| `duong_kinh_lon_nhat_mm`| `max_diameter_mm`| FLOAT | NULLABLE | Kích thước trục dài nhất $D_1$ bác sĩ chốt (mm) |
| `duong_kinh_truc_giao_mm`| `ortho_diameter_mm`| FLOAT | NULLABLE | Kích thước trực giao vuông góc $D_2$ chốt (mm) |
| `tong_dien_tich_cm2` | `total_area_cm2` | FLOAT | NULLABLE | Tổng diện tích tổn thương ($cm^2$) |
| `loai_ton_thuong` | `lesion_type` | VARCHAR(100)| NULLABLE | Loại u: U nang thanh dịch, u bì, u lạc nội mạc... |
| `ghi_chu_lam_sang` | `clinical_notes` | TEXT | NULLABLE | Nhận xét chuyên môn của bác sĩ |
| `thoi_gian_danh_gia_giay`| `time_spent_seconds`| INTEGER | NULLABLE | Thời gian bác sĩ thao tác rà soát (giây) |
| `phan_hoi_hitl_json` | `hitl_feedback` | JSON | NULLABLE | Đánh giá chất lượng gợi ý của AI từ bác sĩ |
| `la_ground_truth_chinh_thuc`| `is_official_ground_truth`| BOOLEAN| NULLABLE| Dữ liệu chuẩn để nạp vào Active Learning |
| `thoi_diem_danh_gia` | `created_at` | DATETIME | DEFAULT NOW | Thời điểm lưu bản duyệt chuyên môn |

### Bảng 7: `SU_KIEN_CALIPER_VUNG` (Hiệu chỉnh thước đo Caliper D1/D2 từng vùng tổn thương)
*Ánh xạ 1:1 từ bảng `region_caliper_events` trong `backend/db/database.py`*
| Tên trường Tiếng Việt | Tên trường Codebase | Kiểu dữ liệu | Ràng buộc | Diễn giải nghiệp vụ y tế |
|---|---|---|---|---|
| `ma_yeu_cau` | `request_id` | VARCHAR(36) | PK | Khóa chính sự kiện đo Caliper |
| `ma_ca_kham` | `study_id` | VARCHAR(36) | FK $\rightarrow$ `CA_KHAM_SIEU_AM`| Ca khám tương ứng |
| `ma_anh` | `image_id` | VARCHAR(36) | FK $\rightarrow$ `ANH_SIEU_AM`| Ảnh siêu âm được đo |
| `ma_danh_gia` | `review_id` | VARCHAR(36) | FK $\rightarrow$ `DANH_GIA_BAC_SI`| Bản duyệt liên kết |
| `ma_vung_ton_thuong` | `region_id` | VARCHAR(36) | NOT NULL | Định danh vùng tổn thương cụ thể |
| `nhan_caliper` | `label` | VARCHAR(2) | NOT NULL | Nhãn thước đo: 'D1' (Trục chính) hoặc 'D2' (Trực giao) |
| `toa_do_diem_caliper_json`| `points_json` | JSON | NOT NULL | Tọa độ 2 điểm mút của thước: $[(x_1, y_1), (x_2, y_2)]$ |
| `duong_kinh_pixel` | `diameter_px` | FLOAT | NOT NULL | Độ dài đoạn thẳng tính theo đơn vị Pixel |
| `duong_kinh_mm` | `diameter_mm` | FLOAT | NULLABLE | Độ dài quy đổi chuẩn y tế tính theo Milimet |
| `khoang_cach_pixel_mm`| `pixel_spacing_mm`| FLOAT | NULLABLE | Hệ số mm/pixel tại thời điểm đo |
| `nguon_thang_do` | `calibration_source`| VARCHAR(16)| NOT NULL | Thước đo Caliper máy siêu âm / Thước chuẩn |
| `ma_nguoi_thao_tac` | `actor_id` | VARCHAR(64) | NOT NULL | Bác sĩ thực hiện kéo/chỉnh thước Caliper |
| `thoi_diem_tao` | `created_at` | DATETIME | DEFAULT NOW | Thời điểm ghi nhận thao tác đo |

### Bảng 8: `DANH_GIA_CDSS_VUNG` (Đánh giá phân tầng nguy cơ O-RADS / IOTA)
*Ánh xạ 1:1 từ bảng `region_cdss_assessments` trong `backend/db/database.py`*
| Tên trường Tiếng Việt | Tên trường Codebase | Kiểu dữ liệu | Ràng buộc | Diễn giải nghiệp vụ y tế |
|---|---|---|---|---|
| `ma_yeu_cau` | `request_id` | VARCHAR(36) | PK | Khóa chính sự kiện đánh giá CDSS |
| `ma_ca_kham` | `study_id` | VARCHAR(36) | FK $\rightarrow$ `CA_KHAM_SIEU_AM`| Ca khám tương ứng |
| `ma_anh` | `image_id` | VARCHAR(36) | FK $\rightarrow$ `ANH_SIEU_AM`| Ảnh siêu âm được phân loại |
| `ma_danh_gia` | `review_id` | VARCHAR(36) | FK $\rightarrow$ `DANH_GIA_BAC_SI`| Bản duyệt chuyên môn |
| `ma_vung_ton_thuong` | `region_id` | VARCHAR(36) | NOT NULL | Định danh tổn thương buồng trứng |
| `dau_hieu_hinh_anh_json`| `vision_findings_json`| JSON | NOT NULL | Đặc điểm: thành phần đặc, chồi nhú, bóng lưng, vách ngăn |
| `boi_canh_benh_nhan_json`| `patient_context_json`| JSON | NOT NULL | Tuổi, tình trạng mãn kinh, triệu chứng lâm sàng |
| `ma_su_kien_caliper_nguon`| `source_caliper_event_id`| VARCHAR(36)| FK $\rightarrow$ `SU_KIEN_CALIPER`| Thước đo Caliper dùng để tính toán kích thước u |
| `ket_qua_cdss_orads_iota_json`| `result_json` | JSON | NOT NULL | Kết quả phân loại: Điểm O-RADS (1-5), IOTA Simple Rules |
| `ma_nguoi_thao_tac` | `actor_id` | VARCHAR(64) | NOT NULL | Bác sĩ ký nhận kết quả phân tầng nguy cơ |
| `thoi_diem_tao` | `created_at` | DATETIME | DEFAULT NOW | Thời điểm lưu kết luận CDSS |

### Bảng 9: `NHAT_KY_KIEM_TOAN` (Nhật ký chỉ ghi thêm; trigger SQLite và PostgreSQL chặn UPDATE/DELETE)
*Ánh xạ 1:1 từ bảng `audit_logs` trong `backend/db/database.py`*
| Tên trường Tiếng Việt | Tên trường Codebase | Kiểu dữ liệu | Ràng buộc | Diễn giải nghiệp vụ y tế |
|---|---|---|---|---|
| `ma_dinh_danh` | `id` | INTEGER | PK, AUTO | Khóa chính số nguyên tự tăng của dòng nhật ký |
| `ten_thuc_the` | `entity_name` | VARCHAR(50) | NOT NULL | Tên bảng dữ liệu chịu tác động (`reviews`, `studies`...) |
| `ma_thuc_the` | `entity_id` | VARCHAR(36) | NOT NULL | ID của bản ghi dữ liệu chịu tác động |
| `loai_hanh_dong` | `action_type` | VARCHAR(50) | NOT NULL | Hành động: `INFERENCE_TRIGGERED`, `REVIEW_SUBMITTED`, `REPORT_501_BLOCKED` |
| `ma_nguoi_thao_tac` | `actor_id` | VARCHAR(64) | NOT NULL | Bác sĩ / Quản trị viên thực hiện thao tác |
| `chi_tiet_thao_tac_json`| `details` | JSON | NULLABLE | Chi tiết thay đổi dữ liệu dạng JSON |
| `thoi_gian_ghi_nhan` | `timestamp` | DATETIME | DEFAULT NOW | Thời điểm ghi nhận nhật ký |

---

## 4. BẢNG MẪU CA KIỂM THỬ HỆ THỐNG Y TẾ (TEST CASES - CHƯƠNG 3)

| Mã ca kiểm thử | Chức năng kiểm tra | Điều kiện tiên quyết | Các bước thực hiện | Dữ liệu kiểm thử | Kết quả mong đợi | Kết quả thực tế | Trạng thái |
|---|---|---|---|---|---|---|---|
| **TC_AI_01** | Suy luận phân đoạn U-Net++ ResNet34 scSE | Ảnh siêu âm $512\times 512$ đã tải lên | 1. Mở ca khám<br>2. Bấm "Phân đoạn AI"<br>3. Chờ phản hồi | Ảnh siêu âm ca u nang nhầy (Mucinous Cyst) | Trả về mask nhị phân $\{0,1\}$, hiển thị Caliper $D_1/D_2$ trong vòng $< 1.5$s | Mask khớp bờ tổn thương, $D_1=58.2$mm, $D_2=41.1$mm | **PASS** |
| **TC_HITL_01** | Bác sĩ hiệu chỉnh mask bằng công cụ Cọ (Brush) | Mask AI đã hiển thị trên Canvas | 1. Chọn công cụ Brush<br>2. Tô thêm vùng khuyết ở bờ u<br>3. Thả chuột | Bán kính cọ 15px | Vùng mask mở rộng mượt mà, $D_1/D_2$ tự động tính toán lại theo vùng bao mới | Mask cập nhật ngay lập tức trên Canvas | **PASS** |
| **TC_HITL_02** | Bác sĩ hiệu chỉnh Caliper thủ công | Caliper tự động đã dựng | 1. Kéo điểm mút $D_1$<br>2. Đặt lại đúng cực trên và dưới của u | Tọa độ điểm mút mới | Giá trị $D_1$ cập nhật chính xác theo khoảng cách Euclid x tỷ lệ pixel | Kích thước hiển thị cập nhật theo mili-mét | **PASS** |
| **TC_SAFE_01** | Khóa tính năng xuất bệnh án chính thức (RUO Gate) | Bác sĩ đã duyệt ca | 1. Gọi `POST /api/generate-report`<br>2. Kiểm tra mã phản hồi HTTP | Token của Bác sĩ hợp lệ | Trả về mã lỗi **HTTP 501 Not Implemented** kèm cảnh báo RUO (Chỉ dùng cho nghiên cứu) | HTTP 501, message: *"Clinical report generation is restricted for RUO workstation"* | **PASS** |
| **TC_AUTH_01** | Ngăn chặn truy cập trái quyền (Actor Protection) | Tài khoản Bác sĩ đăng nhập | 1. Bác sĩ truy cập API quản lý Model Admin (`/api/admin/models`) | Token vai trò `DOCTOR` | Hệ thống từ chối với mã **HTTP 403 Forbidden** | HTTP 403 Forbidden | **PASS** |

---

## 5. CÁC NGUYÊN TẮC VÀ ĐIỀU CẤM KHI VIẾT KHÓA LUẬN NÀY

1. **Tuyệt đối không bịa vai trò `TECHNICIAN`**: Toàn bộ quy trình tiếp nhận ảnh siêu âm và kích hoạt AI thuộc quyền hạn của `DOCTOR`. Vai trò thứ hai là `ADMIN`.
2. **Không diễn giải kết quả nghiên cứu thành chẩn đoán xác nhận**: Đây là hệ thống RUO (Research Use Only). Phải luôn có câu khẳng định bác sĩ là người chịu trách nhiệm y khoa cuối cùng (Human-in-the-Loop).
3. **Quy tắc nang sinh lý**: Bất kỳ nang noãn nào có kích thước $< 30\text{ mm}$ phải được định nghĩa là **nang sinh lý bình thường (O-RADS 1)**, không được phân loại là u buồng trứng bệnh lý.
4. **Bảo toàn tính toàn vẹn dữ liệu**: Ảnh siêu âm tiền xử lý phải dùng phương pháp Letterbox (padding đen) để giữ nguyên tỷ lệ khung hình thực tế; cấm lật dọc (`VerticalFlip`) và cấm co dãn méo hình học làm sai lệch kích thước Caliper y khoa.
5. **Đồng nhất số liệu giữa 3 chương**: Thông số mô tả trong bảng thiết kế CSDL (Chương 3) phải khớp với các thực thể trong ERD, các trường trong bảng kiểm thử, và mã nguồn trong thư mục `backend/`.
