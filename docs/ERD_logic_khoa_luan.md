# SƠ ĐỒ THỰC THỂ QUAN HỆ (ERD) & CƠ SỞ DỮ LIỆU LOGIC KHÓA LUẬN TỐT NGHIỆP

> **Dự án:** Hệ thống làm việc AI phân đoạn u buồng trứng & CDSS (UNet-Vinmec-KhoaLuan)
> **Đơn vị:** Viện Công nghệ thông tin & Kinh tế số — Đại học Kinh tế Quốc dân (NEU)
> **Tiêu chuẩn y khoa:** O-RADS US v2022, IOTA Simple Rules / ADNEX, ISUOG
> **Quy tắc an toàn:** Hệ thống nghiên cứu RUO (Research Use Only), Human-in-the-Loop, Strict 2-Actor (`DOCTOR`, `ADMIN`).

---

## 1. TỔNG QUAN THIẾT KẾ DỮ LIỆU & KIẾN TRÚC 2 LỚP

Cơ sở dữ liệu của hệ thống được thiết kế theo mô hình **2 lớp phân tách chặt chẽ**:

1. **Lớp thực thể nghiệp vụ cốt lõi (9 Core Business Entities):** Là các thực thể mang ý nghĩa nghiệp vụ lâm sàng, được sử dụng trong báo cáo khóa luận, thuyết minh đề tài và hiển thị trên sơ đồ ERD chính của luận văn.
2. **Lớp hạ tầng & đảm bảo an toàn kỹ thuật (Technical & Safety Tables):** Là các bảng phụ trợ chuyên biệt phục vụ cơ chế xử lý đồng thời (concurrency lease), bảo đảm tính bất biến lũy thừa (idempotency batches), theo dõi tương tác tinh vi (HITL sessions/events), xác thực Google SSO có giới hạn tần suất và cơ chế outbox dọn dẹp tệp.

---

## 2. SƠ ĐỒ ERD LOGIC 9 THỰC THỂ NGHIỆP VỤ CỐT LÕI (MERMAID)

Sơ đồ ERD phân rã theo 5 phân hệ chuyên môn:
1. **Phân hệ Định danh & Phân quyền:** `NGUOI_DUNG` (Chỉ chấp nhận 2 vai trò `DOCTOR` và `ADMIN`).
2. **Phân hệ Tiếp nhận & Hồ sơ Lâm sàng:** `BENH_NHAN` (Gộp logic giữa `patients` và `patient_directory`), `CA_KHAM_SIEU_AM`, `ANH_SIEU_AM`.
3. **Phân hệ Trí tuệ nhân tạo (AI):** `DU_DOAN_AI` (Mô hình U-Net++ ResNet34 scSE).
4. **Phân hệ Duyệt chuyên môn & Đo đạc Caliper (HITL):** `DANH_GIA_BAC_SI`, `SU_KIEN_CALIPER_VUNG`.
5. **Phân hệ Hỗ trợ quyết định lâm sàng (CDSS) & Pháp lý:** `DANH_GIA_CDSS_VUNG`, `NHAT_KY_KIEM_TOAN`.

