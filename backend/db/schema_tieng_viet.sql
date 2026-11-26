PRAGMA foreign_keys = ON;

-- Lược đồ SQLite vật lý chuẩn; không dùng VIEW hoặc bí danh để thay tên cột.
CREATE TABLE bo_dem_ca_kham (
	bo_dem_ca_kham_id INTEGER NOT NULL,
	gia_tri_tiep_theo INTEGER NOT NULL,
	CONSTRAINT pk_bo_dem_ca_kham PRIMARY KEY (bo_dem_ca_kham_id),
	CONSTRAINT ck_bo_dem_ca_kham_don_ban_ghi CHECK (bo_dem_ca_kham_id = 1),
	CONSTRAINT ck_bo_dem_ca_kham_pham_vi CHECK (gia_tri_tiep_theo BETWEEN 1 AND 1000000)
);

CREATE TABLE co_so_y_te (
	co_so_y_te_id VARCHAR(36) NOT NULL,
	ma_co_so_viet_tat VARCHAR(32) NOT NULL,
	ten VARCHAR(128) NOT NULL,
	kich_hoat BOOLEAN NOT NULL,
	cau_hinh_json JSON,
	tao_luc DATETIME,
	CONSTRAINT pk_co_so_y_te PRIMARY KEY (co_so_y_te_id),
	UNIQUE (ma_co_so_viet_tat),
	CONSTRAINT ck_co_so_y_te_cau_hinh_json CHECK (cau_hinh_json IS NULL OR json_valid(cau_hinh_json)),
	CONSTRAINT ck_co_so_y_te_kich_hoat CHECK (typeof(kich_hoat) = 'integer' AND kich_hoat IN (0, 1))
);

CREATE TABLE hang_doi_xoa_tep (
	hang_doi_xoa_tep_id VARCHAR(36) NOT NULL,
	duong_dan_tuong_doi VARCHAR(500) NOT NULL,
	tao_luc DATETIME NOT NULL,
	CONSTRAINT pk_hang_doi_xoa_tep PRIMARY KEY (hang_doi_xoa_tep_id)
);

CREATE TABLE nhat_ky_kiem_toan (
	nhat_ky_kiem_toan_id INTEGER NOT NULL,
	ten_thuc_the VARCHAR(50) NOT NULL,
	thuc_the_id VARCHAR(36) NOT NULL,
	loai_hanh_dong VARCHAR(50) NOT NULL,
	nguoi_thao_tac_id VARCHAR(64) NOT NULL,
	chi_tiet_json JSON,
	tao_luc DATETIME,
	CONSTRAINT pk_nhat_ky_kiem_toan PRIMARY KEY (nhat_ky_kiem_toan_id)
);

CREATE TABLE nguoi_dung (
	nguoi_dung_id VARCHAR(36) NOT NULL,
	email VARCHAR(254),
	email_da_xac_thuc BOOLEAN DEFAULT '0' NOT NULL,
	dinh_danh_google_subject VARCHAR(255),
	ho_va_ten VARCHAR(100) NOT NULL,
	khoa_phong VARCHAR(100),
	tieu_de VARCHAR(50),
	co_so_y_te_id VARCHAR(36),
	kich_hoat BOOLEAN NOT NULL,
	phien_ban_token INTEGER NOT NULL,
	tao_luc DATETIME,
	CONSTRAINT pk_nguoi_dung PRIMARY KEY (nguoi_dung_id),
	CONSTRAINT ck_nguoi_dung_truong_bat_tat CHECK (typeof(kich_hoat) = 'integer' AND kich_hoat IN (0, 1) AND typeof(email_da_xac_thuc) = 'integer' AND email_da_xac_thuc IN (0, 1)),
	CONSTRAINT fk_nguoi_dung_co_so_y_te_id_co_so_y_te FOREIGN KEY(co_so_y_te_id) REFERENCES co_so_y_te (co_so_y_te_id),
	CONSTRAINT ck_nguoi_dung_phien_ban_token CHECK (typeof(phien_ban_token) = 'integer' AND phien_ban_token >= 0)
);

CREATE TABLE benh_nhan (
	benh_nhan_id VARCHAR(36) NOT NULL,
	co_so_y_te_id VARCHAR(36) NOT NULL,
	ma_benh_nhan VARCHAR(32),
	ten_hien_thi VARCHAR(120),
	ngay_sinh VARCHAR(10),
	so_dien_thoai VARCHAR(13),
	gioi_tinh VARCHAR(10),
	ma_bam_cccd_hmac VARCHAR(64),
	nguoi_tiep_nhan_id VARCHAR(36),
	phien_ban INTEGER DEFAULT '1' NOT NULL,
	kich_hoat BOOLEAN DEFAULT 1 NOT NULL,
	tao_luc DATETIME,
	cap_nhat_luc DATETIME,
	CONSTRAINT pk_benh_nhan PRIMARY KEY (benh_nhan_id),
	UNIQUE (ma_benh_nhan),
	CONSTRAINT ck_benh_nhan_kich_hoat CHECK (kich_hoat IN (0, 1)),
	CONSTRAINT ck_benh_nhan_phien_ban CHECK (typeof(phien_ban) = 'integer' AND phien_ban >= 1),
	CONSTRAINT fk_benh_nhan_nguoi_tiep_nhan_id_nguoi_dung FOREIGN KEY(nguoi_tiep_nhan_id) REFERENCES nguoi_dung (nguoi_dung_id),
	CONSTRAINT uq_benh_nhan_co_so_cccd UNIQUE (co_so_y_te_id, ma_bam_cccd_hmac),
	CONSTRAINT fk_benh_nhan_co_so_y_te_id_co_so_y_te FOREIGN KEY(co_so_y_te_id) REFERENCES co_so_y_te (co_so_y_te_id),
	CONSTRAINT ck_benh_nhan_ngay_sinh_duong_lich CHECK (ngay_sinh IS NULL OR (date(ngay_sinh, '+0 days') IS NOT NULL AND date(ngay_sinh, '+0 days') = ngay_sinh)),
	CONSTRAINT uq_benh_nhan_id_co_so_y_te_id UNIQUE (benh_nhan_id, co_so_y_te_id)
);

CREATE TABLE phan_quyen_nguoi_dung (
	phan_quyen_nguoi_dung_id VARCHAR(36) NOT NULL,
	nguoi_dung_id VARCHAR(36) NOT NULL,
	vai_tro VARCHAR(20) NOT NULL,
	tao_luc DATETIME NOT NULL,
	CONSTRAINT pk_phan_quyen_nguoi_dung PRIMARY KEY (phan_quyen_nguoi_dung_id),
	CONSTRAINT ck_phan_quyen_nguoi_dung_vai_tro CHECK (vai_tro IN ('ADMIN', 'DOCTOR')),
	CONSTRAINT fk_phan_quyen_nguoi_dung_nguoi_dung_id_nguoi_dung FOREIGN KEY(nguoi_dung_id) REFERENCES nguoi_dung (nguoi_dung_id) ON DELETE CASCADE,
	CONSTRAINT uq_phan_quyen_nguoi_dung_vai_tro UNIQUE (nguoi_dung_id, vai_tro)
);

CREATE TABLE yeu_cau_lien_ket_google (
	yeu_cau_lien_ket_google_id VARCHAR(36) NOT NULL,
	nguoi_dung_id VARCHAR(36) NOT NULL,
	dinh_danh_google_subject VARCHAR(255) NOT NULL,
	email VARCHAR(254) NOT NULL,
	trang_thai VARCHAR(16) DEFAULT 'PENDING' NOT NULL,
	tao_luc DATETIME NOT NULL,
	duyet_luc DATETIME,
	nguoi_duyet_id VARCHAR(36),
	CONSTRAINT pk_yeu_cau_lien_ket_google PRIMARY KEY (yeu_cau_lien_ket_google_id),
	CONSTRAINT fk_yeu_cau_lien_ket_google_nguoi_dung_id_nguoi_dung FOREIGN KEY(nguoi_dung_id) REFERENCES nguoi_dung (nguoi_dung_id) ON DELETE CASCADE,
	CONSTRAINT fk_yeu_cau_lien_ket_google_nguoi_duyet_id_nguoi_dung FOREIGN KEY(nguoi_duyet_id) REFERENCES nguoi_dung (nguoi_dung_id),
	CONSTRAINT uq_yeu_cau_lien_ket_google_dinh_danh_google UNIQUE (dinh_danh_google_subject)
);

