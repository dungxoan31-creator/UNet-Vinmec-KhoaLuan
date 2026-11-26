# HỆ THỐNG HỖ TRỢ PHÂN ĐOẠN SIÊU ÂM BUỒNG TRỨNG AI (VINMEC HITL WORKSTATION)

> **Research Use Only (RUO)** — Bản mẫu nghiên cứu ứng dụng Deep Learning phân đoạn tổn thương buồng trứng theo mô hình Human-in-the-Loop tại Bệnh viện ĐKQT Vinmec.

---

## 1. Yêu cầu Hệ thống
- **Hệ điều hành**: Windows 10/11 (khuyến nghị chạy trực tiếp Localhost)
- **Python**: Phiên bản 3.12 (môi trường ảo `.venv`)
- **Node.js**: Phiên bản `>= 18` (phục vụ chạy test và kiểm tra cú pháp giao diện)
- **Phần cứng**: RAM $\ge 8\text{ GB}$; GPU NVIDIA $\ge 4\text{ GB}$ (tự động fallback sang CPU nếu không có CUDA)

---

## 2. Cài đặt Nhanh

### Bước 1: Chuẩn bị Môi trường Python
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

### Bước 2: Chuẩn bị Môi trường Node.js (phục vụ kiểm thử E2E)
```powershell
npm install
```

### Bước 3: Cấu hình Môi trường
Tạo tệp `.env.local` tại thư mục gốc với các biến cơ bản:
```ini
APP_DATA_DIR=data/demo_workspace
APP_ADMIN_EMAIL=dungxoan31@gmail.com
APP_ADMIN_FULL_NAME=Quản trị viên
GOOGLE_CLIENT_ID=
GOOGLE_CALLBACK_URI=http://localhost:8000/api/auth/google/callback
```

---

## 3. Khởi chạy Ứng dụng

### Cách 1: Khởi chạy bằng một cú nhấp (Khuyến nghị)
Nhấp đúp chuột vào tệp `start.bat` tại thư mục gốc của dự án.
Script sẽ:
1. Nạp cấu hình từ `.env.local` nếu có.
2. Kiểm tra cơ sở dữ liệu và khóa bảo mật đã được cấp cho workspace.
3. Khởi động Ollama nếu đã cài đặt và khởi chạy ứng dụng tại **http://127.0.0.1:8000**.
4. Giữ cửa sổ mở khi máy chủ báo lỗi để người dùng đọc thông báo.

### Cách 2: Khởi chạy dòng lệnh thủ công
```powershell
.\.venv\Scripts\Activate.ps1
uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --reload
```
- **Giao diện làm việc (Workstation)**: [http://localhost:8000](http://localhost:8000)
- **API Documentation (Swagger UI)**: [http://localhost:8000/docs](http://localhost:8000/docs)
- **Trạng thái hệ thống**: [http://localhost:8000/api/health](http://localhost:8000/api/health)

---

## 4. Cấu trúc Thư mục Tinh gọn

```text
UNet-Vinmec-KhoaLuan/
│
├── backend/                   # Mã nguồn máy chủ FastAPI
│   ├── app/                   # Cấu hình, router API, phân quyền bảo mật
│   ├── core/                  # Tiền xử lý ảnh, hỗ trợ dữ liệu thử nghiệm
│   ├── db/                    # Kết nối cơ sở dữ liệu và schema SQL
│   ├── models/                # Kiến trúc mô hình mạng nơ-ron
│   ├── schemas/               # Lược đồ Pydantic cho dữ liệu API
│   └── services/              # Nghiệp vụ lâm sàng, CDSS, AI inference
│
├── frontend/                  # Giao diện người dùng Web Workstation
│   ├── app/                   # Logic JavaScript (Vanilla ES6 modules)
│   ├── css/                   # Định dạng giao diện lâm sàng Dark Mode
│   └── assets/                # Biểu tượng và tài nguyên đồ họa
│
├── ai_training/               # Mã nguồn huấn luyện và tinh chỉnh mô hình
├── checkpoints/               # Trọng số mô hình hoạt động (đã xác thực mã băm)
├── dataset/                   # Bộ dữ liệu ảnh siêu âm và nhãn gốc (Vinmec 2D/3D)
├── data/                      # Thư mục lưu trữ CSDL SQLite và tệp tải lên
│   └── demo_workspace/        # CSDL chính thức (ovarian_ai.db) và tệp uploads
│
├── evaluation/                # Báo cáo thẩm định mô hình và bằng chứng kỹ thuật
├── scripts/                   # Công cụ tiện ích, gieo dữ liệu và khởi chạy
├── tests/                     # Toàn bộ kiểm thử tự động (Unit, API, E2E)
│
├── pyproject.toml             # Cấu hình Pytest, Ruff và Pyright
├── requirements.txt           # Danh mục thư viện Python phụ thuộc
├── package.json               # Cấu hình kiểm thử JavaScript
├── start.bat                  # Kịch bản khởi động ứng dụng chính
└── README.md                  # Hướng dẫn cài đặt và vận hành
```

---

## 5. Kiểm tra & Đảm bảo Chất lượng Mã nguồn

Dự án tuân thủ nghiêm ngặt các chốt chặn cơ học (Mechanical Gates):

```powershell
# 1. Kiểm tra định dạng và chuẩn mã nguồn (Ruff Linter)
.\.venv\Scripts\python.exe -m ruff check .

# 2. Kiểm tra an toàn kiểu dữ liệu (Pyright)
.\.venv\Scripts\python.exe -m pyright backend/

# 3. Chạy kiểm thử tự động Python (Pytest)
.\.venv\Scripts\python.exe -m pytest -p no:cacheprovider tests/

# 4. Kiểm tra cú pháp và Unit test Frontend (Node.js)
npm.cmd run syntax-check
node --test tests/*.mjs
```

### Phạm vi bằng chứng nghiệm thu

Trên Windows, `start.bat test` mở ứng dụng kiểm thử thủ công với dữ liệu tổng hợp. `start.bat verify` chạy bộ kiểm chứng tự động, ghi thư mục bằng chứng và trả mã thoát `0` khi đạt, `1` khi có lỗi hoặc đầu vào thay đổi, `2` khi còn điều kiện bị chặn. Bộ khởi chạy kiểm tra upstream của nhánh hiện tại và chỉ fast-forward khi cây làm việc sạch. Nếu bỏ qua cập nhật, màn hình hiển thị lý do.

Các báo cáo nghiệm thu lưu từ các phiên bản trước ghi nhận kết quả của phiên bản được kiểm thử ở thời điểm đó. Những kết quả này là tuyên bố lịch sử, chưa xác minh ở codebase hiện tại. Chỉ dùng log của lần chạy hiện tại để quyết định nghiệm thu nhánh đang bàn giao.

Manifest lựa chọn mô hình trong `evaluation/selected_model.json` ghi `independent_test_status: BLOCKED`. Tập kỹ thuật tổng hợp chỉ dùng để đánh giá quy trình, nên không dùng kết quả trên tập này để khẳng định đánh giá độc lập. Phát hành lâm sàng và xuất ZIP hồ sơ cần quyết định riêng dựa trên bằng chứng hiện hành.