```mermaid
erDiagram
    NGUOI_DUNG ||--o{ CA_KHAM_SIEU_AM : "phu_trach / phan_cong"
    NGUOI_DUNG ||--o{ DANH_GIA_BAC_SI : "xac_nhan_duyet"
    NGUOI_DUNG ||--o{ SU_KIEN_CALIPER_VUNG : "thao_tac_do"
    NGUOI_DUNG ||--o{ DANH_GIA_CDSS_VUNG : "ky_nhan_cdss"
    NGUOI_DUNG ||--o{ NHAT_KY_KIEM_TOAN : "ghi_nhat_ky"

    BENH_NHAN ||--o{ CA_KHAM_SIEU_AM : "co_ho_so_kham"

    CA_KHAM_SIEU_AM ||--|{ ANH_SIEU_AM : "chua_anh"
    CA_KHAM_SIEU_AM ||--o{ SU_KIEN_CALIPER_VUNG : "ghi_nhan_thuoc_do"
    CA_KHAM_SIEU_AM ||--o{ DANH_GIA_CDSS_VUNG : "phan_tang_nguy_co"

    ANH_SIEU_AM ||--o{ DU_DOAN_AI : "suy_luan_phan_doan"
    ANH_SIEU_AM ||--o{ DANH_GIA_BAC_SI : "bac_si_danh_gia"
    ANH_SIEU_AM ||--o{ SU_KIEN_CALIPER_VUNG : "dinh_vi_thuoc_do"
    ANH_SIEU_AM ||--o{ DANH_GIA_CDSS_VUNG : "phan_tich_vung"

    DU_DOAN_AI ||--o{ DANH_GIA_BAC_SI : "cung_cap_goi_y"

    DANH_GIA_BAC_SI ||--o{ SU_KIEN_CALIPER_VUNG : "chot_kich_thuoc"
    DANH_GIA_BAC_SI ||--o{ DANH_GIA_CDSS_VUNG : "lien_ket_ket_luan"

    SU_KIEN_CALIPER_VUNG ||--o{ DANH_GIA_CDSS_VUNG : "cung_cap_so_do_u"

    NGUOI_DUNG {
        string ma_dinh_danh PK "UUID người dùng"
        string ten_dang_nhap UK "Tên đăng nhập hệ thống"
        string email UK "Email tài khoản Google (SSO)"
        string ho_va_ten "Họ và tên bác sĩ / quản trị viên"
        string vai_tro "DOCTOR hoặc ADMIN"
        boolean kich_hoat "Trạng thái hoạt động"
    }

    BENH_NHAN {
        string ma_dinh_danh PK "UUID hồ sơ bệnh nhân"
        string ma_benh_nhan_an_danh UK "PID ẩn danh hiển thị (VD: P-839201)"
        string ma_bam_hmac_pid_nguon UK "HMAC-SHA256 danh tính thật"
        string ten_hien_thi "Tên hiển thị / Danh sách tiếp nhận"
        string nam_sinh "Năm sinh bệnh nhân"
        string nhom_tuoi "Khoảng tuổi (20-29, 30-39...)"
        string tinh_trang_man_kinh "PRE / POST menopausal"
    }

    CA_KHAM_SIEU_AM {
        string ma_dinh_danh PK "UUID ca khám siêu âm"
        string ma_benh_nhan FK "Tham chiếu BENH_NHAN"
        string ma_ca_kham_code UK "Mã ca khám (VD: CASE-20261111-001)"
        string ngay_kham "Ngày thực hiện siêu âm"
        string trang_thai "PENDING / ANALYZED / PARTIALLY_REVIEWED / REVIEWED / SIGNED_PRELIM / APPROVED / LOCKED"
        string ben_buong_trung "LEFT / RIGHT / BOTH / UNKNOWN"
        string ma_bac_si_phu_trach FK "Tham chiếu NGUOI_DUNG (Bác sĩ)"
    }

    ANH_SIEU_AM {
        string ma_dinh_danh PK "UUID ảnh siêu âm"
        string ma_ca_kham FK "Tham chiếu CA_KHAM_SIEU_AM"
        string ten_tep_goc "Tên tệp gốc khi tải lên"
        string duong_dan_tep "Đường dẫn lưu tệp trên đĩa cứng"
        string ma_bam_sha256 UK "Bảo đảm toàn vẹn và chống trùng lặp"
        float khoang_cach_diem_anh "Pixel Spacing (mm/pixel)"
        integer chieu_rong_anh "Độ phân giải chiều ngang"
        integer chieu_cao_anh "Độ phân giải chiều dọc"
        string chat_luong_anh "Đánh giá chất lượng ảnh (IQA)"
    }

    DU_DOAN_AI {
        string ma_dinh_danh PK "UUID kết quả phân đoạn AI"
        string ma_anh FK "Tham chiếu ANH_SIEU_AM"
        string phien_ban_mo_hinh "U-Net++ ResNet34 scSE v1.2"
        float diem_tin_cay "Độ tin cậy tổn thương [0.0 - 1.0]"
        json mat_na_rle_du_doan "Mặt nạ nhị phân nén Run-Length Encoding"
        json so_do_du_doan "D1, D2, diện tích do AI tự tính"
        blob ban_do_bat_dinh_png "Bản đồ entropy bất định (RUO, chưa hiệu chỉnh)"
        integer thoi_gian_suy_luan_ms "Thời gian tính toán mạng nơ-ron (ms)"
    }

    DANH_GIA_BAC_SI {
        string ma_dinh_danh PK "UUID bản duyệt chuyên môn"
        string ma_anh FK "Tham chiếu ANH_SIEU_AM"
        string ma_du_doan FK "Tham chiếu gợi ý DU_DOAN_AI"
        string ma_bac_si FK "Tham chiếu Bác sĩ phê duyệt"
        string thao_tac_bac_si "ACCEPTED_RAW / MODIFIED / REJECTED_ALL"
        json mat_na_rle_hieu_chinh "Mặt nạ sau khi bác sĩ dùng cọ/tẩy"
        float duong_kinh_lon_nhat_mm "Kích thước D1 chính thức (mm)"
        float duong_kinh_vuong_goc_mm "Kích thước D2 trực giao chính thức (mm)"
        float tong_dien_tich_cm2 "Diện tích vùng tổn thương chính thức (cm2)"
        string loai_ton_thuong "U nang bì / Nang thanh dịch / v.v."
        string ghi_chu_lam_sang "Nhận xét chuyên môn của Bác sĩ"
    }

    SU_KIEN_CALIPER_VUNG {
        string ma_yeu_cau PK "UUID sự kiện đo Caliper"
        string ma_ca_kham FK "Tham chiếu CA_KHAM_SIEU_AM"
        string ma_anh FK "Tham chiếu ANH_SIEU_AM"
        string ma_danh_gia FK "Tham chiếu DANH_GIA_BAC_SI"
        string ma_vung_ton_thuong "Định danh tổn thương cụ thể"
        string loai_thuoc_do "D1 (Trục lớn) hoặc D2 (Trực giao)"
        json toa_do_diem_caliper "Tọa độ 2 đầu thước [(x1,y1), (x2,y2)]"
        float duong_kinh_mm "Độ dài quy đổi ra mm theo Pixel Spacing"
        string nguon_thang_do "MANUAL / OCR_SCALE / DEFAULT"
    }

    DANH_GIA_CDSS_VUNG {
        string ma_yeu_cau PK "UUID sự kiện CDSS"
        string ma_ca_kham FK "Tham chiếu CA_KHAM_SIEU_AM"
        string ma_anh FK "Tham chiếu ANH_SIEU_AM"
        string ma_danh_gia FK "Tham chiếu DANH_GIA_BAC_SI"
        string ma_vung_ton_thuong "Định danh tổn thương cụ thể"
        string he_thong_cdss "O-RADS v2022 hoặc IOTA Simple Rules"
        string diem_danh_gia "Phân loại nguy cơ (VD: O-RADS 3)"
        json noi_dung_danh_gia_json "Chi tiết tiêu chí hình thái học & lâm sàng"
    }

    NHAT_KY_KIEM_TOAN {
        integer ma_dinh_danh PK "ID số nguyên tự tăng"
        string ten_thuc_the "Bảng chịu tác động (reviews, studies...)"
        string ma_thuc_the "ID của bản ghi liên quan"
        string loai_hanh_dong "Hành động: INFERENCE, REVIEW, RUO_BLOCK..."
        string ma_nguoi_thao_tac FK "Người thực hiện (DOCTOR / ADMIN)"
        json chi_tiet_json "Nội dung chi tiết thay đổi dữ liệu"
        datetime thoi_gian_ghi "Dấu thời gian chỉ ghi thêm (Append-Only Trigger)"
    }
```

