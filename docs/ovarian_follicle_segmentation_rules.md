# BỘ QUY TẮC PHÂN ĐOẠN & ĐỊNH LƯỢNG NANG NOÃN TRÊN SIÊU ÂM BUỒNG TRỨNG
## (Ovarian Ultrasound Follicle Segmentation & Morphometry Specification)

> **Mã tài liệu**: `SPEC-MED-FOLLICLE-SEG-01`  
> **Áp dụng cho**: Workspace `UNet-Vinmec-KhoaLuan` (Pipeline huấn luyện U-Net++, Module suy luận `backend/services/inference_engine.py`, Bộ xử lý hình thái `backend/services/morphology_extractor.py`, Tiền xử lý `backend/services/preprocessor.py`, và Giao diện Bác sĩ `HITL Reviewer`).  
> **Tiêu chuẩn y khoa đối chiếu**: ACR O-RADS US v2022, Hướng dẫn Đồng thuận Quốc tế PCOS (Rotterdam 2003 & Monash/ESHRE 2023).  
> **Chế độ vận hành**: RUO (*Research Use Only*). Nghiêm cấm tự động xuất kết luận chẩn đoán xác định mà không có xác nhận của Bác sĩ chuyên môn.

---

## 1. BẢNG NGUYÊN TẮC PHÂN ĐOẠN LÂM SÀNG (R01 – R12)

| Mã | Quy Tắc | Yêu Cầu Kỹ Thuật & Giải Phẫu Bắt Buộc | Đối Tượng Áp Dụng |
| :--- | :--- | :--- | :--- |
| **R01** | **Xác định Vùng Quan tâm (ROI)** | Chỉ phân đoạn các cấu trúc nang thuộc chủ mô buồng trứng (*ovarian stroma*). Loại trừ vùng ngoài buồng trứng, mạch máu chậu hông (*iliac vessels*), bàng quang, quai ruột và viền đen fan-beam. | AI Model / Labeling Doctor |
| **R02** | **Nhận diện Nang Noãn** | Ưu tiên cấu trúc tròn hoặc bầu dục, **trống âm hoặc giảm âm hoàn toàn (anechoic/hypoechoic)**, có tăng âm thành sau (*posterior enhancement*) và bờ ranh giới giải phẫu tương thích. | AI Model / Doctor |
| **R03** | **Định dạng Pixel Mask** | Định dạng nhị phân 8-bit chuẩn: **Background (Nền/Mô đệm) = `0`**, **Foreground (Lòng nang) = `255`** (trong tensor huấn luyện chuẩn hóa về `{0.0, 1.0}`). Tuyệt đối không sinh giá trị pixel xám trung gian `[1..254]`. | Training Pipeline / Storage |
| **R04** | **Đường Biên Ranh Giới** | Mask chỉ bao phủ lòng chứa dịch nang (*inner lumen*). **Tuyệt đối không lấy thành nang (*cystic wall*)**, bờ phản âm tăng sinh mạch, hay mô đệm liên kết xung quanh. | Annotation / Post-processing |
| **R05** | **Tách Nang Độc lập (Instance Separation)** | Mỗi nang noãn phân biệt được trên hình ảnh là một thực thể độc lập (*discrete instance*). Không nối liền (*fuse/bridge*) các nang nằm gần nhau thành một mảng liên thông duy nhất. | Watershed Engine |
| **R06** | **Ranh giới Tiếp xúc Nang Chùm** | Chỉ tách hai nang tiếp xúc khi có bằng chứng vách ngăn mô đệm mỏng hoặc sự thắt hẹp giải phẫu (*topological saddle boundary*). Không tự ý chẻ đôi một nang méo mó khi không có vách ngăn. | Marker Watershed |
| **R07** | **Bảo toàn Nang Kích thước Nhỏ** | Nang nhỏ ($2 - 4\,\text{mm}$) mang ý nghĩa tiên lượng lâm sàng then chốt (tiêu chuẩn Rotterdam/Monash). Thuật toán hậu xử lý (co/giãn hình thái học) không được làm triệt tiêu các nang nhỏ có tín hiệu thực tế. | Morphology Extractor |
| **R08** | **Bảo toàn Hình thái Học Thực tế** | Giữ nguyên hình dạng đường biên sinh học tự nhiên (dù bị chèn ép méo mó). Không sử dụng thuật toán làm tròn nhân tạo (*circular/elliptical forcing*) làm sai lệch diện tích thực tế. | Post-processing |
| **R09** | **Loại bỏ Nhiễu & Vật cản** | Khử và loại trừ triệt để: bóng cản âm (*acoustic shadows*), nhiễu đốm hạt (*speckle noise*), ký hiệu thước đo Caliper của máy siêu âm, và chữ/chỉ số giao diện người dùng (*burn-in UI text*). | UltrasoundPreprocessor |
| **R10** | **Cảnh báo Vùng Nghi ngờ (Flagging)** | Các cấu trúc dịch không đồng nhất, nang xuất huyết hoặc nang vách hóa nghi ngờ O-RADS 3+ phải được gắn cờ `AMBIGUOUS_STRUCTURE` để Bác sĩ rà soát thủ công, không nội suy võ đoán. | HITL Engine |
| **R11** | **Bảo toàn Hệ Tọa độ Gốc (1:1)** | Mask dự đoán và mask nhãn phải trùng khít 100% tọa độ gốc $(W, H)$ của ảnh siêu âm. Khi Letterbox Resize sang $512 \times 512$, bắt buộc dùng phép nội suy `cv2.INTER_NEAREST` và unpad chuẩn xác. | Preprocessor / Inference |
| **R12** | **Kiểm định Chồng khớp Trực quan (QC)** | Bắt buộc đối chiếu lớp phủ bán trong suốt (*Color Overlay*, Alpha $\approx 0.4$) giữa mask và ảnh siêu âm gốc trước khi lưu vào WORM Audit Log và cơ sở dữ liệu. | Frontend / WORM Logger |

