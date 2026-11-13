# Quy tắc dự án

`AGENTS.md` là nguồn quy tắc chung. Các file chỉ dẫn riêng cho công cụ trỏ về đây; chỉ đọc tài liệu chi tiết khi nhiệm vụ cần.

## An toàn lâm sàng và dữ liệu

- Chỉ có hai vai trò `DOCTOR` và `ADMIN`; không tạo luồng `TECHNICIAN`.
- Đây là workstation nghiên cứu RUO. Giữ `POST /api/generate-report` ở HTTP 501 cho đến khi quy trình chuyên môn được xác thực và phê duyệt; không trình bày kết quả nghiên cứu như chẩn đoán đã xác nhận. Giữ chặn hiện hành cho research export.
- Giữ quy trình Human-in-the-Loop: bác sĩ xem xét và xác nhận kết quả AI.
- Tuân thủ O-RADS US v2022, IOTA Simple Rules/ADNEX và ISUOG lexicon hiện có. Không đồng nhất bất thường với ác tính; nang noãn dưới 30 mm là sinh lý theo quy tắc dự án.
- Không bịa patient ID. Định danh nguồn không bắt buộc; chỉ dùng HMAC-SHA256 với `APP_PATIENT_PID_HMAC_SECRET` cho định danh thật được phép. Không diễn giải image-level metrics thành độc lập theo bệnh nhân hay bằng chứng lâm sàng.
- Không xóa hoặc di chuyển cơ sở dữ liệu, ảnh, mask, nhãn, model, audit/provenance hay bằng chứng thẩm định nếu chưa xác minh chắc chắn.

## AI và dữ liệu huấn luyện

- Giữ baseline U-Net++ ResNet34 scSE, Letterbox 512×512, Combo Loss Dice+BCE và hợp đồng model đang cấu hình. Không tự thay checkpoint/model chưa được kiểm định.
- Dùng image-level split, khử trùng lặp SHA-256; ghi rõ patient-level independence chưa được xác minh.
- [Quy tắc ánh xạ dataset](dataset_mapping_ai_training.md) là nguồn chuẩn: `resolve_dataset_path`, đọc ảnh Unicode an toàn, chỉ ưu tiên `*_binary.PNG` sau xác minh SHA-256 tương đương, mask `{0,1}`, cấm `VerticalFlip` và biến dạng hình học.
- SQLite dùng WAL và `busy_timeout=10000`; không xóa DB hoặc thực hiện migration phá hủy. Môi trường chạy chuẩn là Windows localhost, không Docker.

## Thực hiện thay đổi

- Trước khi sửa, kiểm tra mã, cấu hình và call sites liên quan. Với lỗi, tái hiện và tìm nguyên nhân gốc; với thay đổi lớn, theo pipeline harness `plan → cook → test → ship`.
- Chạy kiểm tra phù hợp với phạm vi thay đổi; chỉ báo PASS khi đã chạy và quan sát kết quả. Không chạy formatter tự sửa toàn repo nếu không cần.
- Không quét toàn bộ Markdown khi khởi động. Dùng Graphify/search để định vị, rồi chỉ đọc tài liệu nguồn chuẩn và các rule liên quan trực tiếp. Không tạo bản sao tài liệu khi có thể sửa nguồn chuẩn.

<!-- >>> harness instructions (generated; edits between markers are overwritten on reinstall) >>> -->

# SDLC Harness Pipeline (Human-in-the-Loop)

The repository is governed by the SDLC Harness pipeline (`plan` -> `cook` -> `test` -> `ship`).
- Follow the pipeline discipline for every significant code modification.
- Skill runbooks live under `.agents/skills/` (e.g. `plan`, `cook`, `test`, `ship`, `code-review`).
- Standards and rules live under `.agents/rules/` (`dev-rules.md`, `code-standards.md`, `system-architecture.md`).
- Lifecycle hooks and safety gates are registered in `.agents/hooks.json`.

<!-- <<< harness instructions <<< -->

## Graphify

- Với câu hỏi về codebase, nếu có `graphify-out/graph.json`, chạy `graphify query` trước khi search/đọc source; dùng `path` hoặc `explain` để lần quan hệ.
- Ưu tiên `graphify-out/wiki/index.md` cho điều hướng rộng. Chỉ mở source và tài liệu ở phạm vi graph/search đã xác định; không đọc cả kho Markdown.
- Sau khi sửa code, chạy `graphify update .`. Graph JSON được ghi lại toàn bộ nên diff lớn tự nó không phải lỗi.