---

## 3. CHI TIẾT 9 THỰC THỂ NGHIỆP VỤ CỐT LÕI

### 3.1. `NGUOI_DUNG` (Quản lý tài khoản Bác sĩ & Quản trị viên)
- **Tên vật lý:** `users` (kèm bảng phân quyền chi tiết `user_role_grants`).
- **Ý nghĩa:** Quản lý tài khoản người dùng hệ thống, đảm bảo nguyên tắc an toàn **Strict 2-Actor (`DOCTOR`, `ADMIN`)**.
- **Cơ chế xác thực:** Chỉ đăng nhập Google SSO (`users.google_subject`); liên kết tài khoản Google mới phải được quản trị viên duyệt (`pending_google_identity_links`); số lần thử đăng nhập bị giới hạn theo cửa sổ thời gian (`auth_rate_limits`). Hệ thống không có đăng nhập mật khẩu hay mã OTP qua email.

### 3.2. `BENH_NHAN` (Hồ sơ bệnh nhân ẩn danh & danh sách tiếp nhận)
- **Tên vật lý:** Tích hợp logic giữa 2 bảng:
  1. `patients`: Chứa mã định danh ẩn danh y tế (`anonymized_pid`), mã băm bí mật `source_pid_hmac` (HMAC-SHA256 với secret key được quản lý tách biệt), khoảng tuổi (`age_bucket`), tình trạng mãn kinh (`menopausal_status`).
  2. `patient_directory`: Chứa thông tin tiếp nhận hành chính (`patient_code`, `display_name`).