---

## 2. QUY CHUẨN ĐẦU RA MÃ HÓA (OUTPUT ARTIFACT STANDARDS)

Để đáp ứng đồng thời cả bài toán **Phân đoạn học sâu (Semantic Segmentation)** và **Định lượng lâm sàng (Follicle Instance Counting)**, hệ thống áp dụng kiến trúc lưu trữ song song 2 lớp mask:

```
[Ảnh Siêu âm Gốc]
       │
       ▼
┌─────────────────────────────────┐
│   U-Net++ ResNet34 scSE         │ ──> [Semantic Mask: 0 / 255]
└─────────────────────────────────┘     (Huấn luyện Loss / Hiển thị lớp phủ)
       │
       ▼
┌─────────────────────────────────┐
│ Distance + Watershed Separation │ ──> [Instance Label Mask: IDs 1..N]
│ (morphology_extractor.py)       │     (Đo Caliper D1/D2, Đếm nang PCOS)
└─────────────────────────────────┘
```

### 2.1. Lớp 1: Semantic Mask (`*_mask.png`)
* **Mục đích**: Đầu vào/đầu ra trực tiếp cho mô hình phân đoạn U-Net++ (tính toán hàm mất mát Combo Loss: $L_{\text{Dice}} + L_{\text{BCE}}$ hoặc Focal Tversky Loss) và lớp phủ trực quan (`Color Overlay`).
* **Định dạng file**: PNG 8-bit, 1 kênh Grayscale (`cv2.IMREAD_GRAYSCALE`).
* **Kích thước**: Trùng khớp tuyệt đối $W \times H$ với ảnh siêu âm gốc.
* **Giá trị pixel**: Nhị phân tuyệt đối:
  * `0`: Nền, mô đệm buồng trứng, cấu trúc không phải nang.
  * `255`: Vùng lòng nang noãn (*inner lumen*).
* **Kiểm tra tính toàn vẹn**: Hàm `ai_training/mask_mapping.py:load_verified_mask` xác thực chữ ký SHA-256 đối chiếu giữa các biến thể mask nhị phân.

### 2.2. Lớp 2: Instance Label Mask / Structured JSON (`*_instance.png` & `items`)
* **Mục đích**: Tách biệt từng cá thể nang noãn nhằm phục vụ đếm số lượng, trích xuất số đo hình thái học và phân loại nang theo ngưỡng kích thước lâm sàng.
* **Định dạng dữ liệu**: Mảng ma trận nhãn số nguyên (`uint16`) kết hợp cấu trúc JSON có định danh:
  * `0`: Nền.
  * `1 .. N`: Mã định danh ($ID$) riêng biệt cho từng nang noãn phân lập được.