CREATE TABLE ca_kham (
	ca_kham_id VARCHAR(36) NOT NULL,
	benh_nhan_id VARCHAR(36),
	tuoi_benh_nhan INTEGER,
	tinh_trang_man_kinh VARCHAR(10),
	ma_ca_kham VARCHAR(6),
	la_ca_demo BOOLEAN DEFAULT 0 NOT NULL,
	ma_bam_khoa_luy_thua VARCHAR(64),
	ma_bam_yeu_cau_luy_thua VARCHAR(64),
	ngay_kham VARCHAR(20) NOT NULL,
	trang_thai_kham VARCHAR(30) DEFAULT 'WAITING' NOT NULL,
	trang_thai_bao_cao VARCHAR(30) DEFAULT 'PENDING' NOT NULL,
	loai_dau_do VARCHAR(50),
	ben_buong_trung VARCHAR(10) NOT NULL,
	trang_thai_doi_ben VARCHAR(30) NOT NULL,
	chi_dinh_lam_sang TEXT,
	phien_ban_danh_gia INTEGER NOT NULL,
	cap_nhat_luc DATETIME,
	co_so_y_te_id VARCHAR(36) NOT NULL,
	bac_si_phu_trach_id VARCHAR(36),
	tao_luc DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
	CONSTRAINT pk_ca_kham PRIMARY KEY (ca_kham_id),
	CONSTRAINT fk_ca_kham_benh_nhan_co_so FOREIGN KEY(benh_nhan_id, co_so_y_te_id) REFERENCES benh_nhan (benh_nhan_id, co_so_y_te_id),
	CONSTRAINT fk_ca_kham_bac_si_phu_trach_id_nguoi_dung FOREIGN KEY(bac_si_phu_trach_id) REFERENCES nguoi_dung (nguoi_dung_id),
	CONSTRAINT ck_ca_kham_phien_ban_danh_gia CHECK (typeof(phien_ban_danh_gia) = 'integer' AND phien_ban_danh_gia >= 0),
	CONSTRAINT ck_ca_kham_trang_thai_bao_cao CHECK (trang_thai_bao_cao IS NOT NULL AND trang_thai_bao_cao IN ('ANALYZED', 'APPROVED', 'LOCKED', 'PARTIALLY_REVIEWED', 'PENDING', 'REVIEWED', 'SIGNED_PRELIM')),
	CONSTRAINT ck_ca_kham_ngay_kham_duong_lich CHECK ((substr(ngay_kham, 1, 10) BETWEEN '0001-01-01' AND '9999-12-31' AND date(substr(ngay_kham, 1, 10), '+0 days') IS substr(ngay_kham, 1, 10)) AND (length(ngay_kham) = 10 OR (length(ngay_kham) = 16 AND substr(ngay_kham, 11, 1) = ' ' AND substr(ngay_kham, 12, 5) GLOB '[0-2][0-9]:[0-5][0-9]' AND substr(ngay_kham, 12, 2) < '24'))),
	CONSTRAINT ck_ca_kham_ben_buong_trung CHECK (ben_buong_trung IS NOT NULL AND ben_buong_trung IN ('BOTH', 'LEFT', 'RIGHT', 'UNKNOWN')),
	CONSTRAINT fk_ca_kham_co_so_y_te_id_co_so_y_te FOREIGN KEY(co_so_y_te_id) REFERENCES co_so_y_te (co_so_y_te_id),
	CONSTRAINT ck_ca_kham_trang_thai_kham CHECK (trang_thai_kham IS NOT NULL AND trang_thai_kham IN ('COMPLETED', 'IN_PROGRESS', 'WAITING')),
	CONSTRAINT ck_ca_kham_trang_thai_doi_ben CHECK (trang_thai_doi_ben IS NOT NULL AND trang_thai_doi_ben IN ('NORMAL', 'NOT_VISUALIZED', 'SURGICALLY_ABSENT', 'SUSPECTED', 'UNKNOWN')),
	CONSTRAINT ck_ca_kham_la_ca_mo_phong CHECK (la_ca_demo IN (0, 1))
);

CREATE TABLE dot_danh_gia (
	dot_danh_gia_id VARCHAR(36) NOT NULL,
	ma_yeu_cau VARCHAR(36) NOT NULL,
	nguoi_thao_tac_id VARCHAR(64) NOT NULL,
	ca_kham_id VARCHAR(36) NOT NULL,
	ma_bam_yeu_cau VARCHAR(64) NOT NULL,
	du_lieu_phan_hoi_json JSON NOT NULL,
	tao_luc DATETIME,
	CONSTRAINT pk_dot_danh_gia PRIMARY KEY (dot_danh_gia_id),
	UNIQUE (ma_yeu_cau),
	CONSTRAINT fk_dot_danh_gia_ca_kham_id_ca_kham FOREIGN KEY(ca_kham_id) REFERENCES ca_kham (ca_kham_id),
	CONSTRAINT ck_dot_danh_gia_json CHECK (json_valid(du_lieu_phan_hoi_json))
);

CREATE TABLE hinh_anh (
	hinh_anh_id VARCHAR(36) NOT NULL,
	ca_kham_id VARCHAR(36) NOT NULL,
	ten_tep VARCHAR(255) NOT NULL,
	ben_ton_thuong VARCHAR(1),
	duong_dan_goc VARCHAR(500) NOT NULL,
	ma_bam_noi_dung_sha256 VARCHAR(64),
	ma_bam_khoa_tai_len VARCHAR(64),
	ma_bam_yeu_cau_tai_len VARCHAR(64),
	trang_thai_chat_luong VARCHAR(24) DEFAULT 'PENDING_REVIEW' NOT NULL,
	ly_do_chat_luong VARCHAR(240),
	anh_thay_the_id VARCHAR(36),
	chieu_rong INTEGER,
	chieu_cao INTEGER,
	khoang_cach_pixel_mm FLOAT,
	nguon_hieu_chuan VARCHAR(16),
	tao_luc DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
	CONSTRAINT pk_hinh_anh PRIMARY KEY (hinh_anh_id),
	CONSTRAINT fk_hinh_anh_anh_thay_the_id_hinh_anh FOREIGN KEY(anh_thay_the_id) REFERENCES hinh_anh (hinh_anh_id),
	CONSTRAINT ck_hinh_anh_trang_thai_chat_luong CHECK (trang_thai_chat_luong IN ('PENDING_REVIEW', 'ACCEPTED', 'NEEDS_REUPLOAD', 'REJECTED')),
	CONSTRAINT ck_hinh_anh_kich_thuoc CHECK ((chieu_rong IS NULL OR (typeof(chieu_rong) = 'integer' AND chieu_rong >= 1)) AND (chieu_cao IS NULL OR (typeof(chieu_cao) = 'integer' AND chieu_cao >= 1))),
	CONSTRAINT ck_hinh_anh_ben_ton_thuong CHECK (ben_ton_thuong IS NULL OR ben_ton_thuong IN ('R', 'L')),
	CONSTRAINT fk_hinh_anh_ca_kham_id_ca_kham FOREIGN KEY(ca_kham_id) REFERENCES ca_kham (ca_kham_id),
	CONSTRAINT ck_hinh_anh_nguon_hieu_chuan CHECK (nguon_hieu_chuan IS NULL OR upper(nguon_hieu_chuan) IN ('NONE', 'UNKNOWN', 'MANUAL', 'MANUAL_CALIPER', 'DICOM', 'ESTIMATED', 'OCR_DEVICE')),
	CONSTRAINT uq_hinh_anh_ca_kham_noi_dung_sha256 UNIQUE (ca_kham_id, ma_bam_noi_dung_sha256)
);

CREATE TABLE khoa_ca_kham (
	ca_kham_id VARCHAR(36) NOT NULL,
	nguoi_so_huu_id VARCHAR(36) NOT NULL,
	the_id VARCHAR(128) NOT NULL,
	phien_trang_id VARCHAR(128) NOT NULL,
	ma_bam_token VARCHAR(64) NOT NULL,
	khoa_luc DATETIME NOT NULL,
	het_han_luc DATETIME NOT NULL,
	CONSTRAINT pk_khoa_ca_kham PRIMARY KEY (ca_kham_id),
	UNIQUE (ma_bam_token),
	CONSTRAINT fk_khoa_ca_kham_nguoi_so_huu_id_nguoi_dung FOREIGN KEY(nguoi_so_huu_id) REFERENCES nguoi_dung (nguoi_dung_id) ON DELETE CASCADE,
	CONSTRAINT fk_khoa_ca_kham_ca_kham_id_ca_kham FOREIGN KEY(ca_kham_id) REFERENCES ca_kham (ca_kham_id) ON DELETE CASCADE
);

CREATE TABLE thong_bao (
	thong_bao_id VARCHAR(36) NOT NULL,
	nguoi_nhan_id VARCHAR(36) NOT NULL,
	ca_kham_id VARCHAR(36),
	loai_su_kien VARCHAR(64) NOT NULL,
	tieu_de VARCHAR(255) NOT NULL,
	noi_dung TEXT NOT NULL,
	doc_luc DATETIME,
	tao_luc DATETIME NOT NULL,
	CONSTRAINT pk_thong_bao PRIMARY KEY (thong_bao_id),
	CONSTRAINT fk_thong_bao_nguoi_nhan_id_nguoi_dung FOREIGN KEY(nguoi_nhan_id) REFERENCES nguoi_dung (nguoi_dung_id),
	CONSTRAINT fk_thong_bao_ca_kham_id_ca_kham FOREIGN KEY(ca_kham_id) REFERENCES ca_kham (ca_kham_id)
);

CREATE TABLE ket_qua_ai (
	ket_qua_ai_id VARCHAR(36) NOT NULL,
	hinh_anh_id VARCHAR(36) NOT NULL,
	phien_ban_mo_hinh VARCHAR(100),
	thoi_gian_suy_luan_ms INTEGER,
	diem_tin_cay FLOAT,
	diem_chat_luong_iqa FLOAT,
	mat_na_rle_goc JSON NOT NULL,
	thong_so_do_dac_json JSON NOT NULL,
	nguon_goc_json JSON,
	ma_bam_khoa_luy_thua VARCHAR(64),
	ma_bam_yeu_cau_luy_thua VARCHAR(64),
	du_lieu_bo_sung_json JSON,
	tao_luc DATETIME,
	CONSTRAINT pk_ket_qua_ai PRIMARY KEY (ket_qua_ai_id),
	CONSTRAINT ck_ket_qua_ai_diem_so CHECK ((diem_tin_cay IS NULL OR (typeof(diem_tin_cay) IN ('integer', 'real') AND diem_tin_cay >= 0 AND diem_tin_cay <= 1)) AND (diem_chat_luong_iqa IS NULL OR (typeof(diem_chat_luong_iqa) IN ('integer', 'real') AND diem_chat_luong_iqa >= 0 AND diem_chat_luong_iqa <= 1))),
	CONSTRAINT fk_ket_qua_ai_hinh_anh_id_hinh_anh FOREIGN KEY(hinh_anh_id) REFERENCES hinh_anh (hinh_anh_id),
	CONSTRAINT ck_ket_qua_ai_thoi_gian_suy_luan CHECK (thoi_gian_suy_luan_ms IS NULL OR (typeof(thoi_gian_suy_luan_ms) = 'integer' AND thoi_gian_suy_luan_ms >= 0)),
	CONSTRAINT uq_ket_qua_ai_hinh_anh UNIQUE (ket_qua_ai_id, hinh_anh_id)
);

