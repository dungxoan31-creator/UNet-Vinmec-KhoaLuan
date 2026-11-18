# BẢNG CHECKLIST KIỂM THỬ THỦ CÔNG ĐẦU-CUỐI (E2E MANUAL TESTING CHECKLIST)
## HỆ THỐNG TRỢ LÝ AI HỖ TRỢ PHÂN TÍCH SIÊU ÂM BUỒNG TRỨNG (OVCA-WORKSTATION)

> **Mục đích**: Tài liệu hóa các bước kiểm thử giao diện thực tế (UI/UX) và tích hợp backend cho Bác sĩ (`DOCTOR`) và Quản trị viên (`ADMIN`), phục vụ nghiệm thu khóa luận tốt nghiệp và bảo chứng trước hội đồng.

> **Trạng thái kiểm chứng**: Chưa kiểm UI. Test pytest dùng `TestClient` để kiểm tra hợp đồng API; suy luận trong test thay bằng synthetic stub với `confidence=0.5`, nên không kiểm tra chất lượng mô hình hay hiệu năng lâm sàng. API pass không đồng nghĩa UI đã pass.

---

### Hướng Dẫn Khởi Động Môi Trường Cục Bộ (Windows Localhost)

#### 1. Khởi động Backend API Server (FastAPI + SQLite WAL)
Mở terminal PowerShell tại thư mục gốc `E:\UNet-Vinmec-KhoaLuan`:
```powershell
# Kích hoạt môi trường ảo Python 3.12
.\.venv\Scripts\Activate.ps1

# Chạy Backend Uvicorn trên cổng 8000
python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --reload
```
*Kiểm tra sức khỏe hệ thống*: Truy cập `http://127.0.0.1:8000/api/health` trả về `{"status": "ok"}`.

#### 2. Khởi động Frontend Web Application
Mở terminal thứ hai tại thư mục gốc:
```powershell
# Chạy HTTP Server phục vụ giao diện tĩnh
python -m http.server 3000 --directory frontend
```
*Truy cập giao diện*: Mở trình duyệt tại `http://localhost:3000` (hoặc cổng cấu hình reverse proxy).

---

### Bảng Kịch Bản Kiểm Thử Đầu-Cuối (10 Kịch Bản Trọng Yếu)

