# Tích hợp luồng mask nang vào ứng dụng — 15/11/2026

## Đã tích hợp vào code chạy thực tế

- Giao diện bác sĩ có **Thao tác khác → Tải gói mask đã lưu**. Dùng bản review đã lưu nếu có, nếu chưa có thì dùng prediction AI đã lưu; URL luôn chỉ rõ review_id/prediction_id của phiên bản đó. Chặn tải khi còn thay đổi chưa lưu; hủy tải nếu ảnh, ca, phiên bản hoặc trạng thái chỉnh sửa thay đổi trong khi chờ.
- `GET /api/images/{image_id}/follicles.zip` dùng chung cơ chế chọn phiên bản, kiểm quyền bác sĩ/cơ sở/ca và khôi phục tọa độ với endpoint mask PNG hiện có.
- Gói gồm đúng ba file: semantic mask uint8 0/255, instance mask uint16 và JSON. ID instance khớp tâm, diện tích và bbox trong JSON; JSON ghi đúng phiên bản nguồn, hiệu chuẩn và trạng thái UNCONFIRMED. Phản hồi no-store; không ghi ảnh hoặc ZIP lâm sàng ra thư mục artifact.
- Ảnh siêu âm gốc và lớp phủ có ảnh nguồn không được đưa vào gói tải này. Cổng xuất nghiên cứu hiện có vẫn áp dụng; lớp phủ QC tiếp tục được xem trong viewer. Công cụ huấn luyện cục bộ vẫn có thể xuất overlay như trước.
- Bộ dựng artifact trong RAM và bộ xuất file dùng cùng một hàm, tránh khác cách tách vùng giữa CLI huấn luyện và API.
- Giao diện ghi rõ **vùng ứng viên** khi chưa xác nhận là nang. Kết quả thiếu/lỗi không thành 0; mask rỗng không dẫn tới kết luận “không có nang”.
- Cổng xác nhận ground truth có QC alpha 0.4, ràng buộc phiên bản mask, tài khoản bác sĩ và audit hash đã tích hợp ở lượt trước.
- `scripts/run_independent_validation.py` chỉ tính MAE số nang khi có `physician_follicle_count` hợp lệ; báo số mẫu và tỷ lệ bao phủ tham chiếu. Chênh lệch số vùng trên mask tổn thương được tách thành proxy chưa xác nhận. Không tính detection F1 từ hai tổng số đếm bằng phép min(counts), vì không có đối sánh từng nang.

## Kiểm chứng tích hợp

- **139 kiểm thử Python đạt**, bao gồm artifact, API bundle, PNG cũ, kiểm quyền ca/cơ sở, hiệu chuẩn, schema, watershed, xác nhận ground truth, lưu review, parity suy luận và tính đúng bằng chứng đánh giá.
- **9 kiểm thử JavaScript đạt**, bao gồm URL phiên bản bất biến, số đếm lỗi/thiếu dữ liệu, QC snapshot và giữ nguyên cổng xuất nghiên cứu.
- Ruff, Pyright trên các file Python thay đổi và kiểm tra cú pháp JS đều đạt.
- `node tests/follicle_bundle_e2e.cjs`: trình duyệt thật, server HTTP/SQLite tách biệt, dữ liệu tổng hợp, mô hình hiện hành chạy thật, đăng nhập bằng fixture của dự án và tải ZIP từ nút viewer đều PASS. Không có lỗi JavaScript; ZIP chỉ có đúng semantic/instance/JSON, no-store và đúng prediction_id.
- Kết quả E2E: `artifacts/follicle_runtime_integration_20261115/browser_report.json`; ảnh chụp UI: `viewer.png` cùng thư mục. Đây là kiểm tra đường đi phần mềm trên ảnh tổng hợp, không phải kiểm định độ chính xác lâm sàng.

Chạy lại:

```powershell
node tests/follicle_bundle_e2e.cjs
```

## Vì sao chưa đổi checkpoint mặc định sang bản fine-tune một ca

Checkpoint `checkpoints/follicle_rules_scse_20261115/best_training_fit.pth` đã được nạp và kiểm tra bằng InferenceEngine hiện có; nó đạt Dice 0.970475 và 12 vùng trên đúng ảnh đã học. Đây vẫn là ứng viên nghiên cứu một ca, không đủ bằng chứng để thay mô hình chung cho đa số ca.

Kiểm tra dữ liệu cục bộ chỉ chứng minh một cặp ảnh–mask lòng từng nang đã được người dùng báo bác sĩ xác nhận. Manifest VINMEC có 1.469 mẫu nhưng khai báo **Unspecified Lesion Mask**; tên lớp ảnh như normal_ovary không chứng minh mask đó là từng lòng nang. Các tập chia hiện có cũng chưa xác minh độc lập theo bệnh nhân. Không trộn những mask khác mục tiêu để giả tăng số ca huấn luyện nang.

`evaluation/selected_model.json` và checkpoint phục vụ hiện tại được giữ nguyên. Không ghi nhận một mức “đúng với đa số ca” chưa được đo. Muốn chọn checkpoint mới cho phạm vi đó cần thêm mask từng nang đã rà soát, quản lý nhóm ảnh theo bệnh nhân, chọn trên validation và đánh giá riêng bằng cả chất lượng mask, đếm thiếu/thừa và đối sánh từng nang.

Đối chiếu chi tiết các quy tắc và phần vẫn cần rà soát giải phẫu/QC: [báo cáo thực thi](ovarian_follicle_segmentation_implementation.md).
