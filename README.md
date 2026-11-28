# Hệ thống hỗ trợ phân đoạn siêu âm buồng trứng

> Research Use Only (RUO). Bản mẫu nghiên cứu Human-in-the-Loop dùng để hỗ trợ phân đoạn và rà soát ảnh siêu âm. Kết quả cần được người dùng chuyên môn kiểm tra.

## Cài đặt trên Windows

Cài Python 3.12, mở PowerShell tại thư mục dự án rồi chạy:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-runtime.txt
```

## Khởi chạy

**Chạy thử với dữ liệu tổng hợp**

```powershell
.\start.bat test
```

Chế độ này tạo một cơ sở dữ liệu tạm từ dữ liệu mẫu trong `artifacts/synthetic_fixtures/`. Mở `http://127.0.0.1:8000`. Dữ liệu tạm được dọn khi đóng máy chủ.

**Chạy với workspace đã được cấp**

Đặt cơ sở dữ liệu `ovarian_ai.db` và hai khóa `.patient_pid_hmac_secret`, `.app_jwt_secret` vào workspace cục bộ. Mặc định ứng dụng tìm workspace tại `data/demo_workspace`. Có thể đặt `APP_DATA_DIR` trong `.env.local` để trỏ tới thư mục được cấp. Cấu hình `GOOGLE_CLIENT_ID` và `GOOGLE_CALLBACK_URI` theo môi trường đăng nhập.

```powershell
.\start.bat
```

Ứng dụng phục vụ giao diện tại `http://127.0.0.1:8000`, tài liệu API tại `/docs` và trạng thái kỹ thuật tại `/api/health`.

## Mô hình và dữ liệu

Để bật phân đoạn AI, cung cấp tệp trọng số có đường dẫn và SHA-256 khớp với `evaluation/selected_model.json`. Tệp `.pth`, cơ sở dữ liệu vận hành và khóa bảo mật được cấp riêng cho máy chạy.

`evaluation/`, `checkpoints/`, `dataset/` và `ai_training/splits/` lưu các manifest và bằng chứng để truy xuất nguồn gốc mô hình và dữ liệu. Manifest lựa chọn mô hình ghi nhận đánh giá độc lập đang bị chặn. Kết quả trên dữ liệu tổng hợp chỉ phục vụ kiểm tra quy trình.
