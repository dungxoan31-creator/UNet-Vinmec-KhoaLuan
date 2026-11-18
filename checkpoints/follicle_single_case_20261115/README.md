# Fine-tune phân đoạn nang trên một ca đã được xác nhận

Người dùng báo bác sĩ đã xác nhận mask và yêu cầu fine-tune ngày 15/11/2026. Nguồn xác nhận là lời người dùng trong cuộc hội thoại; không có danh tính bác sĩ hoặc tài liệu ký xác nhận được cung cấp. Ảnh và mask vẫn giữ nguyên checksum ban đầu.

## Kết quả trên ảnh dùng huấn luyện

| Chỉ số | Trước fine-tune | Sau fine-tune |
|---|---:|---:|
| Số vùng từ mask mô hình | 1 | 12 |
| Số vùng trong mask tham chiếu | 12 | 12 |
| Dice | 0.482067 | 0.971632 |
| IoU | 0.317581 | 0.944829 |

Kết quả sau fine-tune được tính từ ảnh gốc qua mô hình; không truyền mask tham chiếu vào bước suy luận. Mask tham chiếu chỉ dùng để huấn luyện và tính chỉ số. Số đếm dùng bộ đếm hiện có, không hard-code kết quả 12.

Đã nạp lại checkpoint từ đĩa bằng một `InferenceEngine` mới, kiểm tra SHA-256 và chạy lại luồng tiền xử lý/suy luận/đo trên ảnh nguồn. Kết quả vẫn là 12 vùng và Dice 0.971632; mask khớp hoàn toàn file đã lưu. Chi tiết tại `independent_reload_verification.json`.

## Cấu hình

- U-Net++ ResNet34 khởi tạo từ checkpoint đang được chọn trong `evaluation/selected_model.json`; nạp trọng số strict, không thêm attention khác kiến trúc ban đầu.
- Giữ cố định encoder và thống kê BatchNorm; fine-tune decoder và đầu ra phân đoạn.
- Một ảnh/mask, batch 1, seed 42, AdamW lr 0.0002, loss 0.5 BCE + 0.5 Dice; lật ngang ảnh và mask đồng thời ở bước chẵn.
- Letterbox 512×512, CLAHE và chuẩn hóa giống luồng suy luận hiện tại; ngưỡng giữ nguyên 0.4, TTA lật ngang trung bình xác suất.
- 180 bước tối ưu; chọn checkpoint theo Dice trên ảnh huấn luyện, tốt nhất tại bước 120. Không có tập validation hoặc test.
- GPU RTX 3050 Laptop; vòng huấn luyện và lưu kết quả mất khoảng 46.7 giây, chưa tính khởi tạo thư viện và kiểm tra nạp lại.

## Các file

- `best_training_fit.pth`: trọng số ứng viên; SHA-256 `0636578eb7370e754ec6e73ef5713f304e6658edc24580f52bf25f75a2a7b03b`.
- `experiment_manifest.json`: thông số để nạp ứng viên riêng, ghi rõ chỉ chọn trên train và chưa sẵn sàng phục vụ.
- `before_mask.png`, `after_mask.png`, `after_overlay_numbered.png`: kết quả trước/sau và ảnh đánh số từ dự đoán mới.
- `run_config.json`, `history.json`, `training_fit_report.json`: nguồn dữ liệu, lời xác nhận, cấu hình và lịch sử chạy.
- Script thực nghiệm: `../../artifacts/follicle_reference_20261115/finetune_single_case.py`.

Script thực nghiệm chạy từ gốc dự án bằng `python -m artifacts.follicle_reference_20261115.finetune_single_case`. Đường dẫn đầu ra được cố định cho lần chạy này và script từ chối ghi đè thư mục đã có; muốn tái lập một lần mới cần dùng đường dẫn đầu ra mới.

## Phạm vi sử dụng kết quả

Các chỉ số đều trên đúng ảnh đã dùng huấn luyện: chưa chứng minh tổng quát hóa sang bệnh nhân/ảnh mới. Chưa thay manifest phục vụ, trọng số mô hình đang chạy hoặc dữ liệu ca khám của ứng dụng. Bộ phân loại bệnh lý 8 nhãn không thay đổi trong tác vụ này.

Để đánh giá trước khi thay mô hình phục vụ, cần thêm bộ ảnh–mask từng nang có mục tiêu nhãn tương đồng và tập đánh giá riêng theo bệnh nhân. Không dùng ca này hoặc các ảnh biến đổi từ nó làm test độc lập.
