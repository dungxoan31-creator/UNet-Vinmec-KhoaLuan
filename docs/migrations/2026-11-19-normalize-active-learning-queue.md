# Chuẩn hóa hàng đợi học chủ động

Hàng đợi lưu một dòng cho mỗi đánh giá được đưa vào hàng đợi. Khóa chính `review_id` tham chiếu `reviews.id` với `ON DELETE CASCADE`. Truy vấn các mã từng được lưu trực tiếp bằng cách nối như sau.

```sql
SELECT q.review_id, r.image_id, i.study_id, r.prediction_id, q.sample, q.created_at
FROM active_learning_queue AS q
JOIN reviews AS r ON r.id = q.review_id
JOIN images AS i ON i.id = r.image_id;
```

`prediction_id` có thể là `NULL`. Mẫu JSON và thời điểm tạo được sao chép nguyên trạng trên SQLite và giữ nguyên tại chỗ trên PostgreSQL. ORM tiếp tục cung cấp các thuộc tính đọc và lọc theo mã ca, ảnh và dự đoán.

Dừng các phiên bản ứng dụng cũ trước khi nâng cấp. Tạo bản sao lưu nhất quán bằng `sqlite3.Connection.backup()` hoặc công cụ sao lưu PostgreSQL của môi trường. Khởi động phiên bản mới trên bản sao thử nghiệm để chạy migration trước khi nâng cấp vận hành. Khi nâng cấp, migration kiểm tra dữ liệu cũ khớp với bản duyệt và ảnh trong cùng giao dịch. Nếu có mâu thuẫn, migration dừng và giữ các cột cũ để đối soát. Công cụ chuyển SQLite sang PostgreSQL yêu cầu nguồn đã nâng cấp.

Sau khi nâng cấp, đối chiếu số dòng, `sample`, `created_at` và các mã từ truy vấn trên với bản sao trước nâng cấp. Trên SQLite, chạy thêm `PRAGMA foreign_key_check`. Nếu phải quay lại trước khi hệ thống nhận ghi mới, khôi phục bản sao lưu cùng phiên bản ứng dụng cũ. Sau khi đã nhận ghi mới, tái tạo ba cột cũ từ truy vấn nối trên, kèm khóa ngoại và chỉ mục cũ, trong một giao dịch trên bản sao thử nghiệm trước khi chuyển về phiên bản cũ.
