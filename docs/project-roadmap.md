# Lộ trình dự án

**Trạng thái:** Lộ trình kỹ thuật đề xuất theo các khoảng cách đã đối chiếu giữa source và `SYSTEM_SPECIFICATION.md`. Đặc tả đang BLOCKED FOR SIGN-OFF; lộ trình không thay cho phê duyệt kỹ thuật hoặc lâm sàng.

| Thứ tự | Hướng xử lý | Kết quả cần chứng minh | Ràng buộc |
|---|---|---|---|
| 1 | Quyền actor và cách ly cơ sở ở server | Chỉ `DOCTOR`/`ADMIN` được cấp quyền theo đặc tả; tenant check fail-closed và có test âm. | Chưa tự ánh xạ tài khoản role cũ hoặc gán facility cho bản ghi cũ. |
| 2 | Patient identity | Thiếu source ID vẫn hỗ trợ workflow mà không tạo patient identifier giả; HMAC chỉ với source ID hợp lệ/được phép. | Không rewrite dữ liệu `SYN-*` hiện hữu khi chưa có migration/rollback policy. |
| 3 | Giao diện hai role | Điều hướng và thao tác client phản ánh hai role mục tiêu; mọi quyền vẫn được backend kiểm soát. | Không coi ẩn nút UI là authorization. |
| 4 | Vòng đời ảnh và re-upload | Trạng thái chất lượng, thay ảnh và lịch sử được quản lý tường minh; file/DB lifecycle có kiểm chứng. | Chưa tự quyết định schema/lifecycle chưa chốt; report/export vẫn fail-closed. |
| 5 | Lease, revision và tính nguyên tử | Mọi clinical write kiểm tra actor/lease/revision trong transaction; stale-write và lỗi giữa chừng được kiểm thử. | Cần chốt TTL, recovery và transaction scope theo ISS-002. |
| 6 | Đo lường per-axis | Giữ đúng spacing/transform từng trục và provenance; mm chỉ hiện khi hiệu chuẩn hợp lệ. | Cần thống nhất DICOM region/manual calibration policy và xác nhận lâm sàng. |

## Công việc nền tảng giữ nguyên

- Duy trì preprocessing Letterbox 512×512, Combo Loss Dice+BCE và HITL.
- Duy trì split ở cấp ảnh với SHA-256 dedup; patient-level independence vẫn ghi rõ chưa xác minh.
- Giữ CDSS ở phạm vi nghiên cứu. Không đổi cách xử lý exact 30 mm, không tự suy luận lành tính/ác tính từ mask hoặc bóng cản khi chưa có phê duyệt chuyên môn.
- Không bật xuất báo cáo lâm sàng hay research ZIP. Tiếp tục trả HTTP 501 đến khi có phê duyệt, consent và de-identification được xác minh từ hồ sơ tin cậy.

## Điều kiện trước khi mở rộng phạm vi

- Chủ dự án phê duyệt chính sách migration cho account role cũ, patient rows và facility nullable.
- Chủ nghiệp vụ chốt Visit code/idempotency và lease/CAS recovery.
- Bác sĩ/chủ thể chuyên môn phê duyệt versioned O-RADS/IOTA rules, chính sách chính xác 30 mm và hiệu chuẩn đo.
- An toàn dữ liệu xác nhận quy trình PHI/DICOM, audit, backup/restore và research export.
