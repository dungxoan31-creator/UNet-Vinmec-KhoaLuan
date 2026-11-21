# Kiểm toán và chuẩn hóa cơ sở dữ liệu

Phạm vi gồm 25 bảng ORM, schema SQLite của launcher, các nhánh migration SQLite/PostgreSQL và các luồng đọc ghi của API, frontend, fixture, seed và công cụ nghiên cứu. Schema vận hành được đọc bằng SQLite `mode=ro` và `query_only`. Đối chiếu graph với mã nguồn cho thấy graph cũ còn liệt kê `VisitModel` và các model đã giải thể. Kết luận về schema dựa trên mã nguồn và metadata SQLite hiện tại.

## 1. Đánh giá chuẩn hóa

Mức chuẩn bên dưới áp dụng cho các phụ thuộc đã xác minh qua khóa, ràng buộc và hành vi nghiệp vụ. “BCNF*” nghĩa là chưa tìm thấy phụ thuộc hàm vi phạm trong phạm vi đó. Với các bảng đạt BCNF*, kiểm toán chưa chứng minh được phụ thuộc đa trị độc lập gây vi phạm 4NF. Khóa ghép chỉ là khóa ứng viên khi không có tập con xác định duy nhất dòng. Cột có UNIQUE nhưng cho phép NULL là khóa thay thế khi có giá trị.