CREATE TABLE phien_tuong_tac (
	phien_tuong_tac_id VARCHAR(36) NOT NULL,
	ca_kham_id VARCHAR(36) NOT NULL,
	nguoi_thao_tac_id VARCHAR(64) NOT NULL,
	vai_tro_nguoi_tham_gia VARCHAR(30) NOT NULL,
	nguon_goc_du_lieu VARCHAR(30) NOT NULL,
	trang_thai VARCHAR(30) NOT NULL,
	dot_danh_gia_id VARCHAR(36),
	tao_luc DATETIME,
	hoan_thanh_luc DATETIME,
	CONSTRAINT pk_phien_tuong_tac PRIMARY KEY (phien_tuong_tac_id),
	CONSTRAINT ck_phien_tuong_tac_trang_thai CHECK (trang_thai IS NOT NULL AND trang_thai IN ('ABORTED', 'ACTIVE', 'COMPLETED', 'INCOMPLETE', 'IN_PROGRESS')),
	CONSTRAINT fk_phien_tuong_tac_ca_kham_id_ca_kham FOREIGN KEY(ca_kham_id) REFERENCES ca_kham (ca_kham_id),
	CONSTRAINT fk_phien_tuong_tac_dot_danh_gia_id_dot_danh_gia FOREIGN KEY(dot_danh_gia_id) REFERENCES dot_danh_gia (dot_danh_gia_id),
	CONSTRAINT ck_phien_tuong_tac_nguon_goc CHECK (nguon_goc_du_lieu IN ('demo', 'live', 'technical_fixture')),
	CONSTRAINT ck_phien_tuong_tac_vai_tro CHECK (vai_tro_nguoi_tham_gia IN ('clinician', 'technical_tester'))
);

CREATE TABLE danh_gia (
	danh_gia_id VARCHAR(36) NOT NULL,
	hinh_anh_id VARCHAR(36) NOT NULL,
	ket_qua_ai_id VARCHAR(36),
	bac_si_id VARCHAR(36),
	hanh_dong_bac_si VARCHAR(30),
	mat_na_rle_xac_nhan JSON NOT NULL,
	duong_kinh_lon_nhat_mm FLOAT,
	duong_kinh_truc_giao_mm FLOAT,
	tong_dien_tich_cm2 FLOAT,
	loai_ton_thuong VARCHAR(100),
	ghi_chu_lam_sang TEXT,
	thoi_gian_danh_gia_giay INTEGER,
	phan_hoi_hitl_json JSON,
	nguoi_xac_nhan_ground_truth_id VARCHAR(36),
	xac_nhan_ground_truth_luc DATETIME,
	ma_bam_mat_na_ground_truth VARCHAR(64),
	tao_luc DATETIME,
	CONSTRAINT pk_danh_gia PRIMARY KEY (danh_gia_id),
	CONSTRAINT fk_danh_gia_hinh_anh_id_hinh_anh FOREIGN KEY(hinh_anh_id) REFERENCES hinh_anh (hinh_anh_id),
	CONSTRAINT ck_danh_gia_hanh_dong_bac_si CHECK (hanh_dong_bac_si IS NOT NULL AND hanh_dong_bac_si IN ('ACCEPTED_RAW', 'MODIFIED', 'REJECTED_ALL')),
	CONSTRAINT fk_danh_gia_ket_qua_ai_hinh_anh FOREIGN KEY(ket_qua_ai_id, hinh_anh_id) REFERENCES ket_qua_ai (ket_qua_ai_id, hinh_anh_id),
	CONSTRAINT ck_danh_gia_thong_so_do_dac CHECK ((duong_kinh_lon_nhat_mm IS NULL OR (typeof(duong_kinh_lon_nhat_mm) IN ('integer', 'real') AND duong_kinh_lon_nhat_mm >= 0 AND duong_kinh_lon_nhat_mm <= 1.7976931348623157e308)) AND (duong_kinh_truc_giao_mm IS NULL OR (typeof(duong_kinh_truc_giao_mm) IN ('integer', 'real') AND duong_kinh_truc_giao_mm >= 0 AND duong_kinh_truc_giao_mm <= 1.7976931348623157e308)) AND (tong_dien_tich_cm2 IS NULL OR (typeof(tong_dien_tich_cm2) IN ('integer', 'real') AND tong_dien_tich_cm2 >= 0 AND tong_dien_tich_cm2 <= 1.7976931348623157e308))),
	CONSTRAINT ck_danh_gia_thoi_gian CHECK (thoi_gian_danh_gia_giay IS NULL OR (typeof(thoi_gian_danh_gia_giay) = 'integer' AND thoi_gian_danh_gia_giay >= 0)),
	CONSTRAINT fk_danh_gia_nguoi_xac_nhan_ground_truth_id_nguoi_dung FOREIGN KEY(nguoi_xac_nhan_ground_truth_id) REFERENCES nguoi_dung (nguoi_dung_id),
	CONSTRAINT ck_danh_gia_nhan_chuan CHECK ((nguoi_xac_nhan_ground_truth_id IS NOT NULL AND julianday(xac_nhan_ground_truth_luc) IS NOT NULL AND ma_bam_mat_na_ground_truth IS NOT NULL AND length(ma_bam_mat_na_ground_truth) = 64 AND ma_bam_mat_na_ground_truth NOT GLOB '*[^0-9a-f]*') OR (nguoi_xac_nhan_ground_truth_id IS NULL AND xac_nhan_ground_truth_luc IS NULL AND ma_bam_mat_na_ground_truth IS NULL)),
	CONSTRAINT fk_danh_gia_bac_si_id_nguoi_dung FOREIGN KEY(bac_si_id) REFERENCES nguoi_dung (nguoi_dung_id)
);

CREATE TABLE su_kien_tuong_tac (
	su_kien_tuong_tac_id VARCHAR(36) NOT NULL,
	phien_tuong_tac_id VARCHAR(36) NOT NULL,
	nhiem_vu_id VARCHAR(36) NOT NULL,
	hinh_anh_id VARCHAR(36) NOT NULL,
	ket_qua_ai_id VARCHAR(36),
	so_thu_tu INTEGER NOT NULL,
	loai_su_kien VARCHAR(50) NOT NULL,
	thoi_gian_client_utc VARCHAR(50) NOT NULL,
	thoi_gian_troi_qua_ms FLOAT NOT NULL,
	thoi_gian_phien_ms FLOAT NOT NULL,
	ma_bam_payload VARCHAR(64) NOT NULL,
	du_lieu_payload_json JSON,
	nguoi_thao_tac_id VARCHAR(64),
	tiep_nhan_luc DATETIME,
	CONSTRAINT pk_su_kien_tuong_tac PRIMARY KEY (su_kien_tuong_tac_id),
	CONSTRAINT ck_su_kien_tuong_tac_json CHECK (du_lieu_payload_json IS NULL OR json_valid(du_lieu_payload_json)),
	CONSTRAINT fk_su_kien_tuong_tac_phien_tuong_tac_id_phien_tuong_tac FOREIGN KEY(phien_tuong_tac_id) REFERENCES phien_tuong_tac (phien_tuong_tac_id),
	CONSTRAINT fk_su_kien_tuong_tac_hinh_anh FOREIGN KEY(hinh_anh_id) REFERENCES hinh_anh (hinh_anh_id),
	CONSTRAINT ck_su_kien_tuong_tac_thu_tu CHECK (typeof(so_thu_tu) = 'integer' AND (so_thu_tu >= 0 OR loai_su_kien = 'CONFIRM_SUCCEEDED')),
	CONSTRAINT fk_su_kien_tuong_tac_ket_qua_ai_hinh_anh FOREIGN KEY(ket_qua_ai_id, hinh_anh_id) REFERENCES ket_qua_ai (ket_qua_ai_id, hinh_anh_id),
	CONSTRAINT ck_su_kien_tuong_tac_thoi_gian CHECK (typeof(thoi_gian_troi_qua_ms) IN ('integer', 'real') AND thoi_gian_troi_qua_ms >= 0 AND thoi_gian_troi_qua_ms <= 1.7976931348623157e308 AND typeof(thoi_gian_phien_ms) IN ('integer', 'real') AND thoi_gian_phien_ms >= 0 AND thoi_gian_phien_ms <= 1.7976931348623157e308),
	CONSTRAINT uq_su_kien_tuong_tac_thu_tu UNIQUE (phien_tuong_tac_id, nhiem_vu_id, so_thu_tu),
	CONSTRAINT ck_su_kien_tuong_tac_loai CHECK (loai_su_kien IN ('CLEAR_MASK', 'CONFIRM_ACK', 'CONFIRM_ATTEMPT', 'CONFIRM_SUCCEEDED', 'CORRECTION_START', 'EDIT_COMMITTED', 'EXPORT_FAILED', 'EXPORT_SUCCEEDED', 'INFERENCE_END', 'INFERENCE_FAILED', 'INFERENCE_START', 'PAUSE', 'PREDICTION_VIEWED', 'REDO', 'RESET_AI', 'RESUME', 'SAVE_FAILED', 'SESSION_ABORTED', 'SESSION_START', 'UNDO'))
);

