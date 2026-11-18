# Tích hợp kho mô hình nghiên cứu

Phạm vi được duyệt ngày 2026-11-14: giữ mô hình U-Net++ hiện hành và luồng Human-in-the-Loop; hoàn thiện registry và pipeline kiểm chứng nnU-Net. Người dùng xác nhận các mô hình bổ sung là nghiên cứu mở rộng, không thay mô hình chính hoặc ảnh hưởng tiến độ bảo vệ.

## Trạng thái thực tế

| Mô hình | Nguồn tham chiếu | Tình trạng tích hợp |
|---|---|---|
| U-Net++ | `evaluation/selected_model.json` | Giữ nguyên cấu hình và checkpoint hiện có; trạng thái phục vụ do cổng hiện hành quyết định. |
| S4M | [CAMMA-public/S4M](https://github.com/CAMMA-public/S4M) | Người dùng xác nhận đây là **4-points to Segment Anything**; đã sửa mô tả placeholder gán nhầm. Chưa có loader/checkpoint native trong server. |
| UltraSAM | [CAMMA-public/UltraSam](https://github.com/CAMMA-public/UltraSam) | Nguồn gốc có pipeline prompt và stack OpenMMLab riêng. Chưa tích hợp native vào server này. |
| DS²Net | [Vinmec DS²Net](https://github.com/cv516Buaa/MMOTU_DS2Net) | Nguồn tham chiếu Vinmec DS²Net cần đối chiếu với nhãn kiến trúc placeholder trong dự án; chưa xác nhận checkpoint tương thích. |
| SovaSeg | [SonBH0410/SOTS](https://github.com/SonBH0410/SOTS) | Nguồn ứng viên cho kiến trúc chuyên biệt; chưa xác nhận mapping chính xác tới adapter và checkpoint. |
| TinyUSFM | [MacDunno/TinyUSFM](https://github.com/MacDunno/TinyUSFM) | Có mã upstream và hướng dẫn trọng số pretrained; chưa có checkpoint segmentation tương thích được xác minh trong server. Prototype không chứng minh đã tích hợp model gốc. |
| CSA-SegNet | [phamthiloanhd/CSA-SegNet](https://github.com/phamthiloanhd/CSA-SegNet) | Người dùng xác nhận nguồn; chưa có loader/checkpoint native trong server. |
| MedSAM | [bowang-lab/MedSAM](https://github.com/bowang-lab/MedSAM) | Upstream có inference bằng bounding box. Chưa cài `segment_anything` hoặc xác minh checkpoint cho server. Prototype cục bộ không thay thế trọng số MedSAM gốc. |
| MedNeXt | [MIC-DKFZ/MedNeXt](https://github.com/MIC-DKFZ/MedNeXt) | Upstream mô tả mạng y khoa 3D; prototype 2D trong dự án chưa đủ để coi là native model đã thẩm định. |
| nnU-Net | [MIC-DKFZ/nnUNet](https://github.com/MIC-DKFZ/nnUNet) | Có checkpoint cục bộ và pipeline kỹ thuật độc lập, kiểm SHA-256 checkpoint + plans, nạp strict, chuẩn hóa Z-score; chặn phục vụ lâm sàng. |

Không tải thêm trọng số hoặc thay đổi thư viện của môi trường chung trong đợt này. Giấy phép từng artifact, phiên bản source, dữ liệu fine-tune và bằng chứng đánh giá phải được xác minh trước khi triển khai các mô hình còn lại.

## Registry và API

Giữ nguyên model IDs và các trường cũ. `GET /api/admin/models` bổ sung:

- `integration_status`: `METADATA_ONLY`, `NATIVE_NOT_IMPLEMENTED`, `NOT_LOADED`, `LOADED_RESEARCH`, `LOADED_SERVING`.
- `native_loader_available`, `research_only`, `serving_eligible`, `integration_reason`.
- `adapter_version` tách biệt với `model_version` của checkpoint, nếu có.

Giao diện admin hiển thị trạng thái mới và giải thích giới hạn. Tên/phiên bản adapter không được coi là phiên bản chính thức của tác giả upstream. Đăng ký metadata vẫn không nạp hoặc kích hoạt mô hình.

`SoDangKyMoHinh.predict()` và route `/api/predict/{image_id}` từ chối mô hình `research_only`, kể cả khi native weights đã được nạp. Việc kiểm tra lựa chọn mô hình được thực hiện trước nhánh replay để tránh trả kết quả primary cũ khi yêu cầu một mô hình nghiên cứu. HTTP 503 cho model không đủ điều kiện, 422 cho mã không tồn tại. Quyền truy cập ca và lease vẫn được kiểm tra trước.

## Kiểm chứng nnU-Net

Chạy từ root repo bằng PowerShell:

```powershell
.\.venv\Scripts\python.exe scripts\verify_research_model.py --model nnunet --device cpu --iterations 3
# Tùy chọn; chạy một tiến trình/mô hình, không chạy cùng tác vụ training:
.\.venv\Scripts\python.exe scripts\verify_research_model.py --model nnunet --device cuda --iterations 3
```

Lệnh in báo cáo JSON ra stdout; không import cấu hình app hoặc DB, không lưu ảnh/mask, không kích hoạt mô hình trong server. Nạp theo nhu cầu, mặc định CPU, giải phóng tham chiếu mô hình khi kết thúc. Có thể chọn manifest khác qua `--manifest`; hợp đồng input và trạng thái research-only vẫn bị kiểm tra.

Manifest `nnunet.json` pin checkpoint fold 0/epoch 36 và `plans.json` bằng SHA-256. Loader dùng cùng bytes để kiểm hash và deserialize, chỉ cho phép các operator 2D đã định trước. Export safetensors của nnU-Net có thể bỏ tên alias của tham số dùng chung; chỉ các alias thật được khôi phục trước `strict=True`. Thiếu tham số độc lập, alias mâu thuẫn, trọng số không hữu hạn, hoặc reload thất bại đều không để lại trạng thái loaded cũ.

Đầu vào lấy từ ảnh xám letterbox 512x512, chuẩn hóa Z-score thay vì dùng tensor đã chuẩn hóa cho U-Net++. Đầu ra phải là logits hữu hạn 1x2x512x512, rồi chuyển thành mask `{0,1}`. Đây là **profile thích nghi kỹ thuật cục bộ**, chưa xác nhận tương đương native nnU-Net sliding-window: plans gốc có patch size 640x1024. Không dùng kết quả này làm số đo hiệu năng phân đoạn hoặc bằng chứng lâm sàng.

## Quan sát chạy thật, 2026-11-14

- Checkpoint SHA-256: `898ded6587feecbfd7a7763429943dfe4187ffed17531ff24d45d1852784cf24`.
- Plans SHA-256: `5b8efe5a8cc50ef31e13812997834d1a1279c1507fbf17c17573763e144905b2`.
- CPU: một lượt sau warmup, 902.44 ms; `TECHNICAL_PASS`.
- RTX 3050 Laptop 4 GiB: ba lượt sau warmup, 51.74 / 48.96 / 45.15 ms; trung vị 48.96 ms; CUDA tensor allocation đỉnh 439,668,736 bytes (~419.3 MiB); `TECHNICAL_PASS`.
- Cả hai trả mask `uint8`, 512x512, có giá trị 0 và 1 trên mẫu xám tổng hợp. Thời gian chỉ đo profile này, không bao gồm khởi động/nạp checkpoint hoặc HTTP end-to-end. CUDA allocation không phải toàn bộ VRAM của tiến trình/hệ thống.
- Báo cáo đặt `accuracy_evaluated=false`, `clinical_validation=false`, `patient_independence_verified=false`, `serving_eligible=false`. Không có Dice/IoU giả lập thành kết quả kiểm định.

Các số validation/test của U-Net++ phải được diễn giải theo manifest và evidence gốc; không đổi các cờ thẩm định hoặc coi benchmark mô phỏng là đánh giá độc lập theo bệnh nhân.

## Kiểm tra và rollback

Các test mới ở `tests/test_model_zoo_integration.py` và `tests/test_admin_model_status.mjs`, cùng regression registry, model selection, architecture, lease và cấu hình runtime. Tất cả pytest dùng conftest để cô lập DB/data.

Kết quả cuối trong phiên này:

- `python -m pytest tests/test_model_zoo_integration.py tests/test_model_registry_nnunet.py tests/test_model_registry_fail_closed.py tests/test_resource_integration.py tests/test_model_selection.py tests/test_inference_admission.py tests/test_architecture_dependencies.py tests/test_case_leases.py tests/test_runtime_configuration.py tests/test_frontend_clinical_copy.py -q`: **108 passed**, một cảnh báo deprecation PyTorch có sẵn; gồm hai ca HTTP mới kiểm tra từ chối nnU-Net cả khi có/không có prediction replay.
- `npm test`: **212 passed**.
- `npm run syntax-check`: **63 modules passed** (syntax, không phải static type analysis).
- `python -m ruff check .`: **All checks passed**.
- `python -m pyright`: **0 errors, 0 warnings**.
- `git diff --check` trên các file trong phạm vi: không lỗi whitespace.
- `graphify update .`: thành công; cảnh báo thiếu `tree_sitter_sql`, hai file SQL không đóng góp AST. Không tự cài thêm dependency. Không chạy lại toàn bộ pytest hoặc browser E2E cho thay đổi trạng thái admin này.

Các lệnh Python ở trên thực thi bằng `.\.venv\Scripts\python.exe`. Đây là bằng chứng kỹ thuật, không phải thẩm định lâm sàng.

Rollback: hoàn tác riêng các hunk của đợt này trong `model_service.py`, router `inference.py` và `admin-models.js`; bỏ tham chiếu tới runtime/manifest mới nếu không dùng nữa. Giữ lại checkpoint, dữ liệu và bằng chứng kiểm chứng. Không dùng reset toàn bộ workspace đang có thay đổi khác.

## Ghi chú thực hiện

- Kế hoạch BMAD được duyệt trong hội thoại; không yêu cầu duyệt lại cho các bước đã được duyệt.
- Người dùng xác nhận đang dọn repo đồng thời và xóa `docs/`/`AGENTS.md`; không khôi phục tài liệu bị xóa. Hướng dẫn mới đặt cạnh manifest theo phạm vi này.
- Review độc lập ban đầu: 17 pytest + 1 Node test đạt, không phát hiện lỗi trong phạm vi đã xem. Sau đó bổ sung test replay, tái hiện HTTP 200 sai cho yêu cầu nnU-Net trên khóa primary cũ và chuyển guard mô hình lên trước nhánh replay.