| Bảng | Mức hiện tại | Vi phạm hoặc ngoại lệ | Bằng chứng | Phương án | Ưu tiên |
|---|---|---|---|---|---|
| `facilities` | 1NF cho cột scalar, ngoại lệ với danh mục | `config.departments` chứa danh mục có danh tính riêng | `admin.py` hợp nhất mặc định, cấu hình riêng và khoa từ tài khoản | Tách danh mục theo cơ sở với ánh xạ ID/mã/tên | Cao |
| `patient_directory` | 2NF, ngoại lệ 3NF có điều kiện | Ngày sinh xác định năm khi có ngày. Bản cũ thiếu UNIQUE mã hồ sơ | Router hỗ trợ hồ sơ chỉ biết năm. Bản sao có 67 mã riêng biệt | Bổ sung UNIQUE. Giữ độ chính xác ngày/năm khi chuyển mô hình sau này | Cao |
| `patients` | BCNF* | Hai không gian HMAC có vai trò tương thích | `patient_identity.py`, kiểm tra phạm vi cơ sở và phiên bản | Giữ nguồn giả danh hóa riêng | Cao |
| `studies` | BCNF* | Mã và thời điểm cũ có giá trị truy vết | `visits.py`, lọc audit, gán ca, lịch sử | Dùng bảng canonical cho lượt khám | Cao |
| `visit_number_sequences` | BCNF* | Bộ đếm cấp số có vòng đời riêng | Khởi tạo từ số đã cấp, tăng trong giao dịch | Dùng cú pháp khởi tạo tương thích SQLite/PostgreSQL | Cao |
| `case_leases` | BCNF* | Bản ghi điều phối có thời hạn | Dịch vụ lease kiểm tra người giữ, tab và token | Giữ 0..1 lease trên mỗi ca | Cao |
| `images` | BCNF* | Hai chỉ mục duy nhất cùng nhóm cột trên SQLite cũ | `PRAGMA index_list`, luồng tải lại và thay ảnh | Sửa view/alias. Xem migration chỉ mục offline hiện có | Cao |
| `manual_mask_drafts` | 2NF, có phụ thuộc bắc cầu | Theo API, `image_id → study_id`. UNIQUE khai báo gồm `study_id, image_id, revision` có thành phần dư | Router kiểm tra ảnh thuộc ca trước khi đọc ghi. Ba trigger bảo vệ bản nháp | Đề xuất truy ca qua ảnh và UNIQUE `(image_id, revision)`, bảo toàn lịch sử và trigger | Cao |
| `predictions` | BCNF* | UNIQUE `(id, image_id)` là siêu khóa phục vụ FK ghép | `reviews` và `hitl_events` dùng cặp này | Giữ ràng buộc nguồn ảnh và snapshot mô hình | Cao |
| `reviews` | BCNF* với ngoại lệ có điều kiện | Prediction có thể xác định ảnh khi có giá trị; đánh giá thủ công vẫn cần ảnh riêng | FK ghép buộc cùng ảnh. PDF và xác nhận QC đọc bản đã lưu | Giữ cấu trúc để bảo toàn ràng buộc và NULL | Cao |
| `active_learning_queue` | Trước 2NF, đích BCNF* | `review_id → image_id → study_id`, sao chép cả ID dự đoán | Đối chiếu khóa và writer trong `review_service.py` | Đã chuẩn hóa qua FK tới bản duyệt | Cao |
| `review_batches` | BCNF* | JSON là phản hồi phát lại theo yêu cầu | Yêu cầu và response được đối chiếu theo idempotency | Giữ nguyên phản hồi lịch sử | Cao |
| `region_assignment_batches` | 2NF, bất thường 3NF | `review_id → image_id → study_id` | `region_clinical_service.py` xác minh chuỗi liên kết | Đề xuất suy ra phạm vi từ review; giữ replay | Cao |
| `region_caliper_events` | 1NF cho quan hệ; chưa đạt 2NF theo khóa nghiệp vụ | Các mã phạm vi và revision của lô phụ thuộc vào `assignment_request_id`, một phần khóa ghép | FK lô, truy vấn latest và kiểm tra hình học | Tách mã quan hệ khỏi dữ liệu tọa độ, hiệu chuẩn và phép đo lịch sử | Cao |
| `region_cdss_assessments` | 1NF cho quan hệ; chưa đạt 2NF theo khóa nghiệp vụ | Phụ thuộc bộ phận tương tự caliper | Đọc lịch sử theo lô, vùng và phiên bản. FK nguồn có `SET NULL` | Giữ ngữ cảnh bệnh nhân và kết quả theo thời điểm ghi | Cao |
| `hitl_sessions` | BCNF* | Metadata nguồn và vai trò của phiên là lịch sử | API gắn phiên với ca và lô duyệt | Giữ | Vừa |
| `hitl_events` | 1NF cho quan hệ, ngoại lệ 2NF | Ingest yêu cầu chủ phiên là người phát sự kiện, tạo `session_id → actor_id` với dữ liệu API sinh | Router kiểm tra chủ phiên; exporter lấy ngữ cảnh task từ dòng đầu | Giữ actor lịch sử. Chốt ngữ nghĩa task trước khi chuyển | Cao |
| `audit_logs` | BCNF* | Actor có thể là định danh lịch sử, snapshot giữ bối cảnh lúc ghi | Trigger append-only, quy trình kiểm chứng digest ký duyệt | Giữ nội dung, thêm chỉ mục truy lịch sử | Cao |
| `users` | BCNF* trên dữ liệu tài khoản | `role`, `department`, `hospital` có nguồn tương thích hoặc nhãn riêng | Khởi tạo quyền cũ, danh mục cơ sở và writer dữ liệu mẫu | Giữ quyền trong grants, xử lý danh mục trước khi thay cột | Cao |
| `user_role_grants` | BCNF* | Quan hệ nhiều–nhiều đã tách. ADMIN có ràng buộc singleton | UNIQUE cặp người/quyền và partial UNIQUE ADMIN | Giữ | Cao |
| `pending_google_identity_links` | BCNF* | Email ghi nhận ở lần yêu cầu liên kết | Hai FK vai trò khác nhau tới user, đối tượng Google duy nhất | Giữ | Vừa |
| `auth_rate_limits` | BCNF* | Một cửa sổ theo subject | PK subject, chỉ mục thời điểm bắt đầu | Giữ | Vừa |
| `notifications` | BCNF* với ngoại lệ trạng thái | `is_read` khớp sự hiện diện `read_at` trên dữ liệu hiện có | 74 dòng, không lệch cờ/thời gian. API hiện ngắt liên kết khi xóa ca hợp lệ và giữ thông báo | Giữ nội dung đã gửi và FK mặc định NO ACTION cho SQL trực tiếp | Cao |
| `ui_events` | BCNF* | Payload là một sự kiện telemetry | Case nullable, truy vấn theo loại và thời gian | Giữ | Vừa |
| `pending_file_deletions` | BCNF* | Outbox tồn tại để retry sau commit | Service enqueue và retry tệp ngoài SQL | Giữ | Cao |