CREATE TABLE dot_gan_vung (
	dot_gan_vung_id VARCHAR(36) NOT NULL,
	danh_gia_id VARCHAR(36) NOT NULL,
	nguoi_thao_tac_id VARCHAR(36) NOT NULL,
	ma_bam_yeu_cau VARCHAR(64) NOT NULL,
	phien_ban_danh_gia INTEGER NOT NULL,
	du_lieu_phan_hoi_json JSON NOT NULL,
	tao_luc DATETIME NOT NULL,
	CONSTRAINT pk_dot_gan_vung PRIMARY KEY (dot_gan_vung_id),
	CONSTRAINT ck_dot_gan_vung_phien_ban CHECK (typeof(phien_ban_danh_gia) = 'integer' AND phien_ban_danh_gia >= 0),
	CONSTRAINT ck_dot_gan_vung_json CHECK (json_valid(du_lieu_phan_hoi_json)),
	CONSTRAINT fk_dot_gan_vung_danh_gia_id_danh_gia FOREIGN KEY(danh_gia_id) REFERENCES danh_gia (danh_gia_id),
	CONSTRAINT fk_dot_gan_vung_nguoi_thao_tac_id_nguoi_dung FOREIGN KEY(nguoi_thao_tac_id) REFERENCES nguoi_dung (nguoi_dung_id)
);

CREATE TABLE su_kien_do_vung (
	su_kien_do_vung_id VARCHAR(36) NOT NULL,
	dot_gan_vung_id VARCHAR(36) NOT NULL,
	vung_id VARCHAR(36) NOT NULL,
	ma_bam_mat_na_sha256 VARCHAR(64) NOT NULL,
	nhan VARCHAR(2) NOT NULL,
	phien_ban_do INTEGER NOT NULL,
	toa_do_diem_json JSON NOT NULL,
	duong_kinh_pixel FLOAT NOT NULL,
	duong_kinh_mm FLOAT,
	khoang_cach_pixel_mm FLOAT,
	nguon_hieu_chuan VARCHAR(16) NOT NULL,
	ma_bam_hieu_chuan VARCHAR(64) NOT NULL,
	nguoi_thao_tac_id VARCHAR(36) NOT NULL,
	ma_bam_yeu_cau VARCHAR(64) NOT NULL,
	tao_luc DATETIME NOT NULL,
	CONSTRAINT pk_su_kien_do_vung PRIMARY KEY (su_kien_do_vung_id),
	CONSTRAINT fk_su_kien_do_vung_nguoi_thao_tac_id_nguoi_dung FOREIGN KEY(nguoi_thao_tac_id) REFERENCES nguoi_dung (nguoi_dung_id),
	CONSTRAINT ck_su_kien_do_vung_khoang_cach CHECK ((khoang_cach_pixel_mm IS NULL OR (typeof(khoang_cach_pixel_mm) IN ('integer', 'real') AND khoang_cach_pixel_mm > 0 AND khoang_cach_pixel_mm <= 1.7976931348623157e308))),
	CONSTRAINT fk_su_kien_do_vung_dot_gan_vung_id_dot_gan_vung FOREIGN KEY(dot_gan_vung_id) REFERENCES dot_gan_vung (dot_gan_vung_id),
	CONSTRAINT ck_su_kien_do_vung_phien_ban CHECK (phien_ban_do >= 1),
	CONSTRAINT ck_su_kien_do_vung_json CHECK (json_valid(toa_do_diem_json)),
	CONSTRAINT ck_su_kien_do_vung_nguon_hieu_chuan CHECK (nguon_hieu_chuan IN ('NONE', 'UNKNOWN', 'MANUAL', 'DICOM')),
	CONSTRAINT uq_su_kien_do_vung_phien_ban UNIQUE (dot_gan_vung_id, vung_id, nhan, phien_ban_do),
	CONSTRAINT ck_su_kien_do_vung_nhan CHECK (nhan IN ('D1', 'D2')),
	CONSTRAINT ck_su_kien_do_vung_duong_kinh CHECK (typeof(duong_kinh_pixel) IN ('integer', 'real') AND duong_kinh_pixel >= 0 AND duong_kinh_pixel <= 1.7976931348623157e308 AND (duong_kinh_mm IS NULL OR (typeof(duong_kinh_mm) IN ('integer', 'real') AND duong_kinh_mm >= 0 AND duong_kinh_mm <= 1.7976931348623157e308)))
);

CREATE INDEX ix_hang_doi_xoa_tep_duong_dan_tuong_doi ON hang_doi_xoa_tep (duong_dan_tuong_doi);
CREATE INDEX ix_nhat_ky_kiem_toan_lich_su_thuc_the ON nhat_ky_kiem_toan (ten_thuc_the, thuc_the_id, tao_luc, nhat_ky_kiem_toan_id);
CREATE INDEX ix_nguoi_dung_co_so_y_te_id ON nguoi_dung (co_so_y_te_id);
CREATE INDEX ix_nguoi_dung_ho_va_ten ON nguoi_dung (ho_va_ten);
CREATE INDEX ix_nguoi_dung_khoa_phong ON nguoi_dung (khoa_phong);
CREATE INDEX ix_nguoi_dung_kich_hoat ON nguoi_dung (kich_hoat);
CREATE INDEX ix_nguoi_dung_tao_luc ON nguoi_dung (tao_luc);
CREATE UNIQUE INDEX uq_nguoi_dung_dinh_danh_google ON nguoi_dung (dinh_danh_google_subject) WHERE dinh_danh_google_subject IS NOT NULL;
CREATE UNIQUE INDEX uq_nguoi_dung_email_thuong ON nguoi_dung (lower(email)) WHERE email IS NOT NULL;
CREATE INDEX ix_benh_nhan_co_so_y_te_id ON benh_nhan (co_so_y_te_id);
CREATE UNIQUE INDEX uq_phan_quyen_nguoi_dung_admin ON phan_quyen_nguoi_dung (vai_tro) WHERE vai_tro = 'ADMIN';
CREATE INDEX ix_yeu_cau_lien_ket_google_nguoi_dung_trang_thai ON yeu_cau_lien_ket_google (nguoi_dung_id, trang_thai);
CREATE INDEX ix_ca_kham_benh_nhan_id ON ca_kham (benh_nhan_id);
CREATE INDEX ix_ca_kham_co_so_bac_si_trang_thai ON ca_kham (co_so_y_te_id, bac_si_phu_trach_id, trang_thai_kham);
CREATE INDEX ix_ca_kham_co_so_trang_thai_tao ON ca_kham (co_so_y_te_id, trang_thai_kham, tao_luc);
CREATE UNIQUE INDEX uq_ca_kham_ma_bam_khoa_luy_thua ON ca_kham (ma_bam_khoa_luy_thua);
CREATE UNIQUE INDEX uq_ca_kham_ma_ca_kham ON ca_kham (ma_ca_kham);
CREATE INDEX ix_dot_danh_gia_ca_kham_tao ON dot_danh_gia (ca_kham_id, tao_luc);
CREATE INDEX ix_hinh_anh_ca_kham_id ON hinh_anh (ca_kham_id);
CREATE UNIQUE INDEX uq_hinh_anh_anh_thay_the ON hinh_anh (anh_thay_the_id) WHERE anh_thay_the_id IS NOT NULL;
CREATE UNIQUE INDEX uq_hinh_anh_ma_bam_khoa_tai_len ON hinh_anh (ma_bam_khoa_tai_len);
CREATE INDEX ix_khoa_ca_kham_het_han_luc ON khoa_ca_kham (het_han_luc);
CREATE INDEX ix_thong_bao_ca_kham_id ON thong_bao (ca_kham_id);
CREATE INDEX ix_thong_bao_nguoi_nhan_doc_luc ON thong_bao (nguoi_nhan_id, doc_luc);
CREATE INDEX ix_ket_qua_ai_hinh_anh_tao ON ket_qua_ai (hinh_anh_id, tao_luc);
CREATE UNIQUE INDEX uq_ket_qua_ai_ma_bam_khoa_luy_thua ON ket_qua_ai (ma_bam_khoa_luy_thua);
CREATE INDEX ix_phien_tuong_tac_ca_kham_id ON phien_tuong_tac (ca_kham_id);
CREATE INDEX ix_phien_tuong_tac_dot_danh_gia_id ON phien_tuong_tac (dot_danh_gia_id);
CREATE INDEX ix_danh_gia_bac_si_id ON danh_gia (bac_si_id);
CREATE INDEX ix_danh_gia_hinh_anh_tao ON danh_gia (hinh_anh_id, tao_luc);
CREATE INDEX ix_su_kien_tuong_tac_nhiem_vu_id ON su_kien_tuong_tac (nhiem_vu_id);
CREATE INDEX ix_dot_gan_vung_danh_gia_id ON dot_gan_vung (danh_gia_id);
CREATE INDEX ix_su_kien_do_vung_dot_gan_vung_id ON su_kien_do_vung (dot_gan_vung_id);
CREATE INDEX ix_su_kien_do_vung_ma_bam_mat_na_sha256 ON su_kien_do_vung (ma_bam_mat_na_sha256);
CREATE INDEX ix_su_kien_do_vung_vung_id ON su_kien_do_vung (vung_id);

CREATE TRIGGER IF NOT EXISTS trg_nhat_ky_kiem_toan_khong_cap_nhat
    BEFORE UPDATE ON nhat_ky_kiem_toan
    BEGIN
        SELECT RAISE(ABORT, 'Audit log entries are immutable and cannot be updated.');
    END;

CREATE TRIGGER IF NOT EXISTS trg_nhat_ky_kiem_toan_khong_xoa
    BEFORE DELETE ON nhat_ky_kiem_toan
    BEGIN
        SELECT RAISE(ABORT, 'Audit log entries are append-only and cannot be deleted.');
    END;

CREATE TRIGGER IF NOT EXISTS trg_nhat_ky_kiem_toan_khong_thay_the
    BEFORE INSERT ON nhat_ky_kiem_toan
    WHEN EXISTS (SELECT 1 FROM nhat_ky_kiem_toan WHERE nhat_ky_kiem_toan_id = NEW.nhat_ky_kiem_toan_id)
    BEGIN
        SELECT RAISE(ABORT, 'Audit log entries cannot be replaced.');
    END;

