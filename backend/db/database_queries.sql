-- Các truy vấn SQLite chỉ đọc mẫu trên schema tiếng Việt vật lý.
-- Gắn tham số :facility_id cho cơ sở y tế được cấp quyền trước khi chạy.
-- Mở CSDL vận hành ở chế độ chỉ đọc; không bao giờ xuất mã băm định danh hay token.

-- 1. Danh sách bệnh nhân và các ca khám (kể cả bệnh nhân chưa có ca khám - chống Chasm Trap).
SELECT p.benh_nhan_id, p.ma_benh_nhan, c.ca_kham_id, c.ma_ca_kham,
       c.ngay_kham, c.trang_thai_kham
FROM benh_nhan AS p
LEFT JOIN ca_kham AS c ON c.benh_nhan_id = p.benh_nhan_id AND c.co_so_y_te_id = p.co_so_y_te_id
WHERE p.co_so_y_te_id = :facility_id
ORDER BY p.ma_benh_nhan, c.ngay_kham DESC;

-- 2. Danh sách ca khám, mã ca khám và bác sĩ phụ trách.
SELECT c.ca_kham_id, c.ma_ca_kham,
       c.ngay_kham, c.trang_thai_kham, u.ho_va_ten
FROM ca_kham AS c
LEFT JOIN nguoi_dung AS u ON u.nguoi_dung_id = c.bac_si_phu_trach_id AND u.co_so_y_te_id = c.co_so_y_te_id
WHERE c.co_so_y_te_id = :facility_id
ORDER BY c.ngay_kham DESC, c.ca_kham_id;

-- 3. Hình ảnh đang hoạt động (trái/phải), loại bỏ ảnh gốc đã bị thay thế; không lộ duong_dan_goc.
SELECT c.ma_ca_kham, h.hinh_anh_id, h.ben_ton_thuong,
       h.chieu_rong, h.chieu_cao, h.trang_thai_chat_luong, h.khoang_cach_pixel_mm, h.nguon_hieu_chuan
FROM ca_kham AS c
JOIN hinh_anh AS h ON h.ca_kham_id = c.ca_kham_id
WHERE c.co_so_y_te_id = :facility_id
  AND NOT EXISTS (SELECT 1 FROM hinh_anh AS rep WHERE rep.anh_thay_the_id = h.hinh_anh_id)
ORDER BY c.ca_kham_id, h.ben_ton_thuong, h.tao_luc, h.hinh_anh_id;

-- 4. Kết quả AI mới nhất và đánh giá bác sĩ mới nhất tách biệt độc lập (chống Fan Trap).
-- Một đánh giá có thể tham chiếu kết quả AI cũ hơn hoặc không có AI (đánh giá thủ công).
SELECT c.ma_ca_kham, h.hinh_anh_id, k.ket_qua_ai_id AS ket_qua_ai_moi_nhat_id, k.phien_ban_mo_hinh,
       d.danh_gia_id AS danh_gia_moi_nhat_id, d.ket_qua_ai_id,
       d.bac_si_id, d.hanh_dong_bac_si,
       (d.nguoi_xac_nhan_ground_truth_id IS NOT NULL
        AND d.xac_nhan_ground_truth_luc IS NOT NULL
        AND d.ma_bam_mat_na_ground_truth IS NOT NULL) AS la_ground_truth_chinh_thuc
FROM ca_kham AS c
JOIN hinh_anh AS h ON h.ca_kham_id = c.ca_kham_id
LEFT JOIN ket_qua_ai AS k ON k.ket_qua_ai_id = (
    SELECT ket_qua_ai_id FROM ket_qua_ai WHERE hinh_anh_id = h.hinh_anh_id ORDER BY tao_luc DESC, ket_qua_ai_id DESC LIMIT 1
)
LEFT JOIN danh_gia AS d ON d.danh_gia_id = (
    SELECT danh_gia_id FROM danh_gia WHERE hinh_anh_id = h.hinh_anh_id ORDER BY tao_luc DESC, danh_gia_id DESC LIMIT 1
)
WHERE c.co_so_y_te_id = :facility_id
ORDER BY c.ca_kham_id, h.hinh_anh_id;

-- 5. Chỉ số đo đạc đã lưu và phân độ O-RADS bác sĩ ghi nhận.
-- Giá trị NULL luôn giữ nguyên nghĩa chưa đo, tuyệt đối không thay bằng 0.
SELECT c.ma_ca_kham, h.hinh_anh_id, h.ben_ton_thuong, d.danh_gia_id,
       d.duong_kinh_lon_nhat_mm, d.duong_kinh_truc_giao_mm, d.tong_dien_tich_cm2,
       CASE WHEN json_valid(d.phan_hoi_hitl_json) THEN
           coalesce(json_extract(d.phan_hoi_hitl_json, '$.orads'),
                    json_extract(d.phan_hoi_hitl_json, '$.orads_score')) END AS orads,
       CASE WHEN json_valid(d.phan_hoi_hitl_json) THEN
           json_extract(d.phan_hoi_hitl_json, '$.measurement_context.calibration_source') END AS nguon_calibration_danh_gia
FROM ca_kham AS c
JOIN hinh_anh AS h ON h.ca_kham_id = c.ca_kham_id
LEFT JOIN danh_gia AS d ON d.danh_gia_id = (
    SELECT danh_gia_id FROM danh_gia WHERE hinh_anh_id = h.hinh_anh_id ORDER BY tao_luc DESC, danh_gia_id DESC LIMIT 1
)
WHERE c.co_so_y_te_id = :facility_id
ORDER BY c.ca_kham_id, h.hinh_anh_id;