Phân rã hàng đợi nối không mất mát vì `review_id` duy nhất và bắt buộc tham chiếu bản duyệt. Mỗi bản duyệt tham chiếu đúng một ảnh, mỗi ảnh thuộc một ca. ID dự đoán nullable được lấy trực tiếp từ bản duyệt. Đối chiếu trước khi bỏ cột phát hiện trường hợp không thể tái dựng chính xác. FK ghép prediction/ảnh được giữ nguyên. Với danh mục khoa, chưa tìm thấy hai tập đa trị độc lập đã bị nhân chéo. Danh mục tự nó là một tập bản ghi có thể được đưa về quan hệ chuẩn khi bảo toàn được ánh xạ của hệ thống.

## 2. Tinh gọn schema

| Đối tượng | Quyết định | Lý do và phụ thuộc | Trạng thái |
|---|---|---|---|
| `visits`, `studies` | Gộp vào `studies` | Một lượt tương ứng một ca. API tạo hoặc dùng lại ca, UI hiển thị Visit No, audit tìm cả định danh cũ | SQLite kiểm tra chỉ còn `studies`. Migration dừng nếu thấy cột `visits` ngoài schema lịch sử |
| `legacy_visit_id`, `legacy_visit_code`, thời điểm cũ | Giữ | Router tương thích và audit dùng các giá trị đã cấp. 76 ca có mã và ID cũ khác nhau, không phát hiện va chạm với Visit No của ca khác | Giữ theo hợp đồng hiện tại |
| Ba ID trên queue | Bỏ bản sao cột | Writer và truy vấn ORM chuyển sang FK review. Sample nghiên cứu vẫn được lưu | Chạy thành công trên bản sao |
| `hinh_anh` và ORM alias đường dẫn | Sửa | View và alias tham chiếu tên cũ `file_path`. View lỗi làm SQLite chặn ALTER TABLE | Đã sửa bằng `raw_path`, giữ tên view, cột đầu ra và trigger của view nếu có |
| Mã hồ sơ bệnh nhân và lịch sử audit | Sửa chỉ mục | Bù UNIQUE bị thiếu trên DB cũ và hỗ trợ tra mã, đọc lịch sử, kiểm tra biên bản ký | Chạy thành công trên bản sao |
| `users.department`, `facilities.config.departments` | Đề xuất quan hệ | Danh mục chưa lưu trong config ở 15 cơ sở của bản sao, nhưng cả 7 tài khoản có khoa. Cần giữ khác biệt giữa chưa cấu hình và danh mục rỗng, cộng quy tắc alias theo cơ sở | Chờ thiết kế chuyển dữ liệu và kiểm thử CRUD/đổi khoa |
| Phạm vi draft/region, actor của sự kiện HITL | Đề xuất chuẩn hóa | Cần phân biệt phạm vi suy được với dấu vết lịch sử. Task UI dùng một ảnh nhưng ingest xác thực từng sự kiện và exporter lấy metadata từ sự kiện đầu | Chờ chốt hợp đồng và đối soát bản ghi ngoài môi trường mặc định |
| Chỉ mục ảnh trùng | Bỏ có điều kiện | Giữ duy nhất một cơ chế thực thi UNIQUE cùng cặp cột | Có migration offline hai chiều. Chưa áp dụng |
| `patients`, `patient_directory` | Giữ riêng | Hai lớp định danh, quyền truy cập và mục đích xuất dữ liệu khác nhau | Đã xác nhận |
| Bảng cũ không còn trong schema chuẩn | Giữ dữ liệu cũ nếu có | `correction_requests`, `email_verification_challenges` và `consumed_password_reset_tokens` chỉ được dọn khi rỗng. Cả ba không xuất hiện trên bản sao | Đã kiểm tra nhánh giữ dòng cũ. Xác minh riêng trước khi nâng cấp database cũ khác |