CREATE TRIGGER IF NOT EXISTS trg_ca_kham_bac_si_phu_trach_them BEFORE INSERT ON ca_kham
    WHEN (NEW.bac_si_phu_trach_id IS NULL OR EXISTS (
        SELECT 1 FROM nguoi_dung u WHERE u.nguoi_dung_id = NEW.bac_si_phu_trach_id
        AND (u.co_so_y_te_id IS NEW.co_so_y_te_id) AND u.kich_hoat = 1
        AND EXISTS (SELECT 1 FROM phan_quyen_nguoi_dung g WHERE g.nguoi_dung_id = u.nguoi_dung_id AND g.vai_tro = 'DOCTOR')
    )) IS NOT TRUE
    BEGIN SELECT RAISE(ABORT, 'Clinical integrity: ca_kham.bac_si_phu_trach'); END;

CREATE TRIGGER IF NOT EXISTS trg_ca_kham_bac_si_phu_trach_sua BEFORE UPDATE OF bac_si_phu_trach_id, co_so_y_te_id ON ca_kham
    WHEN (OLD.bac_si_phu_trach_id IS NOT NEW.bac_si_phu_trach_id OR OLD.co_so_y_te_id IS NOT NEW.co_so_y_te_id)
    AND (NEW.bac_si_phu_trach_id IS NULL OR EXISTS (
        SELECT 1 FROM nguoi_dung u WHERE u.nguoi_dung_id = NEW.bac_si_phu_trach_id
        AND (u.co_so_y_te_id IS NEW.co_so_y_te_id) AND u.kich_hoat = 1
        AND EXISTS (SELECT 1 FROM phan_quyen_nguoi_dung g WHERE g.nguoi_dung_id = u.nguoi_dung_id AND g.vai_tro = 'DOCTOR')
    )) IS NOT TRUE
    BEGIN SELECT RAISE(ABORT, 'Clinical integrity: ca_kham.bac_si_phu_trach'); END;

CREATE TRIGGER IF NOT EXISTS trg_benh_nhan_nguoi_tiep_nhan_them BEFORE INSERT ON benh_nhan
    WHEN (NEW.nguoi_tiep_nhan_id IS NULL OR EXISTS (
        SELECT 1 FROM nguoi_dung u WHERE u.nguoi_dung_id = NEW.nguoi_tiep_nhan_id
        AND (u.co_so_y_te_id IS NEW.co_so_y_te_id) AND u.kich_hoat = 1
        AND EXISTS (SELECT 1 FROM phan_quyen_nguoi_dung g WHERE g.nguoi_dung_id = u.nguoi_dung_id AND g.vai_tro = 'DOCTOR')
    )) IS NOT TRUE
    BEGIN SELECT RAISE(ABORT, 'Clinical integrity: benh_nhan.nguoi_tiep_nhan'); END;

CREATE TRIGGER IF NOT EXISTS trg_benh_nhan_nguoi_tiep_nhan_sua BEFORE UPDATE OF nguoi_tiep_nhan_id, co_so_y_te_id ON benh_nhan
    WHEN (OLD.nguoi_tiep_nhan_id IS NOT NEW.nguoi_tiep_nhan_id OR OLD.co_so_y_te_id IS NOT NEW.co_so_y_te_id)
    AND (NEW.nguoi_tiep_nhan_id IS NULL OR EXISTS (
        SELECT 1 FROM nguoi_dung u WHERE u.nguoi_dung_id = NEW.nguoi_tiep_nhan_id
        AND (u.co_so_y_te_id IS NEW.co_so_y_te_id) AND u.kich_hoat = 1
        AND EXISTS (SELECT 1 FROM phan_quyen_nguoi_dung g WHERE g.nguoi_dung_id = u.nguoi_dung_id AND g.vai_tro = 'DOCTOR')
    )) IS NOT TRUE
    BEGIN SELECT RAISE(ABORT, 'Clinical integrity: benh_nhan.nguoi_tiep_nhan'); END;

CREATE TRIGGER IF NOT EXISTS trg_danh_gia_bac_si_them BEFORE INSERT ON danh_gia
    WHEN (EXISTS (
        SELECT 1 FROM nguoi_dung u WHERE u.nguoi_dung_id = NEW.bac_si_id
        AND (u.co_so_y_te_id IS (SELECT v.co_so_y_te_id FROM ca_kham v JOIN hinh_anh i ON i.ca_kham_id = v.ca_kham_id WHERE i.hinh_anh_id = NEW.hinh_anh_id))
        AND u.kich_hoat = 1
        AND EXISTS (SELECT 1 FROM phan_quyen_nguoi_dung g WHERE g.nguoi_dung_id = u.nguoi_dung_id AND g.vai_tro = 'DOCTOR')
    )) IS NOT TRUE
    BEGIN SELECT RAISE(ABORT, 'Clinical integrity: danh_gia.bac_si'); END;

CREATE TRIGGER IF NOT EXISTS trg_ca_kham_da_khoa_hinh_anh_them BEFORE INSERT ON hinh_anh
    WHEN EXISTS (SELECT 1 FROM ca_kham v WHERE v.ca_kham_id = NEW.ca_kham_id AND (v.trang_thai_kham = 'COMPLETED' OR v.trang_thai_bao_cao IN ('SIGNED_PRELIM', 'APPROVED', 'LOCKED')))
    BEGIN SELECT RAISE(ABORT, 'Finalized cases cannot receive new images.'); END;

CREATE TRIGGER IF NOT EXISTS trg_ca_kham_da_khoa_hinh_anh_xoa BEFORE DELETE ON hinh_anh
    WHEN EXISTS (SELECT 1 FROM ca_kham v WHERE v.ca_kham_id = OLD.ca_kham_id AND (v.trang_thai_kham = 'COMPLETED' OR v.trang_thai_bao_cao IN ('SIGNED_PRELIM', 'APPROVED', 'LOCKED')))
    BEGIN SELECT RAISE(ABORT, 'Images from finalized cases cannot be deleted.'); END;

CREATE TRIGGER IF NOT EXISTS trg_ca_kham_da_khoa_danh_gia_them BEFORE INSERT ON danh_gia
    WHEN EXISTS (SELECT 1 FROM ca_kham v JOIN hinh_anh i ON i.ca_kham_id = v.ca_kham_id WHERE i.hinh_anh_id = NEW.hinh_anh_id AND (v.trang_thai_kham = 'COMPLETED' OR v.trang_thai_bao_cao IN ('SIGNED_PRELIM', 'APPROVED', 'LOCKED')))
    BEGIN SELECT RAISE(ABORT, 'Finalized cases cannot receive new reviews.'); END;

CREATE TRIGGER IF NOT EXISTS trg_dot_gan_vung_ban_chup_bat_bien BEFORE UPDATE ON dot_gan_vung
    BEGIN SELECT RAISE(ABORT, 'Region assignment snapshots are immutable.'); END;

CREATE TRIGGER IF NOT EXISTS trg_dot_gan_vung_ban_chup_khong_thay_the BEFORE INSERT ON dot_gan_vung
    WHEN EXISTS (SELECT 1 FROM dot_gan_vung WHERE dot_gan_vung_id = NEW.dot_gan_vung_id)
    BEGIN SELECT RAISE(ABORT, 'Existing region assignment snapshots cannot be replaced.'); END;

CREATE TRIGGER IF NOT EXISTS trg_danh_gia_hinh_anh_bat_bien BEFORE UPDATE OF hinh_anh_id ON danh_gia
    WHEN OLD.hinh_anh_id IS NOT NEW.hinh_anh_id
    AND EXISTS (SELECT 1 FROM dot_gan_vung b WHERE b.danh_gia_id = OLD.danh_gia_id)
    BEGIN SELECT RAISE(ABORT, 'A review with a region assignment cannot change images.'); END;

CREATE TRIGGER IF NOT EXISTS trg_hinh_anh_toi_da_hai_anh_them BEFORE INSERT ON hinh_anh
    WHEN NEW.anh_thay_the_id IS NULL AND (
        SELECT COUNT(*) FROM hinh_anh AS current_image
        WHERE current_image.ca_kham_id = NEW.ca_kham_id
        AND NOT EXISTS (
            SELECT 1 FROM hinh_anh AS replacement
            WHERE replacement.anh_thay_the_id = current_image.hinh_anh_id
        )
    ) >= 2
    BEGIN SELECT RAISE(ABORT, 'A visit may contain at most two active images.'); END;

CREATE TRIGGER IF NOT EXISTS trg_hinh_anh_thay_the_hop_le_them BEFORE INSERT ON hinh_anh
    WHEN NEW.anh_thay_the_id IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM hinh_anh AS replaced
        WHERE replaced.hinh_anh_id = NEW.anh_thay_the_id
          AND replaced.ca_kham_id = NEW.ca_kham_id
          AND replaced.trang_thai_chat_luong = 'NEEDS_REUPLOAD'
          AND NOT EXISTS (
              SELECT 1 FROM hinh_anh AS prior_replacement
              WHERE prior_replacement.anh_thay_the_id = replaced.hinh_anh_id
          )
    )
    BEGIN
        SELECT RAISE(ABORT, 'Replacement must target an unreplaced NEEDS_REUPLOAD image in the same visit.');
    END;

CREATE TRIGGER IF NOT EXISTS trg_hinh_anh_quan_he_bat_bien_sua
    BEFORE UPDATE OF ca_kham_id, anh_thay_the_id ON hinh_anh
    WHEN NEW.ca_kham_id IS NOT OLD.ca_kham_id
      OR NEW.anh_thay_the_id IS NOT OLD.anh_thay_the_id
    BEGIN
        SELECT RAISE(ABORT, 'Image visit and replacement lineage are immutable.');
    END;