* **Cấu trúc trường dữ liệu của từng nang (`items` trong `InferenceResponse`)**:
  * `id`: Thứ tự nang ($1..N$).
  * `center`: Tọa độ tâm nang $[x, y]$ trên ảnh gốc.
  * `bbox`: Khung bao quanh $[x_{\min}, y_{\min}, \text{width}, \text{height}]$.
  * `area_px`: Diện tích tính theo điểm ảnh ($px$).
  * `diameter_px`: Đường kính tương đương điểm ảnh ($D_{eq} = 2 \times \sqrt{\text{area} / \pi}$).
  * `diameter_mm`: Đường kính quy đổi milimet (khi đã hiệu chuẩn qua $pixel\_spacing\_mm$).
  * `in_pcos_range`: Cờ boolean đánh dấu nang có đường kính nằm trong dải lâm sàng Rotterdam/Monash ($2.0 - 9.0\,\text{mm}$).

---

## 3. NGUYÊN TẮC BỔ SUNG TRONG HUẤN LUYỆN AI (TRAINING SAFEGUARDS)

1. **Không giả định cố định số lượng nang**: Tuyệt đối không hardcode số lượng nang mẫu (ví dụ: mốc ước lượng 12 nang). Số lượng nang phải được mô hình suy luận từ dữ liệu mật độ điểm ảnh thực tế.
2. **Không phân ngưỡng màu đơn thuần (Thresholding Rejection)**: Không sử dụng ngưỡng sáng tối cố định (Otsu/Global Threshold) để tạo nhãn vì các vùng bóng cản âm (*acoustic shadows*) hoặc dịch tự do vùng chậu cũng có độ hồi âm thấp tương tự lòng nang.
3. **Hiệu chuẩn độ phân giải vật lý (Calibration Scaling)**:
   * Mọi quyết định lâm sàng dựa trên kích thước nang (ví dụ: đếm nang $2-9\,\text{mm}$) chỉ được kích hoạt khi có thẻ DICOM `PixelSpacing (0028,0030)` hoặc Bác sĩ đã hiệu chỉnh thước đo Caliper D1/D2 thực tế.
   * Khi chưa hiệu chuẩn, hệ thống ghi nhận `calibrated: false` và giữ nguyên đơn vị pixel, không ước lượng kích thước vật lý mm giả mạo.
4. **Kiểm soát làm trơn biên (Anti-Over-smoothing)**:
   * Trong quá trình Data Augmentation và Post-processing, cấm sử dụng Gaussian Blur hoặc phép toán đóng/mở hình thái học có kích thước kernel quá lớn ($> 5 \times 5$), tránh làm biến mất các nang nhỏ hoặc xóa nhòa vách ngăn giữa hai nang cạnh nhau.
5. **Cơ chế Phê duyệt Chuyên môn (Doctor Validation Gate)**:
   * Toàn bộ dữ liệu mask đưa vào tập huấn luyện chính thức (`splits/unified_vinmec_clean`) phải được gắn nhãn hoặc rà soát bởi tài khoản có vai trò `DOCTOR`.
   * Các ca có ranh giới phức tạp cần được lưu kèm cờ trạng thái `region_semantics: "UNCONFIRMED"` cho đến khi có chữ ký số/xác nhận từ Bác sĩ phụ trách.

---

## 4. MASTER RULE ENGINE SPECIFICATION (DÀNH CHO AI AGENT & PIPELINE MÃ NGUỒN)