## 3. Migration và đối chiếu dữ liệu

- Bước nâng cấp ở `backend/db/database.py` sửa view SQLite trước khi rebuild, kiểm tra queue rồi chuẩn hóa trong giao dịch, bổ sung hai chỉ mục và giữ API hiện hành. Cấp Visit No dùng `ON CONFLICT (id) DO NOTHING` và bộ đếm nguyên tử.
- Thử nghiệm dùng `Connection.backup()` từ nguồn chỉ đọc. Chạy pha DDL của startup hai lần trên bản sao, dùng cấu hình HMAC hiện hữu của launcher để kiểm tra định danh. Không khởi chạy dịch vụ hoặc xử lý file upload vận hành. Pha nâng cấp hoàn tất và các view giữ tên/cột đầu ra.
- Bản sao kiểm tra cuối có 5.206 dòng trên 25 bảng. Số dòng và hash đa tập dòng trên toàn bộ cột giữ lại khớp trước/sau. Hai dòng queue đều vượt kiểm tra mã liên kết cũ và giữ nguyên mẫu nghiên cứu. Fixture riêng kiểm tra replay migration, rollback khi phát hiện lệch và cascade khi xóa review trong DB thử nghiệm.
- `PRAGMA foreign_key_check` trả 0 lỗi và `PRAGMA integrity_check` trả `ok`. Cả 5 view đều truy vấn được. Database mặc định chỉ được mở để đọc. Bản sao thử nghiệm nằm ngoài repo.
- Trước triển khai, ngừng writer cũ và tạo backup phục hồi được. Nếu phải quay lại trước khi nhận ghi mới, khôi phục bản sao nhất quán cùng phiên bản ứng dụng cũ. Nếu đã phát sinh ghi mới, dựng ba giá trị queue cũ bằng JOIN như hướng dẫn migration, trên bản sao thử nghiệm rồi đối chiếu trước khi chuyển đổi. Chỉ mục bổ sung có thể xóa độc lập khi rollback. Giữ view đã sửa nếu schema đích rollback vẫn dùng `raw_path`.

## 4. Kiểm thử và hiệu năng