CREATE TRIGGER IF NOT EXISTS trg_su_kien_tuong_tac_ca_kham_khop_them
    BEFORE INSERT ON su_kien_tuong_tac
    WHEN NOT EXISTS (
        SELECT 1 FROM phien_tuong_tac AS phien
        JOIN hinh_anh AS anh ON anh.ca_kham_id = phien.ca_kham_id
        WHERE phien.phien_tuong_tac_id = NEW.phien_tuong_tac_id
          AND anh.hinh_anh_id = NEW.hinh_anh_id
    )
    BEGIN SELECT RAISE(ABORT, 'HITL image must belong to the session visit.'); END;

CREATE TRIGGER IF NOT EXISTS trg_su_kien_tuong_tac_ca_kham_khop_sua
    BEFORE UPDATE OF phien_tuong_tac_id, hinh_anh_id ON su_kien_tuong_tac
    WHEN NOT EXISTS (
        SELECT 1 FROM phien_tuong_tac AS phien
        JOIN hinh_anh AS anh ON anh.ca_kham_id = phien.ca_kham_id
        WHERE phien.phien_tuong_tac_id = NEW.phien_tuong_tac_id
          AND anh.hinh_anh_id = NEW.hinh_anh_id
    )
    BEGIN SELECT RAISE(ABORT, 'HITL image must belong to the session visit.'); END;

CREATE TRIGGER IF NOT EXISTS trg_phien_tuong_tac_ca_kham_bat_bien_sua
    BEFORE UPDATE OF ca_kham_id ON phien_tuong_tac
    WHEN EXISTS (
        SELECT 1 FROM su_kien_tuong_tac AS su_kien
        JOIN hinh_anh AS anh ON anh.hinh_anh_id = su_kien.hinh_anh_id
        WHERE su_kien.phien_tuong_tac_id = OLD.phien_tuong_tac_id
          AND anh.ca_kham_id <> NEW.ca_kham_id
    )
    BEGIN SELECT RAISE(ABORT, 'HITL session visit is referenced by events.'); END;

CREATE TRIGGER IF NOT EXISTS trg_danh_gia_bac_si_dung_co_so_sua BEFORE UPDATE OF bac_si_id, hinh_anh_id ON danh_gia WHEN (EXISTS (
        SELECT 1 FROM nguoi_dung u JOIN phan_quyen_nguoi_dung g ON g.nguoi_dung_id = u.nguoi_dung_id
        WHERE u.nguoi_dung_id = NEW.bac_si_id AND u.co_so_y_te_id IS (SELECT co_so_y_te_id FROM ca_kham WHERE ca_kham_id = (SELECT ca_kham_id FROM hinh_anh WHERE hinh_anh_id = NEW.hinh_anh_id))
          AND u.kich_hoat = 1 AND g.vai_tro = 'DOCTOR'
    )) IS NOT TRUE BEGIN SELECT RAISE(ABORT, 'Clinical integrity: reviews_reviewer'); END;

CREATE TRIGGER IF NOT EXISTS trg_danh_gia_nguoi_xac_nhan_dung_ca_sua BEFORE UPDATE OF nguoi_xac_nhan_ground_truth_id, hinh_anh_id ON danh_gia WHEN (NEW.nguoi_xac_nhan_ground_truth_id IS NULL OR (
             EXISTS (
        SELECT 1 FROM nguoi_dung u JOIN phan_quyen_nguoi_dung g ON g.nguoi_dung_id = u.nguoi_dung_id
        WHERE u.nguoi_dung_id = NEW.nguoi_xac_nhan_ground_truth_id AND u.co_so_y_te_id IS (SELECT co_so_y_te_id FROM ca_kham WHERE ca_kham_id = (SELECT ca_kham_id FROM hinh_anh WHERE hinh_anh_id = NEW.hinh_anh_id))
          AND u.kich_hoat = 1 AND g.vai_tro = 'DOCTOR'
    )
             AND NEW.nguoi_xac_nhan_ground_truth_id = (
                 SELECT bac_si_phu_trach_id FROM ca_kham WHERE ca_kham_id = (SELECT ca_kham_id FROM hinh_anh WHERE hinh_anh_id = NEW.hinh_anh_id)
             ))) IS NOT TRUE BEGIN SELECT RAISE(ABORT, 'Clinical integrity: reviews_confirmation'); END;

CREATE TRIGGER IF NOT EXISTS trg_danh_gia_nguoi_xac_nhan_dung_ca_them BEFORE INSERT ON danh_gia WHEN (NEW.nguoi_xac_nhan_ground_truth_id IS NULL OR (
             EXISTS (
        SELECT 1 FROM nguoi_dung u JOIN phan_quyen_nguoi_dung g ON g.nguoi_dung_id = u.nguoi_dung_id
        WHERE u.nguoi_dung_id = NEW.nguoi_xac_nhan_ground_truth_id AND u.co_so_y_te_id IS (SELECT co_so_y_te_id FROM ca_kham WHERE ca_kham_id = (SELECT ca_kham_id FROM hinh_anh WHERE hinh_anh_id = NEW.hinh_anh_id))
          AND u.kich_hoat = 1 AND g.vai_tro = 'DOCTOR'
    )
             AND NEW.nguoi_xac_nhan_ground_truth_id = (
                 SELECT bac_si_phu_trach_id FROM ca_kham WHERE ca_kham_id = (SELECT ca_kham_id FROM hinh_anh WHERE hinh_anh_id = NEW.hinh_anh_id)
             ))) IS NOT TRUE BEGIN SELECT RAISE(ABORT, 'Clinical integrity: reviews_confirmation'); END;

CREATE TRIGGER IF NOT EXISTS trg_thong_bao_nguoi_nhan_dung_co_so_sua BEFORE UPDATE OF nguoi_nhan_id, ca_kham_id ON thong_bao WHEN (NEW.ca_kham_id IS NULL OR EXISTS (
             SELECT 1 FROM nguoi_dung WHERE nguoi_dung_id = NEW.nguoi_nhan_id
             AND co_so_y_te_id IS (SELECT co_so_y_te_id FROM ca_kham WHERE ca_kham_id = NEW.ca_kham_id)
         )) IS NOT TRUE BEGIN SELECT RAISE(ABORT, 'Clinical integrity: notifications_scope'); END;

CREATE TRIGGER IF NOT EXISTS trg_thong_bao_nguoi_nhan_dung_co_so_them BEFORE INSERT ON thong_bao WHEN (NEW.ca_kham_id IS NULL OR EXISTS (
             SELECT 1 FROM nguoi_dung WHERE nguoi_dung_id = NEW.nguoi_nhan_id
             AND co_so_y_te_id IS (SELECT co_so_y_te_id FROM ca_kham WHERE ca_kham_id = NEW.ca_kham_id)
         )) IS NOT TRUE BEGIN SELECT RAISE(ABORT, 'Clinical integrity: notifications_scope'); END;

CREATE TRIGGER IF NOT EXISTS trg_khoa_ca_kham_chu_so_huu_va_thoi_han_sua BEFORE UPDATE OF nguoi_so_huu_id, ca_kham_id, khoa_luc, het_han_luc ON khoa_ca_kham WHEN (EXISTS (
        SELECT 1 FROM nguoi_dung u JOIN phan_quyen_nguoi_dung g ON g.nguoi_dung_id = u.nguoi_dung_id
        WHERE u.nguoi_dung_id = NEW.nguoi_so_huu_id AND u.co_so_y_te_id IS (SELECT co_so_y_te_id FROM ca_kham WHERE ca_kham_id = NEW.ca_kham_id)
          AND u.kich_hoat = 1 AND g.vai_tro = 'DOCTOR'
    )
             AND julianday(NEW.het_han_luc) > julianday(NEW.khoa_luc)) IS NOT TRUE BEGIN SELECT RAISE(ABORT, 'Clinical integrity: case_leases_scope'); END;

CREATE TRIGGER IF NOT EXISTS trg_khoa_ca_kham_chu_so_huu_va_thoi_han_them BEFORE INSERT ON khoa_ca_kham WHEN (EXISTS (
        SELECT 1 FROM nguoi_dung u JOIN phan_quyen_nguoi_dung g ON g.nguoi_dung_id = u.nguoi_dung_id
        WHERE u.nguoi_dung_id = NEW.nguoi_so_huu_id AND u.co_so_y_te_id IS (SELECT co_so_y_te_id FROM ca_kham WHERE ca_kham_id = NEW.ca_kham_id)
          AND u.kich_hoat = 1 AND g.vai_tro = 'DOCTOR'
    )
             AND julianday(NEW.het_han_luc) > julianday(NEW.khoa_luc)) IS NOT TRUE BEGIN SELECT RAISE(ABORT, 'Clinical integrity: case_leases_scope'); END;

CREATE TRIGGER IF NOT EXISTS trg_phien_tuong_tac_nguoi_thao_tac_va_dot_danh_gia_sua BEFORE UPDATE OF nguoi_thao_tac_id, ca_kham_id, dot_danh_gia_id ON phien_tuong_tac WHEN (EXISTS (
        SELECT 1 FROM nguoi_dung u JOIN phan_quyen_nguoi_dung g ON g.nguoi_dung_id = u.nguoi_dung_id
        WHERE u.nguoi_dung_id = NEW.nguoi_thao_tac_id AND u.co_so_y_te_id IS (SELECT co_so_y_te_id FROM ca_kham WHERE ca_kham_id = NEW.ca_kham_id)
          AND u.kich_hoat = 1 AND g.vai_tro = 'DOCTOR'
    )
             AND (NEW.dot_danh_gia_id IS NULL OR EXISTS (
                 SELECT 1 FROM dot_danh_gia b WHERE b.dot_danh_gia_id = NEW.dot_danh_gia_id
                 AND b.ca_kham_id = NEW.ca_kham_id
             ))) IS NOT TRUE BEGIN SELECT RAISE(ABORT, 'Clinical integrity: hitl_sessions_scope'); END;

