# Thực thi SPEC-MED-FOLLICLE-SEG-01 — 15/11/2026

Tài liệu đối chiếu: [ovarian_follicle_segmentation_rules.md](ovarian_follicle_segmentation_rules.md).

**Cập nhật tích hợp runtime:** API gói mask, nút tải trên viewer và đánh giá số nang đã được nối vào code và kiểm tra qua trình duyệt. Xem [báo cáo tích hợp runtime](follicle_runtime_integration.md), gồm 139 kiểm thử Python, 9 kiểm thử JavaScript và một lượt E2E thực tế bằng dữ liệu tổng hợp. Các giới hạn dưới đây về một ca huấn luyện, QC chính thức và đánh giá giải phẫu vẫn áp dụng.

## Thay đổi đã thực hiện

1. `ai_training/finetune_follicle_case.py` là lệnh fine-tune nghiên cứu một ca, dùng U-Net++ ResNet34 **scSE**, nạp strict checkpoint từ snapshot đã xác minh SHA-256. Mask nguồn phải là uint8 một kênh, đúng kích thước ảnh và chỉ có 0/255. Xác nhận người dùng phải gắn với hash của đúng ảnh/mask. Không lấy ngưỡng cường độ ảnh siêu âm để sinh nhãn.
2. Số vùng tham chiếu được tính từ mask. Không có điều kiện buộc kết quả bằng 12; số 12 xuất hiện trong báo cáo vì mask ca này có 12 vùng. Chọn checkpoint chỉ theo Dice trên ảnh huấn luyện, không chọn theo số nang. Không chia các ảnh biến đổi của một ca thành train/test giả.
3. `backend/services/morphology_extractor.py` có tùy chọn `return_instance_labels=True`: xuất label uint16 với ID trùng `items`, sau lọc diện tích và sắp xếp không gian. Mặc định không đưa NumPy array vào response JSON. Đồng thời sửa thứ tự danh sách đường kính để khớp thứ tự `items`.
4. `backend/services/follicle_artifacts.py` xuất song song `*_mask.png` 0/255, `*_instance.png` uint16, `*_items.json` và `*_overlay.png` alpha 0.4 ở tọa độ ảnh nguồn. Giữ `region_semantics=UNCONFIRMED`; khi chưa hiệu chuẩn, các trường mm và count_in_range là null. Cờ `AMBIGUOUS_STRUCTURE` chỉ đến từ đầu vào rà soát rõ ràng; không suy ra O-RADS từ mức xám/entropy.
5. API có kiểu `FollicleItemResponse`/`FollicleAnalysisResponse`. Giao diện phân biệt kết quả trống, lỗi, chưa có dữ liệu và số đếm thật bằng 0. Số AI được ghi là chưa có xác nhận bác sĩ.
6. Endpoint xác nhận ground truth chính thức yêu cầu body có `overlay_qc_confirmed: true`, alpha 0.4 và tọa độ nguồn. Viewer hiển thị mask đã lưu trên ảnh, yêu cầu xác nhận QC, rồi kiểm tra ảnh/mask/revision chưa đổi trong lúc hộp thoại mở. Server ghi QC kèm tài khoản bác sĩ, thời gian và hash mask vào review và audit trong giao dịch xác nhận. Mask phiên bản mới vẫn phải xác nhận lại.

## Kết quả chạy bổ sung

Thư mục: `checkpoints/follicle_rules_scse_20261115/`.

| Chỉ số trên ảnh huấn luyện | scSE khởi tạo | Sau fine-tune |
|---|---:|---:|
| Dice | 0.484684 | 0.970475 |
| IoU | 0.319857 | 0.942643 |
| Số vùng đếm từ dự đoán | 4 | 12 |

Khởi tạo từ checkpoint scSE có hash `85a16955b960d695063b8c9ecc3590c5c4754e4761b6193030d71884abb2979c`. Nguồn này từng học full-cohort, chỉ dùng làm khởi tạo; không dùng các số liệu quá khứ để tuyên bố kiểm định độc lập.

Chạy 180 bước; checkpoint tốt nhất tại bước 140, hash `894c7ad23666f00d49ed2ea51bd6794c6f47a3da6e1a87b01dd54712352cd6d4`. Nạp lại bằng một InferenceEngine mới vẫn tạo cùng mask, số đếm và Dice. Đã kiểm tra uint8/uint16, kích thước nguồn, diện tích/tâm của từng ID khớp JSON. Xem `independent_reload_verification.json`.

