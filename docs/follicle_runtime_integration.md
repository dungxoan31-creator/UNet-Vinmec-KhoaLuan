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

## Kiểm thử đếm từng nang

Trình xem tạm ẩn số đếm, bảng chi tiết và lớp đánh số do AI tạo khi chưa có xác nhận từng nang. Mask tổn thương vẫn mở để rà soát. Gói mask giữ số vùng ứng viên phục vụ nghiên cứu. Các điểm ảnh của nhóm `normal_ovary` được lưu để đối chiếu mô hình, còn giao diện và gợi ý đánh giá trả trạng thái chưa đủ cơ sở phân loại khi mô hình chọn nhóm này.

Chạy đối chiếu kỹ thuật bằng các nhãn instance có sẵn. Chương trình dùng checkpoint mặc định đã kiểm tra SHA-256 và chỉ in kết quả ra terminal.

```powershell
.venv/Scripts/python.exe -B -m scripts.evaluate_follicle_instances ai_training/datasets/pcos_follicle_segmentation_20261118/splits/test.csv
```

Mỗi dòng đầu vào có một ảnh và mask instance cùng tọa độ nguồn, trong đó mỗi nang có một ID dương riêng và nền có ID 0. `follicle_count` phải bằng số ID dương. Đo MAE số đếm và số ảnh đếm thiếu/thừa. Tính precision và recall bằng đối sánh một-một tại IoU ≥ 0,5. Dice và IoU của mask phân đoạn được tính riêng.

Để tạo bộ tham chiếu lâm sàng, cần người gán nhãn đã được kiểm định vẽ từng nang và bác sĩ rà soát các vùng nghi ngờ hoặc dính nhau. Chỉ ghi số 0 khi đã xác nhận không có nang trong vùng cần đánh giá. Ghi bên buồng trứng và mã bệnh nhân đã khử định danh, rồi chia tập theo bệnh nhân trước khi đánh giá. Bốn ảnh `img_0_9988`, `img_0_8809`, `img_0_8610` và `img4` vẫn chờ nhãn từng nang và chưa có trong tập có thể chấm điểm.

## Rà soát từng nang và đối chiếu nguồn lỗi

Trong trình xem, mở **Chi tiết & đánh giá nâng cao → Đếm nang noãn**, chọn **Đánh dấu nang** và đặt hai đầu đường kính trên ảnh. Dùng **Đặt lại** hoặc **Xóa** để chỉnh từng dấu. Chọn xác nhận danh sách rồi hoàn tất rà soát. Các dấu ở tọa độ ảnh nguồn, ảnh và bên buồng trứng lấy từ bản rà soát hiện hành. Đường kính vật lý dùng hiệu chuẩn tại thời điểm lưu. Chỉnh danh sách sẽ bỏ xác nhận cho đến lần lưu tiếp theo.

Mỗi lần lưu tạo phiên bản rà soát theo cơ chế lease, revision và khóa thử lại hiện có. Dấu đường kính phục vụ bác sĩ ghi nhận nang trên một lát cắt. Để huấn luyện hoặc chấm IoU từng nang, vẫn cần đường biên hoặc mask instance đầy đủ.

Thêm `--contact-sheet artifacts/follicle_instance_comparison.png` vào lệnh đánh giá để tạo ảnh đối chiếu 23 hàng. Từ trái sang phải là ảnh nguồn, nhãn từng nang, mask mô hình và vùng sau watershed. Chỉ số đối chứng chạy cùng thuật toán trên mask tham chiếu. Chỉ số gộp đếm các nang có ít nhất nửa diện tích nằm trong cùng một vùng dự đoán với nang khác.

| Trên 23 ảnh có nhãn (208 nang) | Precision / recall từng nang | MAE số đếm | Dice / IoU mask |
|---|---:|---:|---:|
| Checkpoint hiện tại | 9,52% / 2,88% | 6,48 | 0,420 / 0,290 |
| Checkpoint chuyên phân đoạn nang, chỉ chạy ngoại tuyến | 90,78% / 94,71% | 0,83 | 0,902 / 0,827 |

Mask hiện tại không chạm vào 49 nang và bao phủ dưới một nửa diện tích của 65 nang, bao gồm 49 nang đó. Sau watershed, 128 nang cùng nằm trong vùng dự đoán gộp theo tiêu chí trên. Đối chứng với mask tham chiếu khớp 208/208. Tập test được chia theo ảnh nguồn và có 0/23 ảnh ghi được mã bệnh nhân. Các chỉ số chưa đáp ứng yêu cầu đánh giá độc lập theo bệnh nhân.