- **Quyết định kiến trúc:** Duy trì 2 bảng vật lý độc lập trong CSDL nhằm áp dụng nguyên tắc tách danh tính và ẩn danh hóa dữ liệu (tham khảo tinh thần bảo mật của HIPAA/GDPR cho dữ liệu y tế nghiên cứu), được truy vấn thống nhất qua helper `get_unified_patient_view` tại tầng backend service.

### 3.3. `CA_KHAM_SIEU_AM` (Hồ sơ ca khám siêu âm buồng trứng)
- **Tên vật lý:** `studies`.
- **Ý nghĩa.** Một bản ghi `studies` đại diện đồng thời cho một lượt khám và một ca siêu âm. Mỗi ca có một số Visit (`visit_no`) cấp tuần tự qua `visit_number_sequences`, một bác sĩ phụ trách tại một thời điểm và có thể có nhiều ảnh. Trạng thái ca đi từ `PENDING` đến `LOCKED` theo quy trình rà soát. Mã `VIS-*` đã cấp được giữ để tra cứu qua API cũ.

### 3.4. `ANH_SIEU_AM` (Tệp hình ảnh siêu âm và siêu dữ liệu)
- **Tên vật lý:** `images`.
- **Ý nghĩa:** Lưu trữ thông tin từng tệp ảnh siêu âm thuộc ca khám. Mỗi ca khám có thể chứa một hoặc nhiều ảnh siêu âm.
- **Thuộc tính kỹ thuật:** Chứa đường dẫn tệp (`raw_path`), mã băm `source_content_sha256` — SHA-256 của nội dung tệp gốc lúc tải lên (trước khi lọc thông tin bệnh nhân khỏi DICOM), là khóa duy nhất để chống tải trùng trong một ca (`uq_study_source_content_sha256`; cột `file_hash` cũ đã được gộp vào và xóa), độ phân giải ảnh gốc, hệ số khoảng cách điểm ảnh vật lý (`pixel_spacing_mm` dùng để quy đổi pixel sang mm phục vụ đo kích thước u), và kết quả đánh giá chất lượng ảnh tự động (`quality_status`).