CREATE TRIGGER IF NOT EXISTS trg_phien_tuong_tac_nguoi_thao_tac_va_dot_danh_gia_them BEFORE INSERT ON phien_tuong_tac WHEN (EXISTS (
        SELECT 1 FROM nguoi_dung u JOIN phan_quyen_nguoi_dung g ON g.nguoi_dung_id = u.nguoi_dung_id
        WHERE u.nguoi_dung_id = NEW.nguoi_thao_tac_id AND u.co_so_y_te_id IS (SELECT co_so_y_te_id FROM ca_kham WHERE ca_kham_id = NEW.ca_kham_id)
          AND u.kich_hoat = 1 AND g.vai_tro = 'DOCTOR'
    )
             AND (NEW.dot_danh_gia_id IS NULL OR EXISTS (
                 SELECT 1 FROM dot_danh_gia b WHERE b.dot_danh_gia_id = NEW.dot_danh_gia_id
                 AND b.ca_kham_id = NEW.ca_kham_id
             ))) IS NOT TRUE BEGIN SELECT RAISE(ABORT, 'Clinical integrity: hitl_sessions_scope'); END;

CREATE TRIGGER IF NOT EXISTS trg_su_kien_tuong_tac_nguoi_thao_tac_hop_le_sua BEFORE UPDATE OF nguoi_thao_tac_id, phien_tuong_tac_id, loai_su_kien ON su_kien_tuong_tac WHEN (EXISTS (
        SELECT 1 FROM phien_tuong_tac s
        WHERE s.phien_tuong_tac_id = NEW.phien_tuong_tac_id
          AND (
            (NEW.nguoi_thao_tac_id = s.nguoi_thao_tac_id AND EXISTS (
        SELECT 1 FROM nguoi_dung u JOIN phan_quyen_nguoi_dung g ON g.nguoi_dung_id = u.nguoi_dung_id
        WHERE u.nguoi_dung_id = NEW.nguoi_thao_tac_id AND u.co_so_y_te_id IS (SELECT co_so_y_te_id FROM ca_kham WHERE ca_kham_id = s.ca_kham_id)
          AND u.kich_hoat = 1 AND g.vai_tro = 'DOCTOR'
    ))
            OR (NEW.loai_su_kien = 'CONFIRM_SUCCEEDED' AND EXISTS (
                SELECT 1 FROM nguoi_dung u JOIN phan_quyen_nguoi_dung g ON g.nguoi_dung_id = u.nguoi_dung_id
                WHERE u.nguoi_dung_id = NEW.nguoi_thao_tac_id AND u.kich_hoat = 1 AND g.vai_tro = 'ADMIN'
            ))
          )
    )) IS NOT TRUE BEGIN SELECT RAISE(ABORT, 'Clinical integrity: hitl_events_scope'); END;

CREATE TRIGGER IF NOT EXISTS trg_su_kien_tuong_tac_nguoi_thao_tac_hop_le_them BEFORE INSERT ON su_kien_tuong_tac WHEN (EXISTS (
        SELECT 1 FROM phien_tuong_tac s
        WHERE s.phien_tuong_tac_id = NEW.phien_tuong_tac_id
          AND (
            (NEW.nguoi_thao_tac_id = s.nguoi_thao_tac_id AND EXISTS (
        SELECT 1 FROM nguoi_dung u JOIN phan_quyen_nguoi_dung g ON g.nguoi_dung_id = u.nguoi_dung_id
        WHERE u.nguoi_dung_id = NEW.nguoi_thao_tac_id AND u.co_so_y_te_id IS (SELECT co_so_y_te_id FROM ca_kham WHERE ca_kham_id = s.ca_kham_id)
          AND u.kich_hoat = 1 AND g.vai_tro = 'DOCTOR'
    ))
            OR (NEW.loai_su_kien = 'CONFIRM_SUCCEEDED' AND EXISTS (
                SELECT 1 FROM nguoi_dung u JOIN phan_quyen_nguoi_dung g ON g.nguoi_dung_id = u.nguoi_dung_id
                WHERE u.nguoi_dung_id = NEW.nguoi_thao_tac_id AND u.kich_hoat = 1 AND g.vai_tro = 'ADMIN'
            ))
          )
    )) IS NOT TRUE BEGIN SELECT RAISE(ABORT, 'Clinical integrity: hitl_events_scope'); END;

CREATE TRIGGER IF NOT EXISTS trg_nguoi_dung_co_so_nhat_quan_sua BEFORE UPDATE OF co_so_y_te_id ON nguoi_dung WHEN (NEW.co_so_y_te_id IS OLD.co_so_y_te_id OR NOT (EXISTS (SELECT 1 FROM ca_kham WHERE bac_si_phu_trach_id = OLD.nguoi_dung_id) OR EXISTS (SELECT 1 FROM benh_nhan WHERE nguoi_tiep_nhan_id = OLD.nguoi_dung_id) OR EXISTS (SELECT 1 FROM danh_gia WHERE bac_si_id = OLD.nguoi_dung_id) OR EXISTS (SELECT 1 FROM danh_gia WHERE nguoi_xac_nhan_ground_truth_id = OLD.nguoi_dung_id) OR EXISTS (SELECT 1 FROM khoa_ca_kham WHERE nguoi_so_huu_id = OLD.nguoi_dung_id) OR EXISTS (SELECT 1 FROM thong_bao WHERE nguoi_nhan_id = OLD.nguoi_dung_id) OR EXISTS (SELECT 1 FROM phien_tuong_tac WHERE nguoi_thao_tac_id = OLD.nguoi_dung_id) OR EXISTS (SELECT 1 FROM su_kien_tuong_tac WHERE nguoi_thao_tac_id = OLD.nguoi_dung_id) OR EXISTS (SELECT 1 FROM dot_danh_gia WHERE nguoi_thao_tac_id = OLD.nguoi_dung_id) OR EXISTS (SELECT 1 FROM dot_gan_vung WHERE nguoi_thao_tac_id = OLD.nguoi_dung_id) OR EXISTS (SELECT 1 FROM su_kien_do_vung WHERE nguoi_thao_tac_id = OLD.nguoi_dung_id))) IS NOT TRUE BEGIN SELECT RAISE(ABORT, 'Clinical integrity: users_linked_scope'); END;

CREATE TRIGGER IF NOT EXISTS trg_ca_kham_dieu_kien_hoan_tat_sua BEFORE UPDATE OF trang_thai_kham, trang_thai_bao_cao, benh_nhan_id, bac_si_phu_trach_id, ben_buong_trung ON ca_kham WHEN (NOT (NEW.trang_thai_kham = 'COMPLETED' OR NEW.trang_thai_bao_cao IN ('SIGNED_PRELIM', 'APPROVED', 'LOCKED'))
                OR ((NEW.benh_nhan_id IS NOT NULL
        AND EXISTS (
        SELECT 1 FROM nguoi_dung u JOIN phan_quyen_nguoi_dung g ON g.nguoi_dung_id = u.nguoi_dung_id
        WHERE u.nguoi_dung_id = NEW.bac_si_phu_trach_id AND u.co_so_y_te_id IS NEW.co_so_y_te_id
          AND u.kich_hoat = 1 AND g.vai_tro = 'DOCTOR'
    )
        AND NEW.trang_thai_bao_cao IN ('REVIEWED', 'SIGNED_PRELIM', 'APPROVED', 'LOCKED')
        AND (NEW.trang_thai_bao_cao <> 'LOCKED' OR NEW.trang_thai_kham = 'COMPLETED')
        AND EXISTS (SELECT 1 FROM hinh_anh i WHERE i.ca_kham_id = NEW.ca_kham_id AND NOT EXISTS (
        SELECT 1 FROM hinh_anh replacement WHERE replacement.anh_thay_the_id = i.hinh_anh_id
    ))
        AND (NEW.ben_buong_trung <> 'BOTH' OR 2 = (
            SELECT COUNT(DISTINCT i.ben_ton_thuong) FROM hinh_anh i
            WHERE i.ca_kham_id = NEW.ca_kham_id AND NOT EXISTS (
        SELECT 1 FROM hinh_anh replacement WHERE replacement.anh_thay_the_id = i.hinh_anh_id
    ) AND i.ben_ton_thuong IN ('L', 'R')
        ))
        AND NOT EXISTS (
            SELECT 1 FROM hinh_anh i WHERE i.ca_kham_id = NEW.ca_kham_id AND NOT EXISTS (
        SELECT 1 FROM hinh_anh replacement WHERE replacement.anh_thay_the_id = i.hinh_anh_id
    )
              AND (i.trang_thai_chat_luong IN ('NEEDS_REUPLOAD','REJECTED') OR NOT EXISTS (
                SELECT 1 FROM danh_gia r JOIN nguoi_dung reviewer ON reviewer.nguoi_dung_id = r.bac_si_id
                WHERE r.danh_gia_id = (SELECT newest.danh_gia_id FROM danh_gia newest
        WHERE newest.hinh_anh_id = i.hinh_anh_id ORDER BY newest.tao_luc DESC, newest.danh_gia_id DESC LIMIT 1) AND (r.bac_si_id IS NOT NULL
        AND json_type(r.mat_na_rle_xac_nhan) IN ('object', 'array')
        AND (r.phan_hoi_hitl_json IS NULL OR json_type(r.phan_hoi_hitl_json) = 'null'
            OR (json_type(r.phan_hoi_hitl_json) = 'object' AND (
                json_type(r.phan_hoi_hitl_json, '$.review_status') IS NULL
                OR json_extract(r.phan_hoi_hitl_json, '$.review_status') IS 'COMPLETED'
            ))))
                  AND reviewer.co_so_y_te_id IS NEW.co_so_y_te_id
            ))
        )) AND (NEW.trang_thai_bao_cao NOT IN ('SIGNED_PRELIM', 'APPROVED')
        OR (NEW.trang_thai_bao_cao IS OLD.trang_thai_bao_cao
            AND NEW.benh_nhan_id IS OLD.benh_nhan_id
            AND NEW.bac_si_phu_trach_id IS OLD.bac_si_phu_trach_id
            AND NEW.ben_buong_trung IS OLD.ben_buong_trung)
        OR EXISTS (
            SELECT 1 FROM nhat_ky_kiem_toan a
            WHERE a.nhat_ky_kiem_toan_id = (
                SELECT b.nhat_ky_kiem_toan_id FROM nhat_ky_kiem_toan b
                WHERE b.ten_thuc_the = 'study' AND b.thuc_the_id = NEW.ca_kham_id
                    AND b.loai_hanh_dong = 'CLINICAL_CASE_SIGNOFF'
                ORDER BY b.tao_luc DESC, b.nhat_ky_kiem_toan_id DESC LIMIT 1
            )
            AND json_extract(a.chi_tiet_json, '$.status') = NEW.trang_thai_bao_cao
            AND json_extract(a.chi_tiet_json, '$.digest_version') = 2
            AND json_extract(a.chi_tiet_json, '$.review_revision') IS NEW.phien_ban_danh_gia
            AND json_extract(a.chi_tiet_json, '$.patient_id') IS NEW.benh_nhan_id
            AND json_extract(a.chi_tiet_json, '$.facility_id') IS NEW.co_so_y_te_id
            AND json_extract(a.chi_tiet_json, '$.doctor_id') = a.nguoi_thao_tac_id
            AND EXISTS (
        SELECT 1 FROM nguoi_dung u JOIN phan_quyen_nguoi_dung g ON g.nguoi_dung_id = u.nguoi_dung_id
        WHERE u.nguoi_dung_id = a.nguoi_thao_tac_id AND u.co_so_y_te_id IS NEW.co_so_y_te_id
          AND u.kich_hoat = 1 AND g.vai_tro = 'DOCTOR'
    )
            AND length(trim(json_extract(a.chi_tiet_json, '$.conclusion'))) > 0
            AND length(json_extract(a.chi_tiet_json, '$.signoff_digest')) = 64
        )))) IS NOT TRUE BEGIN SELECT RAISE(ABORT, 'Clinical integrity: visits.final_state'); END;