| Kiểm thử | Trạng thái | Bằng chứng |
|---|---|---|
| SQLite mới, nâng cấp cũ, khởi động đồng thời | PASS | `test_database_startup_safety.py`, `test_visit_merge.py`, `test_active_learning_queue_normalization.py` và bản sao chạy lặp |
| PK, UNIQUE, FK, rollback, CASCADE và SET NULL | PASS | Fixture migration, mã hồ sơ trùng bị từ chối, queue cascade theo review. Xóa caliper thử nghiệm chỉ bỏ liên kết nguồn và giữ snapshot đánh giá |
| CRUD, truy vấn hồ sơ, lịch sử và ký duyệt | PASS trong tập kiểm thử liên quan | Fixture API và `test_report_signoff_integration.py`, truy vấn SQL theo phạm vi cơ sở |
| Hồi quy Python toàn bộ | PASS | `.venv/Scripts/python.exe -B -m pytest -p no:cacheprovider -q --tb=short` có 2.264 bài đạt, 2 bỏ qua. Các bổ sung cuối về preflight Visit và SET NULL được chạy riêng, nhóm tập trung có 14 bài đạt |
| SQLite và các hợp đồng API liên quan | PASS | 146 bài đạt, 1 bỏ qua vì kiểm thử UI riêng. Lần chạy xác minh thông báo, phân công, dự đoán, bản duyệt và phân vùng có thêm 87 bài đạt |
| Browser intake và chống trùng ảnh | PASS | `npm run test:e2e:intake-duplicates`, 2 ảnh khác nội dung có cùng metadata được giữ, ảnh trùng bị từ chối, 0 lỗi trang |
| Browser roundtrip | FAIL sau bước lưu đánh giá | Lần chạy chẩn đoán tạo ca và lưu review đều trả `200`. Kiểm thử sau đó chờ nút lưu bật lại trong trạng thái `REVIEWED`, trong khi viewer hiện chặn sửa ở trạng thái đã khám |
| Browser quy trình thủ công | PASS | `npm run test:e2e:manual-workflow` dùng fixture phù hợp với form hiện tại và cấu hình thiếu manifest mô hình. Đã kiểm tra tạo hồ sơ, lưu ca với hai ảnh, vẽ tay, gửi lại sau khi mất mạng, đọc review đã lưu, in và mở ca ở chế độ chỉ đọc |
| Kế hoạch truy vấn trên dữ liệu sao | PASS | Ký duyệt và lịch sử chuyển từ `SCAN audit_logs` và sắp xếp tạm sang `SEARCH` qua `ix_audit_logs_entity_history`. Tra mã chuyển từ `SCAN patient_directory` sang `SEARCH` qua index duy nhất |
| Cú pháp và kiểm thử frontend tập trung | PASS | `npm run syntax-check` kiểm tra 64 module. Nhóm Node về intake, Visit và in báo cáo có 35 bài đạt |
| PostgreSQL thật | BLOCKED | Không có máy chủ PostgreSQL thử nghiệm được cấu hình. Kiểm tra script chuyển và cú pháp chung chưa thay thế rehearsal trên PostgreSQL |

## 5. Schema đích và quan hệ

Các khóa và chỉ mục dưới đây mô tả schema sau nâng cấp. PK mặc định là `id` trừ khi ghi khác. FK mặc định là NO ACTION trừ khi ghi cách xử lý khác. Tên chính xác của CHECK, FK và index có trong ORM và schema SQL. `UQ` biểu thị UNIQUE; khóa thay thế nullable áp dụng khi có giá trị.