### 3.5. `DU_DOAN_AI` (Kết quả phân đoạn tự động U-Net++ ResNet34 scSE)
- **Tên vật lý:** `predictions`.
- **Ý nghĩa:** Lưu trữ kết quả suy luận từ mô hình mạng nơ-ron học sâu.
- **Cấu trúc dữ liệu:**
  - `raw_mask_rle`: Mặt nạ tổn thương nhị phân $\{0, 1\}$ được nén theo định dạng Run-Length Encoding (RLE) để tối ưu dung lượng lưu trữ CSDL.
  - `measurements`: Tự động tính toán các kích thước gợi ý gồm đường kính lớn nhất $D_1$, đường kính trực giao $D_2$, diện tích tổn thương và tọa độ bounding box.
  - `uncertainty_map_png`: Bản đồ bất định dạng PNG, sinh ngay khi suy luận từ entropy nhị phân của xác suất từng pixel (`InferenceEngine.encode_uncertainty_heatmap_png`); chưa hiệu chỉnh, chỉ dùng cho mục đích nghiên cứu (RUO). Có thể `NULL` với các dự đoán cũ hoặc dữ liệu seed.
  - `confidence_score` & `inference_time_ms`: Điểm độ tin cậy và thời gian phản hồi suy luận (chuẩn benchmark $< 1.5$ giây).

### 3.6. `DANH_GIA_BAC_SI` (Bản duyệt và hiệu chỉnh Human-in-the-Loop)
- **Tên vật lý:** `reviews`.
- **Ý nghĩa:** Trọng tâm của quy trình Human-in-the-Loop. Bác sĩ chuyên khoa xem xét gợi ý của AI, thực hiện chấp nhận nguyên trạng (`ACCEPTED_RAW`), dùng cọ/tẩy hiệu chỉnh bờ u (`MODIFIED`), hoặc bác bỏ toàn bộ (`REJECTED_ALL`) — đúng miền giá trị của ràng buộc `ck_reviews_doctor_action`.
- **Giá trị chuẩn:** Chứa mặt nạ phân đoạn chính thức đã xác thực (`verified_mask_rle`), các số đo kích thước chính thức ($D_1, D_2, \text{diện tích}$), loại mô học tổn thương dự kiến (`lesion_type`), và ghi chú lâm sàng.
- **Ground truth chính thức:** Một bản duyệt thông thường luôn có `is_official_ground_truth = False`. Chỉ bác sĩ được phân công duyệt ca mới xác nhận được, và chỉ cho phiên bản mask mới nhất, đã chốt (không phải bản nháp, không bị loại khỏi phân tích) của ảnh (`POST /api/cases/{study_id}/images/{image_id}/reviews/{review_id}/ground-truth-confirmation`). Khi xác nhận, hệ thống lưu người xác nhận (`ground_truth_confirmed_by`), thời điểm (`ground_truth_confirmed_at`), mã băm mask (`ground_truth_mask_sha256`) và ghi audit `GROUND_TRUTH_CONFIRMED`. Sửa mask tạo bản duyệt mới với `False`, phải xác nhận lại. Thống kê chính thức chỉ đếm ground truth đã xác nhận, là phiên bản mới nhất, và không thuộc ca seed/demo (`studies.is_demo`).

### 3.7. `SU_KIEN_CALIPER_VUNG` (Hiệu chỉnh thước đo Caliper D1/D2 từng vùng tổn thương)
- **Tên vật lý:** `region_caliper_events`.
- **Ý nghĩa:** Lưu lại từng thao tác kéo chỉnh thước đo Caliper của bác sĩ trên Canvas giao diện đối với từng tổn thương đơn lẻ.
- **Chi tiết:** Ghi nhận loại thước (`D1` - trục lớn nhất, `D2` - trục trực giao vuông góc), tọa độ 2 điểm mút $P_1(x_1, y_1)$ và $P_2(x_2, y_2)$, chiều dài pixel và chiều dài quy đổi chuẩn milimet theo `pixel_spacing_mm`.