CREATE TRIGGER IF NOT EXISTS trg_ca_kham_phien_ban_tang_dan_sua BEFORE UPDATE OF phien_ban_danh_gia ON ca_kham WHEN (NEW.phien_ban_danh_gia >= OLD.phien_ban_danh_gia) IS NOT TRUE BEGIN SELECT RAISE(ABORT, 'Clinical integrity: visits_revision'); END;

CREATE TRIGGER IF NOT EXISTS trg_ca_kham_giu_trang_thai_da_ky_sua BEFORE UPDATE OF trang_thai_kham, trang_thai_bao_cao ON ca_kham WHEN (OLD.trang_thai_bao_cao NOT IN ('SIGNED_PRELIM', 'APPROVED', 'LOCKED')
                   OR (NEW.trang_thai_bao_cao IN ('SIGNED_PRELIM', 'APPROVED', 'LOCKED')
                     AND NOT (OLD.trang_thai_bao_cao IN ('APPROVED', 'LOCKED') AND NEW.trang_thai_bao_cao = 'SIGNED_PRELIM')
                     AND NOT (OLD.trang_thai_bao_cao = 'LOCKED' AND NEW.trang_thai_bao_cao <> 'LOCKED')
                     AND NOT (OLD.trang_thai_kham = 'COMPLETED' AND NEW.trang_thai_kham <> 'COMPLETED'))) IS NOT TRUE BEGIN SELECT RAISE(ABORT, 'Clinical integrity: visits_signed_state'); END;

CREATE TRIGGER IF NOT EXISTS trg_ca_kham_tuoi_hop_le_them BEFORE INSERT ON ca_kham WHEN (NEW.tuoi_benh_nhan IS NULL OR (
        (CASE WHEN substr(NEW.tuoi_benh_nhan, -5) = ' tuổi'
        THEN substr(NEW.tuoi_benh_nhan, 1, length(NEW.tuoi_benh_nhan) - 5) ELSE CAST(NEW.tuoi_benh_nhan AS TEXT) END) <> '' AND (CASE WHEN substr(NEW.tuoi_benh_nhan, -5) = ' tuổi'
        THEN substr(NEW.tuoi_benh_nhan, 1, length(NEW.tuoi_benh_nhan) - 5) ELSE CAST(NEW.tuoi_benh_nhan AS TEXT) END) NOT GLOB '*[^0-9]*' AND CAST((CASE WHEN substr(NEW.tuoi_benh_nhan, -5) = ' tuổi'
        THEN substr(NEW.tuoi_benh_nhan, 1, length(NEW.tuoi_benh_nhan) - 5) ELSE CAST(NEW.tuoi_benh_nhan AS TEXT) END) AS INTEGER) BETWEEN 0 AND 150
    )) IS NOT TRUE BEGIN SELECT RAISE(ABORT, 'Clinical integrity: visits_age'); END;

CREATE TRIGGER IF NOT EXISTS trg_hinh_anh_khoang_cach_pixel_hop_le_them BEFORE INSERT ON hinh_anh WHEN (NEW.khoang_cach_pixel_mm IS NULL OR (
        typeof(NEW.khoang_cach_pixel_mm) IN ('integer', 'real') AND NEW.khoang_cach_pixel_mm > 0
        AND NEW.khoang_cach_pixel_mm <= 1.7976931348623157e308
    )) IS NOT TRUE BEGIN SELECT RAISE(ABORT, 'Clinical integrity: images_spacing'); END;

CREATE TRIGGER IF NOT EXISTS trg_ca_kham_tuoi_hop_le_sua BEFORE UPDATE OF tuoi_benh_nhan ON ca_kham WHEN (NEW.tuoi_benh_nhan IS NULL OR (
        (CASE WHEN substr(NEW.tuoi_benh_nhan, -5) = ' tuổi'
        THEN substr(NEW.tuoi_benh_nhan, 1, length(NEW.tuoi_benh_nhan) - 5) ELSE CAST(NEW.tuoi_benh_nhan AS TEXT) END) <> '' AND (CASE WHEN substr(NEW.tuoi_benh_nhan, -5) = ' tuổi'
        THEN substr(NEW.tuoi_benh_nhan, 1, length(NEW.tuoi_benh_nhan) - 5) ELSE CAST(NEW.tuoi_benh_nhan AS TEXT) END) NOT GLOB '*[^0-9]*' AND CAST((CASE WHEN substr(NEW.tuoi_benh_nhan, -5) = ' tuổi'
        THEN substr(NEW.tuoi_benh_nhan, 1, length(NEW.tuoi_benh_nhan) - 5) ELSE CAST(NEW.tuoi_benh_nhan AS TEXT) END) AS INTEGER) BETWEEN 0 AND 150
    )) IS NOT TRUE BEGIN SELECT RAISE(ABORT, 'Clinical integrity: visits_age'); END;

CREATE TRIGGER IF NOT EXISTS trg_hinh_anh_khoang_cach_pixel_hop_le_sua BEFORE UPDATE OF khoang_cach_pixel_mm ON hinh_anh WHEN (NEW.khoang_cach_pixel_mm IS NULL OR (
        typeof(NEW.khoang_cach_pixel_mm) IN ('integer', 'real') AND NEW.khoang_cach_pixel_mm > 0
        AND NEW.khoang_cach_pixel_mm <= 1.7976931348623157e308
    )) IS NOT TRUE BEGIN SELECT RAISE(ABORT, 'Clinical integrity: images_spacing'); END;

CREATE TRIGGER IF NOT EXISTS trg_danh_gia_giu_noi_dung_da_duyet_sua BEFORE UPDATE ON danh_gia WHEN (NOT (EXISTS (
        SELECT 1 FROM ca_kham c JOIN hinh_anh i ON i.ca_kham_id = c.ca_kham_id
        WHERE i.hinh_anh_id IN (OLD.hinh_anh_id, NEW.hinh_anh_id)
          AND (c.trang_thai_kham = 'COMPLETED' OR c.trang_thai_bao_cao IN ('SIGNED_PRELIM', 'APPROVED', 'LOCKED'))
    )) OR NOT (
        NEW.danh_gia_id IS NOT OLD.danh_gia_id OR NEW.hinh_anh_id IS NOT OLD.hinh_anh_id OR NEW.ket_qua_ai_id IS NOT OLD.ket_qua_ai_id OR NEW.bac_si_id IS NOT OLD.bac_si_id OR NEW.hanh_dong_bac_si IS NOT OLD.hanh_dong_bac_si OR NEW.mat_na_rle_xac_nhan IS NOT OLD.mat_na_rle_xac_nhan OR NEW.duong_kinh_lon_nhat_mm IS NOT OLD.duong_kinh_lon_nhat_mm OR NEW.duong_kinh_truc_giao_mm IS NOT OLD.duong_kinh_truc_giao_mm OR NEW.tong_dien_tich_cm2 IS NOT OLD.tong_dien_tich_cm2 OR NEW.loai_ton_thuong IS NOT OLD.loai_ton_thuong OR NEW.ghi_chu_lam_sang IS NOT OLD.ghi_chu_lam_sang OR NEW.thoi_gian_danh_gia_giay IS NOT OLD.thoi_gian_danh_gia_giay OR NEW.tao_luc IS NOT OLD.tao_luc OR json_remove(coalesce(NEW.phan_hoi_hitl_json, '{}'), '$.overlay_qc')
            IS NOT json_remove(coalesce(OLD.phan_hoi_hitl_json, '{}'), '$.overlay_qc')
    )) IS NOT TRUE BEGIN SELECT RAISE(ABORT, 'Clinical integrity: reviews_finalized'); END;