-- 6. Các ca khám chưa có hình ảnh.
SELECT c.ca_kham_id, c.ma_ca_kham, c.ngay_kham, c.trang_thai_kham
FROM ca_kham AS c
WHERE c.co_so_y_te_id = :facility_id
  AND NOT EXISTS (SELECT 1 FROM hinh_anh AS h WHERE h.ca_kham_id = c.ca_kham_id);

-- 7. Hình ảnh thiếu kết quả AI, thiếu đánh giá bác sĩ hoặc thiếu cả hai.
SELECT c.ma_ca_kham, h.hinh_anh_id, h.ben_ton_thuong,
       NOT EXISTS (SELECT 1 FROM ket_qua_ai AS k WHERE k.hinh_anh_id = h.hinh_anh_id) AS chua_co_ai,
       NOT EXISTS (SELECT 1 FROM danh_gia AS d WHERE d.hinh_anh_id = h.hinh_anh_id) AS chua_co_danh_gia
FROM ca_kham AS c
JOIN hinh_anh AS h ON h.ca_kham_id = c.ca_kham_id
WHERE c.co_so_y_te_id = :facility_id
  AND (NOT EXISTS (SELECT 1 FROM ket_qua_ai AS k WHERE k.hinh_anh_id = h.hinh_anh_id)
       OR NOT EXISTS (SELECT 1 FROM danh_gia AS d WHERE d.hinh_anh_id = h.hinh_anh_id));

-- 8. Kiểm tra khóa ngoại và metadata toàn vẹn lược đồ; không trả dữ liệu lâm sàng.
PRAGMA foreign_key_list(ca_kham);
PRAGMA foreign_key_list(hinh_anh);
PRAGMA foreign_key_list(ket_qua_ai);
PRAGMA foreign_key_list(danh_gia);
PRAGMA foreign_key_check;

-- 9. Phát hiện trùng lặp mã nghiệp vụ trong phạm vi cơ sở y tế.
SELECT 'ma_benh_nhan' AS loai_dinh_danh, ma_benh_nhan AS gia_tri, count(*) AS so_ban_sao
FROM benh_nhan WHERE co_so_y_te_id = :facility_id AND nullif(ma_benh_nhan, '') IS NOT NULL
GROUP BY ma_benh_nhan HAVING count(*) > 1
UNION ALL
SELECT 'ma_ca_kham', ma_ca_kham, count(*) FROM ca_kham
WHERE co_so_y_te_id = :facility_id AND nullif(ma_ca_kham, '') IS NOT NULL
GROUP BY ma_ca_kham HAVING count(*) > 1;

-- 10. Liệt kê mỗi bệnh nhân một lần duy nhất (kể cả bệnh nhân chưa có ca khám).
SELECT benh_nhan_id, ma_benh_nhan
FROM benh_nhan
WHERE co_so_y_te_id = :facility_id
ORDER BY ma_benh_nhan, benh_nhan_id;

-- 11. Tìm hồ sơ bệnh nhân theo mã bệnh nhân trong cơ sở y tế.
SELECT benh_nhan_id, ma_benh_nhan
FROM benh_nhan
WHERE co_so_y_te_id = :facility_id AND ma_benh_nhan = :patient_code;

-- 12. Lịch sử các ca khám của một bệnh nhân.
SELECT ca_kham_id, ma_ca_kham, ngay_kham, trang_thai_kham, trang_thai_bao_cao
FROM ca_kham
WHERE co_so_y_te_id = :facility_id AND benh_nhan_id = :directory_id
ORDER BY ngay_kham DESC, ca_kham_id;

-- 13. Thông tin ký duyệt báo cáo mới nhất.
SELECT c.ma_ca_kham, c.trang_thai_bao_cao, n.nguoi_thao_tac_id, n.tao_luc
FROM ca_kham AS c
JOIN nhat_ky_kiem_toan AS n ON n.ten_thuc_the = 'study' AND n.thuc_the_id = c.ca_kham_id
WHERE c.co_so_y_te_id = :facility_id AND c.ma_ca_kham = :visit_no
  AND n.loai_hanh_dong = 'CLINICAL_CASE_SIGNOFF'
ORDER BY n.tao_luc DESC, n.nhat_ky_kiem_toan_id DESC
LIMIT 1;

-- 14. Thống kê tổng hợp trên ảnh an toàn trước Fan Trap bằng CTE độc lập.
WITH tong_hop_ai AS (
    SELECT hinh_anh_id, COUNT(*) AS so_ket_qua_ai
    FROM ket_qua_ai
    GROUP BY hinh_anh_id
),
tong_hop_danh_gia AS (
    SELECT hinh_anh_id, COUNT(*) AS so_danh_gia
    FROM danh_gia
    GROUP BY hinh_anh_id
)
SELECT c.ca_kham_id, h.hinh_anh_id,
       COALESCE(k.so_ket_qua_ai, 0) AS so_ket_qua_ai,
       COALESCE(d.so_danh_gia, 0) AS so_danh_gia
FROM ca_kham AS c
JOIN hinh_anh AS h ON h.ca_kham_id = c.ca_kham_id
LEFT JOIN tong_hop_ai AS k ON k.hinh_anh_id = h.hinh_anh_id
LEFT JOIN tong_hop_danh_gia AS d ON d.hinh_anh_id = h.hinh_anh_id
WHERE c.co_so_y_te_id = :facility_id
ORDER BY c.ca_kham_id, h.hinh_anh_id;