### 3.8. `DANH_GIA_CDSS_VUNG` (Đánh giá phân tầng nguy cơ O-RADS / IOTA)
- **Tên vật lý:** `region_cdss_assessments`.
- **Ý nghĩa:** Hệ thống hỗ trợ quyết định lâm sàng (Clinical Decision Support System).
- **Hiện trạng triển khai:** Kết quả CDSS hiện được tính động trong `backend/services/cdss_engine.py` và lưu kèm bản duyệt trong `reviews.hitl_feedback`. Bảng `region_cdss_assessments` là lược đồ snapshot bất biến cho từng vùng (khóa theo `assessment_revision`), đã có trong CSDL nhưng chưa có luồng ghi.
- **Quy tắc y khoa tích hợp:**
  - Phân tầng nguy cơ ác tính theo chuẩn **O-RADS v2022** (O-RADS 1 đến O-RADS 5).
  - Tiêu chuẩn **IOTA Simple Rules** và mô hình **IOTA ADNEX**.
  - **Quy tắc nang sinh lý bất biến:** Các nang noãn hoặc nang đơn giản có kích thước $< 30\text{ mm}$ ở phụ nữ độ tuổi sinh sản được tự động phân loại là nang sinh lý (O-RADS 1), không xếp vào nhóm u bệnh lý.

### 3.9. `NHAT_KY_KIEM_TOAN` (Nhật ký kiểm toán chỉ ghi thêm - Append-Only Audit Log)
- **Tên vật lý:** `audit_logs`.
- **Ý nghĩa:** Nhật ký kiểm toán chỉ ghi thêm ở tầng ứng dụng; SQLite và PostgreSQL đều cài trigger tại tầng CSDL để chặn UPDATE/DELETE (`backend/db/database.py`, `_ensure_audit_immutability` và `_ensure_audit_immutability_postgres`). Ghi nhận các hành động nhạy cảm để truy vết nghiên cứu; trigger chặn sửa/xóa không phải chứng nhận tuân thủ tiêu chuẩn bên ngoài.

---

## 4. BẢNG PHÂN LOẠI & LÝ DO TỒN TẠI CỦA CÁC BẢNG KỸ THUẬT

Bên cạnh 9 thực thể nghiệp vụ cốt lõi, hệ thống duy trì các bảng kỹ thuật phục vụ an toàn vận hành:

| Nhóm kỹ thuật | Tên bảng CSDL | Mục đích & Lý do tồn tại trong kiến trúc |
|---|---|---|
| **Đồng thời (Concurrency)** | `case_leases` | Khóa phân tán (distributed lease) chống xung đột dữ liệu khi nhiều bác sĩ hoặc nhiều tab trình duyệt cùng mở một ca khám. Tự động giải phóng sau thời gian timeout. |
| **Bảo đảm Lũy thừa (Idempotency)** | `review_batches`, `region_assignment_batches` | Nhóm các thao tác gửi duyệt và phân vùng tổn thương thành lô duy nhất kèm `idempotency_key`. Chống lặp dữ liệu khi mạng chập chờn hoặc bác sĩ bấm đúp chuột. |
| **Telemetry thao tác giao diện** | `ui_events` | Telemetry vi mô tần suất cao (ví dụ mở ca, stroke, đổi bên, sửa trường, in); trường thời gian như `t_ms` dùng tổng hợp KPI tốc độ/thao tác giao diện. |
| **Chuỗi sự kiện HITL** | `hitl_sessions`, `hitl_events` | Sự kiện gắn với `session_id`/`task_id`, thứ tự `seq`, thời lượng phiên và `payload_hash`; phục vụ nghiên cứu luồng Human-in-the-Loop theo thứ tự. |
| **Bảo mật & Xác thực Google SSO** | `auth_rate_limits`, `pending_google_identity_links` | Kiểm soát tốc độ thử đăng nhập (Rate Limiting) chống tấn công Brute-force; hàng chờ quản trị viên duyệt liên kết tài khoản Google SSO. |
| **Phân quyền đa vai trò** | `user_role_grants` | Cấp vai trò `DOCTOR` / `ADMIN` cho từng tài khoản (một người có thể giữ cả hai); `users.role` chỉ còn là vai trò mặc định. |
| **Lượt khám & Số Visit** | `studies`, `visit_number_sequences` | `studies` lưu lượt khám. `visit_number_sequences` cấp số Visit 6 chữ số trong cùng giao dịch tạo ca. |
| **Bản nháp mặt nạ** | `manual_mask_drafts` | Lưu bản nháp mặt nạ bác sĩ vẽ tay theo `revision`, bất biến sau khi ghi; cho phép khôi phục khi đóng tab giữa chừng. |
| **Dọn dẹp Tệp An toàn (Outbox Pattern)** | `pending_file_deletions` | Cơ chế Outbox lưu danh sách tệp ảnh/mask cần xóa trên đĩa cứng; tiến trình nền sẽ xử lý không đồng bộ, tránh nghẽn I/O và bảo đảm tính toàn vẹn ACID của giao dịch CSDL. |
| **Tổ chức & Hạ tầng** | `facilities`, `notifications`, `active_learning_queue` | Mỗi cơ sở quản lý danh mục khoa trong `facilities.config.departments`. API kiểm tra khoa của người dùng theo `users.facility_id`. Hệ thống ghi thông báo khi phân công ca và lưu hàng đợi học chủ động trong cùng giao dịch với bản duyệt. |