```yaml
# ==============================================================================
# OVARIAN ULTRASOUND FOLLICLE SEGMENTATION & MORPHOMETRY ENGINE
# STRICT AGENT CODEBASE DIRECTIVE - APPLIED TO UNet-Vinmec-KhoaLuan
# ==============================================================================

ROLE_ACTORS:
  DOCTOR: [Upload, Run_AI, Adjust_Calipers_D1_D2, Edit_Brush_Eraser, Review_ORADS, Confirm_Follicles, Export]
  ADMIN:  [User_Provisioning, Role_Audit, Weights_Registry, WORM_Logs, Database_Backup]

PREPROCESSING_PIPELINE:
  Target_Resolution: [512, 512]
  Resize_Technique: Letterbox Padding (Preserve native aspect ratio via black borders)
  Interpolation:
    Image: cv2.INTER_LINEAR
    Mask:  cv2.INTER_NEAREST  # MANDATORY: Zero tolerance for boundary pixel drift
  Coordinate_Restoration: Unpad and rescale back to exact source coordinates (1:1 pixel registration)

SEGMENTATION_OBJECTIVES:
  Lumen_Boundary_Extraction:
    - Target: Anechoic/hypoechoic follicular fluid pockets.
    - Exclusion: Surrounding stromal tissue, internal hemorrhage clot, acoustic artifacts, DICOM burn-in text.
    - Topology: Irregular, compliant biological borders; strictly avoid forced circularization.

INSTANCE_SEPARATION_LOGIC:
  Method: Marker-controlled Distance Transform Watershed with Saddle Depth Threshold
  Module_Reference: backend.services.morphology_extractor.separate_and_count_follicles
  Heuristics:
    - Saddle_Threshold (min_saddle_depth_px): 2.0 px
    - Minimum_Area (min_area_px): 12 px (prevent speckle noise counting)
    - Touching_Follicles: Split only when topological watershed saddle exists; never hallucinate septum.
    - Diameter_Metric: Equivalent Area Diameter D_eq = 2 * sqrt(Area / pi)

CLINICAL_CALIBRATION_AND_SAFETY:
  Calibration: Dependent on DICOM tag (0028,0030) or Caliper D1/D2 calibration (pixel_spacing_mm).
  PCOS_Diagnostic_Range: [2.0 mm, 9.0 mm] (Per Rotterdam 2003 / Monash 2023 guideline).
  Clinical_Safeguard:
    - RUO_Compliance: Prohibit hardcoded automated PCOS diagnostic outputs.
    - Status_Field: Always flag analysis_status = "SUCCEEDED", region_semantics = "UNCONFIRMED".
    - Doctor_Override: Final follicle count is valid ONLY after explicit DOCTOR confirmation.
```

---

## 5. ÁNH XẠ KIẾN TRÚC VỚI CODEBASE HIỆN TẠI

| Thành Phần Codebase | Vị Trí File | Vai Trò & Ràng Buộc Kỹ Thuật |
| :--- | :--- | :--- |
| **Tiền Xử Lý & Khôi Phục Tọa Độ** | `backend/services/preprocessor.py` | Thực thi `letterbox_resize` với `cv2.INTER_NEAREST` cho mask. Khôi phục tọa độ 1:1 qua `unpad_coordinates` bảo đảm kích thước không bị lệch méo. |
| **Tách Nang Watershed & Đo Hình Thái** | `backend/services/morphology_extractor.py` | Hàm `separate_and_count_follicles` và `separate_and_count_follicles_gradient` thực hiện phân ranh giới các nang dính nhau, tính $D_{eq}$ và lọc nang trong khoảng $2 - 9\,\text{mm}$. |
| **Động Cơ Suy Luận Tích Hợp** | `backend/services/inference_engine.py` | Gọi phân đoạn U-Net++, chuyển đổi mask nhị phân sang cấu trúc định lượng nang, kiểm soát cờ lỗi `REGION_SEPARATION_FAILED` và bàn giao kết quả `UNCONFIRMED`. |
| **Đánh Giá Ngưỡng Lâm Sàng (PCOS)** | `backend/services/diagnostic_engine.py` | Kiểm tra ngưỡng nang ($\ge 12$ nang theo Rotterdam 2003 hoặc $\ge 20$ nang theo Monash 2023) hoặc thể tích buồng trứng $\ge 10\,\text{ml}$ kèm cảnh báo khuyến nghị chuyên môn. |
| **Xác Thực Mask Toàn Vẹn** | `ai_training/mask_mapping.py` | Hàm `load_verified_mask` dùng mã băm SHA-256 để đảm bảo mask huấn luyện nhị phân `{0, 1}` khớp chính xác với mask nguồn. |
| **Lược Đồ Dữ Liệu Trao Đổi API** | `backend/schemas/schemas.py` | Định nghĩa `FollicleAnalysisResponse` và trường `follicles` trong `InferenceResponse`, bảo đảm tính tương thích kiểu dữ liệu nghiêm ngặt qua Pyright. |