| STT | Bước / Kịch bản | Hành động giao diện (UI Action) | Đã tự động hóa ở API? (Y/N) | Kết quả kỳ vọng (Expected Result) | Trạng thái xác minh | Ghi chú kỹ thuật & Endpoint kiểm chứng |
| :---: | :--- | :--- | :---: | :--- | :--- | :--- |
| **1** | **Đăng nhập thật bằng Google SSO** | Bấm "Đăng nhập bằng Google", chọn tài khoản Google đã được quản trị viên cấp quyền, hoàn tất màn hình đồng ý. | **N** | Phiên đăng nhập hợp lệ và điều hướng đến Worklist. | **CHƯA KIỂM UI** | E2E pytest tự tạo JWT; không xác nhận đăng nhập Google thật. `GET /api/auth/google/config`, `POST /api/auth/google/callback`. Hệ thống không có đăng nhập mật khẩu hay OTP email. |
| **2** | **Tiếp nhận ca mới và lượt khám** | Từ Worklist bấm “Tiếp nhận ca mới”, nhập thông tin hợp lệ và bấm tạo ca. | **Y** | API tạo ca và trả mã ca/lượt khám. | **API TestClient; UI chưa kiểm** | `POST /api/cases`; pytest dùng payload tổng hợp và `Idempotency-Key`. |
| **3** | **Tải ảnh siêu âm** | Trong ca, chọn tệp ảnh tổng hợp hợp lệ và bấm tải lên. | **Y** | API giải mã, lưu ảnh và trả `image_id`. | **API TestClient; UI chưa kiểm** | `POST /api/upload` multipart (`study_id`, `laterality`, `file`); test dùng ảnh trong `synthetic-demo`. |
| **4** | **Yêu cầu inference và hiển thị mặt nạ** | Bấm “Phân tích AI”, kiểm tra phản hồi và lớp phủ. | **Y** | API trả mask RLE; UI hiển thị trạng thái và lớp phủ phù hợp. | **API TestClient với stub; UI chưa kiểm** | `POST /api/predict/{image_id}`. Stub cố định `confidence=0.5`, `model_version=test-only`; đây không phải kiểm thử U-Net++ hay chất lượng mô hình. |
| **5** | **Vẽ và tẩy mask trong viewer** | Tự bấm Brush/Eraser, vẽ rồi xóa một vùng, kiểm tra thay đổi trên canvas và lưu nháp. | **N** | Canvas phản ánh thao tác và trạng thái lưu nháp nhất quán. | **CHƯA KIỂM UI** | Bắt buộc kiểm thủ công trên viewer; kiểm API draft không chứng minh canvas hoạt động. |
| **6** | **Caliper D1 và D2** | Tự bấm công cụ caliper, đo D1 và đường kính vuông góc D2, kiểm tra đơn vị/điểm đầu-cuối. | **N** | Hai phép đo hiển thị đúng và được giữ khi lưu review. | **CHƯA KIỂM UI** | Bắt buộc thao tác thủ công. API E2E gửi một D1 mẫu, không kiểm thao tác pixel hay D2 trên UI. |
| **7** | **Xem panel bất định khi `uncertainty_map_png` là NULL** | Mở panel bất định với phản hồi không có uncertainty map; kiểm tra nội dung rỗng/không khả dụng và cảnh báo an toàn. | **N** | UI không hiển thị heatmap giả hoặc khẳng định độ chắc chắn khi map vắng mặt. | **CHƯA KIỂM UI** | Synthetic stub trả `uncertainty_map_png=None`; cần tự bấm và quan sát trên giao diện. |
| **8** | **Lưu bác sĩ duyệt kết quả** | Chọn O-RADS, nhập ghi chú và bấm lưu duyệt. | **Y** | `POST /api/reviews/batch` lưu review với revision hiện hành. | **API TestClient; UI chưa kiểm** | Test gửi RLE, O-RADS và một caliper D1; kết quả nghiên cứu cần bác sĩ xem xét/xác nhận theo HITL. |
| **9** | **Worklist và danh sách ảnh** | Quay lại Worklist, mở ca vừa tạo, kiểm tra ảnh, nhãn và hành động điều hướng. | **Y** (API); UI cần bấm | API liệt kê ca/ảnh; UI hiển thị đúng nội dung và mở được ca. | **API TestClient; UI chưa kiểm** | `GET /api/cases` được test; bắt buộc tự bấm Worklist để kiểm bố cục/render/navigasi. |
| **10** | **Kiểm tra route correction đã retire** | Không cần bấm luồng correction từ UI; kiểm tra endpoint legacy chỉ nếu duy trì hợp đồng tương thích. | **Y** | API hiện trả 410; điều này không xác nhận trạng thái dữ liệu hoặc yêu cầu xóa bảng. | **API TestClient; UI chưa kiểm** | `POST /api/workspace/cases/{id}/corrections`; nguồn gốc 410 và mức sử dụng dữ liệu xem Mục C trong báo cáo. |
| **11** | **Admin xem audit logs** | Đăng nhập ADMIN thật, mở trang nhật ký và xem sự kiện gần nhất. | **Y** (API); UI cần bấm | API trả audit logs; UI hiển thị đúng dữ liệu/quyền truy cập. | **API TestClient; UI chưa kiểm** | `GET /api/admin/audit-logs`; pytest chỉ kiểm API, không kiểm trang admin. |

---

### Các bước người dùng phải tự kiểm trên UI

- Đăng nhập OTP qua email thật.
- Mở Worklist, xác nhận ca/ảnh hiển thị và điều hướng đúng.
- Trên viewer, tự bấm Brush/Eraser và kiểm tra canvas/lưu nháp.
- Tự bấm caliper để đo D1 và D2.
- Mở panel bất định với `uncertainty_map_png = NULL` và kiểm tra UI không tạo heatmap thay thế.
- Đăng nhập ADMIN và tự mở trang audit logs.

**Tất cả bước giao diện trên hiện ghi nhận “CHƯA KIỂM UI”. Người dùng cần tự thực hiện chúng trước khi merge.**

### Chốt chặn An Toàn RUO (Research Use Only)
- **Thử nghiệm**: Bấm nút hoặc gửi request xuất phiếu kết quả chẩn đoán chính thức: `POST /api/generate-report`.
- **Kết quả bắt buộc**: Hệ thống trả về **`HTTP 501 Not Implemented`** kèm cảnh báo:
  > *"Workstation phục vụ mục đích nghiên cứu (RUO). Tính năng xuất báo cáo chẩn đoán chính thức chưa được phê duyệt lâm sàng."*
- **Ý nghĩa kiểm thử**: Xác nhận route báo cáo đang bị chặn bằng HTTP 501; đây không phải chứng nhận tuân thủ quy định y tế hoặc phê duyệt lâm sàng.