### Rà soát các dạng chuẩn

| Dạng chuẩn | Áp dụng trong hệ thống |
| --- | --- |
| 1NF | Mỗi ảnh là một dòng trong `images`, mỗi quyền là một dòng trong `user_role_grants`. Danh mục khoa trong `facilities.config.departments` là tập con có ID, tên và mã riêng. Đây là ứng viên để tách thành bảng `facility_departments`, sau khi đối soát danh mục cũ và cách gán khoa cho người dùng. |
| 2NF | Mọi thuộc tính không khóa phải phụ thuộc vào toàn bộ mỗi khóa ứng viên. Ví dụ, `(user_id, role)` xác định một lần cấp quyền, còn họ tên chỉ phụ thuộc vào `user_id` và nằm trong `users`. |
| 3NF | Trước nâng cấp, `active_learning_queue.review_id → image_id → study_id`. Một ảnh có thể có nhiều bản duyệt, nên `image_id` không xác định duy nhất một dòng hàng đợi. Sau nâng cấp, hàng đợi giữ `review_id`, mẫu nghiên cứu và thời điểm tạo. Ca, ảnh và dự đoán được lấy từ `reviews` và `images`. |
| BCNF và 4NF | BCNF yêu cầu vế trái của mọi phụ thuộc hàm không tầm thường là siêu khóa. 4NF áp dụng điều kiện đó cho cả phụ thuộc đa trị không tầm thường. Chẳng hạn, nếu danh sách khoa và danh sách thiết bị của một cơ sở được quản lý độc lập, lưu hai quan hệ riêng sẽ tránh nhân chéo số dòng theo khoa và thiết bị. Chưa có cơ sở để kết luận toàn bộ schema đạt BCNF hoặc 4NF. |

Với danh mục khoa, thiết kế đề xuất là `facility_departments(facility_id, department_id, code, name)` với khóa chính `(facility_id, department_id)`. Việc gán khoa dùng khóa ngoại ghép `(facility_id, department_id)` để ngăn gán sang cơ sở khác. Trước khi đổi cột `users.department`, cần ánh xạ các giá trị tên, mã và ID hiện có, kiểm tra trùng theo quy tắc so sánh không phân biệt hoa thường và giữ thông tin chưa ánh xạ để đối soát.

