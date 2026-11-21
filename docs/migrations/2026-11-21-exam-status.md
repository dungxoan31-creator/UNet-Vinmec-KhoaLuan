# Chuyển đổi trạng thái ca khám

`studies.status` lưu `WAITING`, `IN_PROGRESS` hoặc `COMPLETED`. API trả tiến độ khám trong `exam_status`. Giá trị của quy trình phân tích, rà soát và ký duyệt cũ được giữ trong `studies.report_status` cùng các bản rà soát, phân công và nhật ký hiện có.

| Bằng chứng ở ca cũ | Trạng thái sau chuyển đổi |
| --- | --- |
| Ca đã được ghi nhận rà soát đầy đủ, ký duyệt hoặc khóa, và bản rà soát cuối của từng ảnh đã được bác sĩ hoàn tất. Ca hai bên có rà soát cả trái và phải. | `COMPLETED` |
| Có ít nhất một bản rà soát do bác sĩ hoàn tất, kể cả khi một bản nháp mới hơn đã được lưu, và chưa đáp ứng điều kiện trên. | `IN_PROGRESS` |
| Chưa từng có bản rà soát do bác sĩ hoàn tất. Nhóm này bao gồm ca chỉ có ảnh, kết quả AI hoặc bản nháp. | `WAITING` |

Ca có dấu hiệu hoạt động nhưng thiếu bằng chứng tiến độ được đếm trong nhật ký khởi động. Mã cũ ngoài danh mục khiến migration dừng để đối chiếu. Bản ký hoặc khóa vẫn được bảo vệ theo `report_status`, kể cả khi dữ liệu tiến độ cũ cần rà soát.

Migration chạy khi khởi tạo cơ sở dữ liệu và có thể chạy lại. Trạng thái đã chuyển đổi được giữ nguyên ở lần chạy sau. Phiên bản lưu tạm thời có cột `exam_status` được chuyển sang tên cột chuẩn, giữ nguyên tiến độ đã lưu.

API danh sách và chi tiết ca trả `exam_status` cho tiến độ khám, `report_status` cho quy trình rà soát và ký duyệt. Trường `status` trong API ca tiếp tục trả giá trị quy trình cũ. Trường `examination_status` của API danh bạ tiếp tục hỗ trợ bộ lọc cũ. Giao diện tiếp nhận và danh sách ca lọc theo `exam_status`.

## Đối soát dữ liệu cũ

Sau khi chạy migration trên bản sao, người có quyền vận hành có thể dùng truy vấn chỉ đọc sau để lấy mã Visit của ca đang chờ nhưng đã có hoạt động chuyên môn. Một ca mới có sự kiện bắt đầu khám sẽ được theo dõi bằng nhật ký chuyển trạng thái.

```sql
SELECT s.visit_no, s.report_status, COUNT(i.id) AS images
FROM studies AS s
LEFT JOIN images AS i ON i.study_id = s.id
WHERE s.status = 'WAITING' AND s.facility_id = :facility_id
GROUP BY s.id, s.visit_no, s.report_status
HAVING COUNT(i.id) > 0 OR s.report_status <> 'PENDING'
ORDER BY s.visit_no;
```

Kiểm tra số ca, bệnh nhân, ảnh, bản rà soát, dự đoán và nhật ký trước và sau trên bản sao. Đối chiếu quan hệ khóa ngoại và giá trị trạng thái báo cáo của từng ca. Để quay lui trước khi nhận ghi mới, khôi phục bản sao nhất quán được chụp trước khi chuyển đổi cùng phiên bản ứng dụng tương ứng. Nếu đã có ghi mới, cần đối chiếu và bảo toàn dữ liệu mới trước khi quay lui.
