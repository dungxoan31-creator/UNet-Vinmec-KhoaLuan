# Ứng viên scSE theo SPEC-MED-FOLLICLE-SEG-01

Đã fine-tune U-Net++ ResNet34 scSE từ checkpoint scSE được xác minh SHA-256, trên đúng cặp ảnh–mask người dùng báo bác sĩ đã xác nhận. Đây là thực nghiệm một ca, không phải huấn luyện/kiểm định độc lập.

- Checkpoint: `best_training_fit.pth`, SHA-256 `894c7ad23666f00d49ed2ea51bd6794c6f47a3da6e1a87b01dd54712352cd6d4`.
- Dice trên ảnh huấn luyện: 0.970475; IoU: 0.942643; số vùng dự đoán/tham chiếu: 12/12.
- 180 bước, checkpoint tốt nhất tại bước 140 theo Dice; không dùng số vùng làm điều kiện dừng/chọn checkpoint.
- `after_mask.png`: semantic uint8 0/255, 857×678.
- `after_instance.png`: label uint16, ID khớp `after_items.json`.
- `after_overlay.png`: lớp phủ alpha 0.4 và đánh số để rà soát.
- `before_*` và `reference_*`: đầu ra khởi tạo và mask tham chiếu ở cùng định dạng.
- `independent_reload_verification.json`: kiểm tra từ engine mới sau khi nạp lại checkpoint. “Independent reload” là tiến trình nạp kiểm tra mới, **không phải tập test độc lập**.
- `run_config.json`, `history.json`, `training_fit_report.json`: đầy đủ cấu hình và kết quả.

Tham số nạp: architecture `unetplusplus_resnet34_scse`, decoder_attention_type `scse`, mean 0.449, std 0.226, threshold 0.4, horizontal_flip_tta true. Không đăng ký/thay thế mô hình đang phục vụ.

Chi tiết đối chiếu từng quy tắc, kiểm thử và giới hạn: [báo cáo thực thi](../../docs/ovarian_follicle_segmentation_implementation.md).