Các ứng viên cần xác định thêm quy tắc nghiệp vụ trước khi đổi schema gồm `patient_directory.birth_year` (hỗ trợ hồ sơ chỉ biết năm sinh), `users.role` (tương thích dữ liệu cũ và luồng khởi tạo quyền) và các ID lặp ở bảng sự kiện phân vùng (cần đối soát với lô gán vùng và lịch sử đã lưu). Mặt nạ RLE, mẫu nghiên cứu và phản hồi theo phiên bản được lưu như payload của từng sự kiện để bảo toàn hình dạng dữ liệu và nguồn gốc.

Xem [migration hàng đợi học chủ động](migrations/2026-11-19-normalize-active-learning-queue.md) để biết cách nâng cấp và đối chiếu dữ liệu.

Các bảng của tính năng đã khai tử (`correction_requests` — luồng hiệu chỉnh cho kỹ thuật viên; `email_verification_challenges` — đăng ký bằng OTP email) được tự động xóa khi khởi động nếu không còn dữ liệu (`_drop_retired_schema` trong `backend/db/database.py`); bảng còn dữ liệu được giữ nguyên.

---

## 5. CÁC QUY TẮC BẤT BIẾN NGHIỆP VỤ & KỸ THUẬT (SYSTEM INVARIANTS)

1. **Thứ bậc ưu tiên thẩm quyền đo đạc (Measurement Authority Hierarchy):**
   $$\text{Giá trị Bác sĩ duyệt trong } \texttt{reviews} > \text{Số đo tự động trong } \texttt{predictions} > \text{Sự kiện Caliper từng vùng trong } \texttt{region_caliper_events}$$
   Bác sĩ là người quyết định y khoa tối cao. Khi có sự khác biệt giữa AI gợi ý và số đo bác sĩ kéo thước, giá trị trong `reviews` được chọn làm Ground Truth chính thức.

2. **Cơ chế lưu trữ Mặt nạ (RLE Mask vs Canvas Rendering):**
   - Trong CSDL: Mặt nạ phân đoạn nhị phân được lưu trữ dưới dạng chuỗi Run-Length Encoding (RLE) nén hoặc JSON để tiết kiệm dung lượng đĩa (giảm $> 95\%$ so với lưu ảnh thô).
   - Trên Frontend Canvas: Trình duyệt giải mã chuỗi RLE thành đối tượng `ImageData` và vẽ trực tiếp lên thẻ `<canvas>` độ phân giải $512\times 512$, cho phép bác sĩ dùng công cụ Cọ (Brush) và Tẩy (Eraser) chỉnh sửa từng pixel mượt mà.

3. **Trường `uncertainty_map_png`:**
   Bản đồ bất định được sinh từ entropy nhị phân của xác suất từng pixel ngay khi suy luận (chưa hiệu chỉnh, RUO). Giao diện tự động ẩn lớp bất định khi trường này mang giá trị `NULL` (dự đoán cũ hoặc dữ liệu seed), không phát sinh lỗi. Ước lượng bất định bằng Monte Carlo Dropout là hướng mở rộng, chưa triển khai.

4. **Đồng bộ hóa vị trí buồng trứng (`ovary_side` vs `laterality`):**
   Hệ thống kiểm tra sự nhất quán giữa bên buồng trứng được khám ở cấp độ ca (`studies.ovary_side`: 'LEFT', 'RIGHT', 'BOTH', 'UNKNOWN') và bên buồng trứng gắn với từng ảnh siêu âm (`images.laterality`: 'L', 'R'). Mọi trường hợp lệch pha được tầng service ghi cảnh báo và xử lý đồng bộ.

5. **Chốt chặn an toàn Nghiên cứu (RUO - Research Use Only Gate):**
   Endpoint `POST /api/generate-report` hiện trả **HTTP 501 Not Implemented**. Kết quả phân đoạn và đánh giá CDSS được trình bày trong phạm vi bản thảo nghiên cứu (Research Draft Preview) kèm cảnh báo RUO; đây không phải xác nhận tuân thủ quy định đạo đức hoặc phê duyệt lâm sàng.