| Bảng | Số dòng trước → sau | Mục đích, PK, FK, UQ và chỉ mục |
|---|---:|---|
| `facilities` | 15 → 15 | Cơ sở. UQ/index `facility_code` |
| `patient_directory` | 67 → 67 | Hồ sơ nhận diện. FK cơ sở và người tiếp nhận; UQ/index `patient_code`, index cơ sở |
| `patients` | 65 → 65 | Định danh giả danh hóa. FK cơ sở, UQ PID và HMAC có giá trị, index phạm vi HMAC cũ/mới |
| `studies` | 77 → 77 | Ca/lượt canonical. FK cơ sở, người phụ trách và hai loại định danh bệnh nhân. UQ Visit No, mã cũ và khóa idempotency. Index danh sách theo cơ sở, trạng thái, ngày tạo và phân công |
| `visit_number_sequences` | 1 → 1 | PK singleton `id=1`, CHECK phạm vi bộ đếm |
| `case_leases` | 0 → 0 | PK/FK ca và FK người giữ CASCADE. UQ token hash, index hết hạn |
| `images` | 137 → 137 | FK ca và ảnh bị thay. UQ nội dung theo ca, khóa retry upload, index ảnh bị thay |
| `manual_mask_drafts` | 0 → 0 | FK ca, ảnh, người thao tác. UQ request và bộ ca/ảnh/revision. Trigger append-only |
| `predictions` | 134 → 134 | FK ảnh. UQ cặp ID/ảnh làm đích FK, UQ idempotency, index ảnh/thời điểm |
| `reviews` | 127 → 127 | FK ảnh và người xác nhận QC; FK ghép prediction/ảnh. Index ảnh/thời điểm |
| `active_learning_queue` | 2 → 2 | PK/FK `review_id` CASCADE. Sample, thời điểm tạo |
| `review_batches` | 2 → 2 | FK ca, UQ/index request, phản hồi theo yêu cầu |
| `region_assignment_batches` | 0 → 0 | PK `request_id`. FK ca, ảnh, review CASCADE. Index ca, ảnh |
| `region_caliper_events` | 0 → 0 | PK `request_id`. FK lô, ca, ảnh, review CASCADE. UQ lô/vùng/nhãn/revision và index đọc bản gần nhất |
| `region_cdss_assessments` | 0 → 0 | PK `request_id`. FK lô, ca, ảnh, review CASCADE; FK caliper SET NULL. UQ lô/vùng/revision và index lịch sử vùng |
| `hitl_sessions` | 11 → 11 | FK ca và lô review, index ca |
| `hitl_events` | 110 → 110 | FK phiên, ảnh và FK ghép prediction/ảnh. UQ/index event ID, UQ phiên/task/seq, index phiên/task riêng |
| `audit_logs` | 4368 → 4368 | Bản ghi bất biến, index thực thể/ID/thời điểm/ID audit |
| `users` | 7 → 7 | FK cơ sở; UQ username, email chuẩn hóa, Google subject. Index cơ sở, khoa, vai trò, kích hoạt, ngày tạo và họ tên |
| `user_role_grants` | 8 → 8 | FK user CASCADE, UQ user/quyền và partial UQ ADMIN, index user |
| `pending_google_identity_links` | 0 → 0 | FK người yêu cầu CASCADE; FK người duyệt. UQ Google subject, index người yêu cầu |
| `auth_rate_limits` | 1 → 1 | PK `subject_key`, index thời điểm cửa sổ |
| `notifications` | 74 → 74 | FK người nhận, cơ sở, ca. UQ khóa chống trùng, index người nhận. ORM khai báo thêm index created_at cho DB mới |
| `ui_events` | 0 → 0 | FK ca nullable. Index ca, actor, loại, thời điểm và độ trễ |
| `pending_file_deletions` | 0 → 0 | Công việc xóa tệp đã xác nhận, index đường dẫn tương đối |

Một cơ sở có nhiều tài khoản, hồ sơ và ca. Một ca có nhiều ảnh, nhiều lô review, nhiều phiên HITL và tối đa một lease. Một ảnh có nhiều dự đoán, bản duyệt và bản nháp. Mỗi bản duyệt tham chiếu tối đa một dự đoán và có tối đa một dòng hàng đợi. Một lô gán vùng có nhiều phiên bản phép đo và đánh giá vùng. Trình tự sự kiện HITL được lưu bằng khóa `session_id, task_id, seq`; thứ tự vật lý không tham gia nghiệp vụ.

**Còn chờ phê duyệt trước khi triển khai vận hành.** Chuyển danh mục khoa, bỏ các cột lịch sử hoặc cột phạm vi draft/region và dọn chỉ mục ảnh dạng offline. Có 54 phân công demo mà cơ sở hiện tại của bác sĩ khác cơ sở của ca. Ca/cơ sở thực tế và lịch sử đổi nơi làm việc cần quy tắc riêng trước khi áp FK ghép. Không chạy các bước đó trên DB vận hành.

Nguồn đối chiếu trong repo gồm [ORM và migration](../backend/db/database.py), [DDL tiếng Việt](../backend/db/schema_tieng_viet.sql), [SQL theo cơ sở](../database_queries.sql), [migration Visit](migrations/2026-11-18-merge-visits-into-studies.md), [migration queue](migrations/2026-11-19-normalize-active-learning-queue.md), router `visits`, `cases`, `admin`, `patient_directory`, `hitl`, service `review_service`, `region_clinical_service`, `patient_identity`, `user_roles`, các module frontend `intake`, `viewer`, `review`, `approval`, `report` và các script seed, thống kê, chuyển hệ quản trị và xuất nghiên cứu.