Đây là **TRAINING_IMAGE_ONLY**, một ca, chưa có val/test độc lập. Không thay `evaluation/selected_model.json`, không nhập mask vào splits chính thức, không thay bộ phân loại bệnh lý. Checkpoint non-scSE từ lượt trước được giữ làm lịch sử; lệnh fine-tune bổ sung này thay thế luồng thực nghiệm cũ.

## Đối chiếu từng quy tắc và giới hạn thực tế

| Quy tắc | Cơ chế / trạng thái |
|---|---|
| R01 ROI | Nhãn bác sĩ là nguồn tham chiếu cho ca này. Chưa có bộ nhận diện giải phẫu chứng minh loại trừ mạch/bàng quang/ruột trên mọi ca mới; đầu ra còn yêu cầu bác sĩ rà soát ROI. |
| R02 nhận diện nang | Học từ nhãn được người dùng báo đã xác nhận. Chưa có bộ kiểm định tự động tăng âm thành sau hay xác thực giải phẫu riêng. |
| R03 pixel | Đã cưỡng chế 0/255 ở PNG nguồn của runner và mọi semantic export; tensor nhãn về 0/1. |
| R04 lòng nang | Phụ thuộc nội dung nhãn và kiểm tra lớp phủ; không tự chứng nhận mask mô hình luôn loại thành nang. |
| R05 độc lập | Instance uint16 xuất từ chính label watershed, ID và geometry khớp JSON. |
| R06 tiếp xúc | Tái dùng marker watershed với saddle-depth 2 px; không bổ sung quy tắc cắt đôi theo số lượng kỳ vọng. Bằng chứng vách mô vẫn cần người đọc ảnh. |
| R07 nang nhỏ | Không thêm morphology làm mất nang; kiểm thử vùng 13 px vẫn giữ với ngưỡng loại nhiễu cấu hình 12 px. Không thể xác nhận kích thước 2–4 mm nếu chưa hiệu chuẩn. |
| R08 hình thái | Không ép tròn/ellipse hoặc sửa mask bằng đường tròn hiển thị; semantic export giữ nguyên hình học đầu vào. |
| R09 nhiễu/vật cản | Không tự inpaint/xóa caliper hoặc đốm bằng quy tắc chưa xác thực. Guard hiện có tiếp tục từ chối tự xóa caliper. Chưa có bằng chứng loại trừ triệt để mọi bóng cản/chữ burn-in trên ca mới. |
| R10 nghi ngờ | Có cờ AMBIGUOUS_STRUCTURE từ rà soát rõ ràng; không có chẩn đoán tự động nang xuất huyết/O-RADS 3+ mới. |
| R11 tọa độ | Mask nguồn trùng kích thước ảnh; nearest-neighbor cho mask, unpad bằng transform thực. Giữ đăng ký tọa độ không đồng nghĩa khôi phục được mọi chi tiết bị mất khi downsample 512. |
| R12 QC | Đã bắt buộc QC trước **xác nhận ground truth chính thức** và gắn với hash phiên bản. Việc lưu bản nghiên cứu/draft trước đó chưa bị chặn bởi QC; chưa phải cơ chế bắt buộc QC trước mọi lần ghi DB như cách hiểu rộng nhất của R12. |

Lời người dùng báo bác sĩ xác nhận được lưu làm nguồn gốc của thực nghiệm, không tạo tài khoản bác sĩ giả hoặc giả chữ ký. Nhập vào dữ liệu huấn luyện chính thức vẫn phải qua cơ chế xác nhận DOCTOR đã đăng nhập trong hệ thống.

## Kiểm tra đã chạy

- 109 kiểm thử Python liên quan đạt: artifact/mask, runner, schema, watershed, đo nguồn, ground truth, lưu review và parity suy luận.
- 9 kiểm thử Node liên quan hiển thị số nang, snapshot QC và overlay đạt.
- Ruff và Pyright trên các file Python thay đổi: không lỗi; JavaScript kiểm tra cú pháp đạt.
- Chưa thực hiện kiểm tra giao diện đầu-cuối bằng trình duyệt cho hộp thoại QC mới.

## Chạy lại một ca mới

```powershell
.\.venv\Scripts\python.exe -m ai_training.finetune_follicle_case --image PATH_IMAGE --mask PATH_BINARY_MASK --confirmation PATH_HASH_BOUND_CONFIRMATION_JSON --output checkpoints/NEW_UNIQUE_EXPERIMENT --steps 180
```

Không ghi đè thư mục thí nghiệm đã có. File xác nhận phải chứa trạng thái `CLINICIAN_CONFIRMED_AS_REPORTED_BY_USER` và đúng `image_sha256`/`mask_sha256`. Đây là điều kiện nguồn gốc của thực nghiệm một ca, không thay thế quyền DOCTOR đối với dữ liệu chính thức.
