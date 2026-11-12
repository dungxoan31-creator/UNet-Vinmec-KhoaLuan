-- ============================================================================
-- CƠ SỞ DỮ LIỆU TRẠM LÀM VIỆC AI PHÂN ĐOẠN U BUỒNG TRỨNG & CDSS (VINMEC - NEU)
-- BẢN ĐẶC TẢ TÊN TIẾNG VIỆT 100% - KHỚP 1:1 VỚI SQLAlchemy Database Models
-- Thứ tự bảng được sắp xếp chuẩn TOPOLOGICAL FOREIGN KEY DEPENDENCIES
-- Tuyệt đối không có vai trò TECHNICIAN (Tuân thủ mô hình 2-Actor DOCTOR/ADMIN)
-- Lệnh sinh lại tự động: .\.venv\Scripts\python.exe scripts/generate_schema_tieng_viet.py
-- ============================================================================

-- ============================================================================
-- Bảng: NHAT_KY_KIEM_TOAN /* Codebase Table: audit_logs */
-- ============================================================================
CREATE TABLE NHAT_KY_KIEM_TOAN (
    ma_dinh_danh INTEGER PRIMARY KEY                         /* Codebase: audit_logs.id */,
    ten_thuc_the VARCHAR(50) NOT NULL                        /* Codebase: audit_logs.entity_name */,
    ma_thuc_the VARCHAR(36) NOT NULL                         /* Codebase: audit_logs.entity_id */,
    loai_hanh_dong VARCHAR(50) NOT NULL                      /* Codebase: audit_logs.action_type */,
    ma_nguoi_thao_tac VARCHAR(64) NOT NULL                   /* Codebase: audit_logs.actor_id */,
    chi_tiet_thao_tac_json JSON                              /* Codebase: audit_logs.details */,
    thoi_gian_ghi_nhan DATETIME                              /* Codebase: audit_logs.timestamp */
);

-- ============================================================================
-- Bảng: GIOI_HAN_LUOT_XAC_THUC /* Codebase Table: auth_rate_limits */
-- ============================================================================
CREATE TABLE GIOI_HAN_LUOT_XAC_THUC (
    khoa_chu_the VARCHAR(64) PRIMARY KEY                     /* Codebase: auth_rate_limits.subject_key */,
    thoi_gian_bat_dau_cua_so DATETIME NOT NULL               /* Codebase: auth_rate_limits.window_started_at */,
    so_lan_thu_hien_tai INTEGER NOT NULL                     /* Codebase: auth_rate_limits.attempt_count */
);

-- ============================================================================
-- Bảng: THU_THACH_XAC_THUC_EMAIL /* Codebase Table: email_verification_challenges */
-- ============================================================================
CREATE TABLE THU_THACH_XAC_THUC_EMAIL (
    ma_dinh_danh VARCHAR(36) PRIMARY KEY                     /* Codebase: email_verification_challenges.id */,
    email VARCHAR(254) NOT NULL                              /* Codebase: email_verification_challenges.email */,
    ma_bam_code VARCHAR(64) NOT NULL                         /* Codebase: email_verification_challenges.code_digest */,
    thoi_gian_het_han DATETIME NOT NULL                      /* Codebase: email_verification_challenges.expires_at */,
    so_lan_thu INTEGER NOT NULL                              /* Codebase: email_verification_challenges.attempts */,
    so_lan_gui_lai INTEGER NOT NULL                          /* Codebase: email_verification_challenges.resend_count */,
    thoi_gian_gui_cuoi DATETIME NOT NULL                     /* Codebase: email_verification_challenges.last_sent_at */,
    thoi_diem_tao DATETIME NOT NULL                          /* Codebase: email_verification_challenges.created_at */
);

-- ============================================================================
-- Bảng: CO_SO_Y_TE /* Codebase Table: facilities */
-- ============================================================================
CREATE TABLE CO_SO_Y_TE (
    ma_dinh_danh VARCHAR(36) PRIMARY KEY                     /* Codebase: facilities.id */,
    ma_co_so_viet_tat VARCHAR(32) NOT NULL                   /* Codebase: facilities.facility_code */,
    ten VARCHAR(128) NOT NULL                                /* Codebase: facilities.name */,
    kich_hoat BOOLEAN NOT NULL                               /* Codebase: facilities.is_active */,
    cau_hinh_json JSON                                       /* Codebase: facilities.config */,
    thoi_diem_tao DATETIME                                   /* Codebase: facilities.created_at */
);

-- ============================================================================
-- Bảng: TEP_CHO_XOA /* Codebase Table: pending_file_deletions */
-- ============================================================================
CREATE TABLE TEP_CHO_XOA (
    ma_dinh_danh VARCHAR(36) PRIMARY KEY                     /* Codebase: pending_file_deletions.id */,
    duong_dan_tuong_doi VARCHAR(500) NOT NULL                /* Codebase: pending_file_deletions.relative_path */,
    thoi_diem_tao DATETIME NOT NULL                          /* Codebase: pending_file_deletions.created_at */
);

-- ============================================================================
-- Bảng: CHUOI_SO_PHIEU_KHAM /* Codebase Table: visit_number_sequences */
-- ============================================================================
CREATE TABLE CHUOI_SO_PHIEU_KHAM (
    ma_dinh_danh INTEGER PRIMARY KEY                         /* Codebase: visit_number_sequences.id */,
    gia_tri_tiep_theo INTEGER NOT NULL                       /* Codebase: visit_number_sequences.next_value */
);

-- ============================================================================
-- Bảng: DANH_BA_BENH_NHAN /* Codebase Table: patient_directory */
-- ============================================================================
CREATE TABLE DANH_BA_BENH_NHAN (
    ma_dinh_danh VARCHAR(36) PRIMARY KEY                     /* Codebase: patient_directory.id */,
    ma_co_so VARCHAR(36) NOT NULL REFERENCES CO_SO_Y_TE(ma_dinh_danh) /* Codebase: patient_directory.facility_id */,
    ma_benh_nhan VARCHAR(32)                                 /* Codebase: patient_directory.patient_code */,
    ten_hien_thi VARCHAR(120) NOT NULL                       /* Codebase: patient_directory.display_name */,
    nam_sinh INTEGER                                         /* Codebase: patient_directory.birth_year */,
    phien_ban INTEGER NOT NULL                               /* Codebase: patient_directory.version */,
    kich_hoat BOOLEAN NOT NULL                               /* Codebase: patient_directory.is_active */,
    thoi_diem_tao DATETIME NOT NULL                          /* Codebase: patient_directory.created_at */,
    thoi_gian_cap_nhat DATETIME NOT NULL                     /* Codebase: patient_directory.updated_at */
);

-- ============================================================================
-- Bảng: BENH_NHAN /* Codebase Table: patients */
-- ============================================================================
CREATE TABLE BENH_NHAN (
    ma_dinh_danh VARCHAR(36) PRIMARY KEY                     /* Codebase: patients.id */,
    ma_benh_nhan_an_danh VARCHAR(64) NOT NULL                /* Codebase: patients.anonymized_pid */,
    ma_bam_hmac_pid_nguon VARCHAR(64)                        /* Codebase: patients.source_pid_hmac */,
    ma_bam_hmac_pid_cu VARCHAR(64)                           /* Codebase: patients.legacy_source_pid_hmac */,
    khoa_key_id_hmac VARCHAR(64)                             /* Codebase: patients.pid_hmac_key_id */,
    phien_ban_pham_vi_hmac INTEGER NOT NULL                  /* Codebase: patients.pid_hmac_scope_version */,
    ma_co_so VARCHAR(36) REFERENCES CO_SO_Y_TE(ma_dinh_danh) /* Codebase: patients.facility_id */,
    nhom_tuoi VARCHAR(20)                                    /* Codebase: patients.age_bucket */,
    tinh_trang_man_kinh VARCHAR(20)                          /* Codebase: patients.menopausal_status */,
    thoi_diem_tao DATETIME                                   /* Codebase: patients.created_at */
);

-- ============================================================================
-- Bảng: NGUOI_DUNG /* Codebase Table: users */
-- ============================================================================
CREATE TABLE NGUOI_DUNG (
    ma_dinh_danh VARCHAR(36) PRIMARY KEY                     /* Codebase: users.id */,
    ten_dang_nhap VARCHAR(50) NOT NULL                       /* Codebase: users.username */,
    email VARCHAR(254)                                       /* Codebase: users.email */,
    email_da_xac_thuc BOOLEAN NOT NULL                       /* Codebase: users.email_verified */,
    dinh_danh_google_subject VARCHAR(255)                    /* Codebase: users.google_subject */,
    ma_bam_mat_khau VARCHAR(255)                             /* Codebase: users.password_hash */,
    ho_va_ten VARCHAR(100) NOT NULL                          /* Codebase: users.full_name */,
    vai_tro VARCHAR(20)                                      /* Codebase: users.role */,
    khoa_phong VARCHAR(100)                                  /* Codebase: users.department */,
    tieu_de VARCHAR(50)                                      /* Codebase: users.title */,
    benh_vien VARCHAR(100)                                   /* Codebase: users.hospital */,
    ma_co_so VARCHAR(36) REFERENCES CO_SO_Y_TE(ma_dinh_danh) /* Codebase: users.facility_id */,
    la_quan_tri_vien_toan_cuc BOOLEAN NOT NULL               /* Codebase: users.is_global_admin */,
    anh_dai_dien VARCHAR(255)                                /* Codebase: users.avatar */,
    kich_hoat BOOLEAN                                        /* Codebase: users.is_active */,
    phai_doi_mat_khau BOOLEAN NOT NULL                       /* Codebase: users.must_change_password */,
    phien_ban_token INTEGER                                  /* Codebase: users.token_version */,
    thoi_gian_thu_hoi_token DATETIME                         /* Codebase: users.tokens_revoked_at */,
    thoi_diem_tao DATETIME                                   /* Codebase: users.created_at */
);

-- ============================================================================
-- Bảng: LIEN_KET_GOOGLE_CHO_DUYET /* Codebase Table: pending_google_identity_links */
-- ============================================================================
CREATE TABLE LIEN_KET_GOOGLE_CHO_DUYET (
    ma_dinh_danh VARCHAR(36) PRIMARY KEY                     /* Codebase: pending_google_identity_links.id */,
    ma_nguoi_dung VARCHAR(36) NOT NULL REFERENCES NGUOI_DUNG(ma_dinh_danh) /* Codebase: pending_google_identity_links.user_id */,
    dinh_danh_google_subject VARCHAR(255) NOT NULL           /* Codebase: pending_google_identity_links.google_subject */,
    email VARCHAR(254) NOT NULL                              /* Codebase: pending_google_identity_links.email */,
    trang_thai VARCHAR(16) NOT NULL                          /* Codebase: pending_google_identity_links.status */,
    thoi_diem_tao DATETIME NOT NULL                          /* Codebase: pending_google_identity_links.created_at */,
    thoi_diem_duyet DATETIME                                 /* Codebase: pending_google_identity_links.reviewed_at */,
    ma_nguoi_duyet VARCHAR(36) REFERENCES NGUOI_DUNG(ma_dinh_danh) /* Codebase: pending_google_identity_links.reviewed_by_user_id */
);

-- ============================================================================
-- Bảng: CAP_QUYEN_NGUOI_DUNG /* Codebase Table: user_role_grants */
-- ============================================================================
CREATE TABLE CAP_QUYEN_NGUOI_DUNG (
    ma_dinh_danh VARCHAR(36) PRIMARY KEY                     /* Codebase: user_role_grants.id */,
    ma_nguoi_dung VARCHAR(36) NOT NULL REFERENCES NGUOI_DUNG(ma_dinh_danh) /* Codebase: user_role_grants.user_id */,
    vai_tro VARCHAR(20) NOT NULL                             /* Codebase: user_role_grants.role */,
    thoi_diem_tao DATETIME NOT NULL                          /* Codebase: user_role_grants.created_at */
);

-- ============================================================================
-- Bảng: DOT_KHAM /* Codebase Table: visits */
-- ============================================================================
CREATE TABLE DOT_KHAM (
    ma_dinh_danh VARCHAR(36) PRIMARY KEY                     /* Codebase: visits.id */,
    ma_phieu_kham VARCHAR(32) NOT NULL                       /* Codebase: visits.visit_code */,
    ma_co_so VARCHAR(36) REFERENCES CO_SO_Y_TE(ma_dinh_danh) /* Codebase: visits.facility_id */,
    ma_benh_nhan_an_danh VARCHAR(36) REFERENCES BENH_NHAN(ma_dinh_danh) /* Codebase: visits.patient_id */,
    trang_thai VARCHAR(20) NOT NULL                          /* Codebase: visits.status */,
    bi_khoa BOOLEAN NOT NULL                                 /* Codebase: visits.is_locked */,
    thoi_diem_tao DATETIME                                   /* Codebase: visits.created_at */,
    thoi_gian_cap_nhat DATETIME                              /* Codebase: visits.updated_at */
);

-- ============================================================================
-- Bảng: CA_KHAM_SIEU_AM /* Codebase Table: studies */
-- ============================================================================
CREATE TABLE CA_KHAM_SIEU_AM (
    ma_dinh_danh VARCHAR(36) PRIMARY KEY                     /* Codebase: studies.id */,
    ma_benh_nhan_an_danh VARCHAR(36) REFERENCES BENH_NHAN(ma_dinh_danh) /* Codebase: studies.patient_id */,
    ma_danh_ba_benh_nhan VARCHAR(36) REFERENCES DANH_BA_BENH_NHAN(ma_dinh_danh) /* Codebase: studies.patient_directory_id */,
    tuoi_benh_nhan VARCHAR(20)                               /* Codebase: studies.patient_age */,
    ma_nghien_cuu_ca_kham VARCHAR(64)                        /* Codebase: studies.study_code */,
    so_thu_tu_kham VARCHAR(6)                                /* Codebase: studies.visit_no */,
    ma_bam_khoa_luy_thua VARCHAR(64)                         /* Codebase: studies.idempotency_key_digest */,
    ma_bam_yeu_cau_luy_thua VARCHAR(64)                      /* Codebase: studies.idempotency_request_digest */,
    ngay_kham VARCHAR(20) NOT NULL                           /* Codebase: studies.study_date */,
    trang_thai VARCHAR(30) NOT NULL                          /* Codebase: studies.status */,
    hang_may_sieu_am VARCHAR(50)                             /* Codebase: studies.device_vendor */,
    loai_dau_do VARCHAR(50)                                  /* Codebase: studies.probe_type */,
    ben_buong_trung VARCHAR(10) NOT NULL                     /* Codebase: studies.ovary_side */,
    trang_thai_buong_trung_doi_ben VARCHAR(30) NOT NULL      /* Codebase: studies.contralateral_status */,
    chi_dinh_lam_sang TEXT                                   /* Codebase: studies.clinical_indication */,
    lan_hieu_chinh_duyet INTEGER NOT NULL                    /* Codebase: studies.review_revision */,
    ma_dot_kham VARCHAR(36) REFERENCES DOT_KHAM(ma_dinh_danh) /* Codebase: studies.visit_id */,
    ma_co_so VARCHAR(36) REFERENCES CO_SO_Y_TE(ma_dinh_danh) /* Codebase: studies.facility_id */,
    ma_bac_si_phu_trach VARCHAR(36) REFERENCES NGUOI_DUNG(ma_dinh_danh) /* Codebase: studies.assignee_id */,
    thoi_diem_tao DATETIME                                   /* Codebase: studies.created_at */
);

-- ============================================================================
-- Bảng: KHOA_TRUY_CAP_CA /* Codebase Table: case_leases */
-- ============================================================================
CREATE TABLE KHOA_TRUY_CAP_CA (
    ma_ca_kham VARCHAR(36) PRIMARY KEY REFERENCES CA_KHAM_SIEU_AM(ma_dinh_danh) /* Codebase: case_leases.study_id */,
    ma_nguoi_dung_chu_so_huu VARCHAR(36) NOT NULL REFERENCES NGUOI_DUNG(ma_dinh_danh) /* Codebase: case_leases.owner_user_id */,
    ma_tab_trinh_duyet VARCHAR(128) NOT NULL                 /* Codebase: case_leases.tab_id */,
    ma_phien_trang VARCHAR(128) NOT NULL                     /* Codebase: case_leases.page_instance_id */,
    ma_bam_token VARCHAR(64) NOT NULL                        /* Codebase: case_leases.token_hash */,
    thoi_gian_khoa DATETIME NOT NULL                         /* Codebase: case_leases.acquired_at */,
    thoi_gian_het_han DATETIME NOT NULL                      /* Codebase: case_leases.expires_at */
);

-- ============================================================================
-- Bảng: YEU_CAU_HIEU_CHINH /* Codebase Table: correction_requests */
-- ============================================================================
CREATE TABLE YEU_CAU_HIEU_CHINH (
    ma_dinh_danh VARCHAR(36) PRIMARY KEY                     /* Codebase: correction_requests.id */,
    ma_ca_kham VARCHAR(36) NOT NULL REFERENCES CA_KHAM_SIEU_AM(ma_dinh_danh) /* Codebase: correction_requests.study_id */,
    ma_bac_si VARCHAR(36) NOT NULL REFERENCES NGUOI_DUNG(ma_dinh_danh) /* Codebase: correction_requests.doctor_id */,
    trang_thai VARCHAR(32) NOT NULL                          /* Codebase: correction_requests.status */,
    lan_hieu_chinh_duyet INTEGER NOT NULL                    /* Codebase: correction_requests.review_revision */,
    ly_do TEXT                                               /* Codebase: correction_requests.reason */,
    du_lieu_ban_thao_json JSON                               /* Codebase: correction_requests.draft_payload */,
    thoi_diem_tao DATETIME                                   /* Codebase: correction_requests.created_at */,
    thoi_gian_cap_nhat DATETIME                              /* Codebase: correction_requests.updated_at */
);

-- ============================================================================
-- Bảng: ANH_SIEU_AM /* Codebase Table: images */
-- ============================================================================
CREATE TABLE ANH_SIEU_AM (
    ma_dinh_danh VARCHAR(36) PRIMARY KEY                     /* Codebase: images.id */,
    ma_ca_kham VARCHAR(36) NOT NULL REFERENCES CA_KHAM_SIEU_AM(ma_dinh_danh) /* Codebase: images.study_id */,
    ten_tep_anh VARCHAR(255) NOT NULL                        /* Codebase: images.filename */,
    ben_ton_thuong VARCHAR(1)                                /* Codebase: images.laterality */,
    duong_dan_tep_goc VARCHAR(500) NOT NULL                  /* Codebase: images.raw_path */,
    ma_bam_tep VARCHAR(64)                                   /* Codebase: images.file_hash */,
    ma_bam_sha256_noi_dung_goc VARCHAR(64)                   /* Codebase: images.source_content_sha256 */,
    ma_bam_khoa_upload_luy_thua VARCHAR(64)                  /* Codebase: images.upload_idempotency_key_digest */,
    ma_bam_yeu_cau_upload_luy_thua VARCHAR(64)               /* Codebase: images.upload_idempotency_request_digest */,
    trang_thai_chat_luong_anh VARCHAR(24) NOT NULL           /* Codebase: images.quality_status */,
    ly_do_chat_luong VARCHAR(240)                            /* Codebase: images.quality_reason */,
    ma_anh_thay_the VARCHAR(36) REFERENCES ANH_SIEU_AM(ma_dinh_danh) /* Codebase: images.replaces_image_id */,
    chieu_rong_pixel INTEGER                                 /* Codebase: images.width */,
    chieu_cao_pixel INTEGER                                  /* Codebase: images.height */,
    khoang_cach_pixel_mm FLOAT                               /* Codebase: images.pixel_spacing_mm */,
    nguon_thang_do_calibration VARCHAR(16)                   /* Codebase: images.calibration_source */,
    la_mat_na_trong BOOLEAN                                  /* Codebase: images.is_empty_mask */,
    tap_du_lieu_chia VARCHAR(20)                             /* Codebase: images.dataset_split */,
    thoi_diem_tao DATETIME                                   /* Codebase: images.created_at */
);

-- ============================================================================
-- Bảng: THONG_BAO_HE_THONG /* Codebase Table: notifications */
-- ============================================================================
CREATE TABLE THONG_BAO_HE_THONG (
    ma_dinh_danh VARCHAR(36) PRIMARY KEY                     /* Codebase: notifications.id */,
    ma_nguoi_nhan VARCHAR(36) NOT NULL REFERENCES NGUOI_DUNG(ma_dinh_danh) /* Codebase: notifications.recipient_id */,
    ma_co_so VARCHAR(36) REFERENCES CO_SO_Y_TE(ma_dinh_danh) /* Codebase: notifications.facility_id */,
    ma_ca_kham VARCHAR(36) REFERENCES CA_KHAM_SIEU_AM(ma_dinh_danh) /* Codebase: notifications.study_id */,
    loai_su_kien VARCHAR(64) NOT NULL                        /* Codebase: notifications.event_type */,
    tieu_de VARCHAR(255) NOT NULL                            /* Codebase: notifications.title */,
    noi_dung_thong_bao TEXT NOT NULL                         /* Codebase: notifications.message */,
    da_doc BOOLEAN NOT NULL                                  /* Codebase: notifications.is_read */,
    thoi_gian_da_doc DATETIME                                /* Codebase: notifications.read_at */,
    khoa_chong_trung_lap VARCHAR(128)                        /* Codebase: notifications.dedup_key */,
    thoi_diem_tao DATETIME                                   /* Codebase: notifications.created_at */
);

-- ============================================================================
-- Bảng: LO_XAC_NHAN_DANH_GIA /* Codebase Table: review_batches */
-- ============================================================================
CREATE TABLE LO_XAC_NHAN_DANH_GIA (
    ma_dinh_danh VARCHAR(36) PRIMARY KEY                     /* Codebase: review_batches.id */,
    ma_yeu_cau VARCHAR(36) NOT NULL                          /* Codebase: review_batches.request_id */,
    ma_nguoi_thao_tac VARCHAR(64) NOT NULL                   /* Codebase: review_batches.actor_id */,
    ma_ca_kham VARCHAR(36) NOT NULL REFERENCES CA_KHAM_SIEU_AM(ma_dinh_danh) /* Codebase: review_batches.study_id */,
    ma_bam_yeu_cau VARCHAR(64) NOT NULL                      /* Codebase: review_batches.request_hash */,
    noi_dung_phan_hoi_json JSON NOT NULL                     /* Codebase: review_batches.response_json */,
    thoi_diem_tao DATETIME                                   /* Codebase: review_batches.created_at */
);

-- ============================================================================
-- Bảng: SU_KIEN_GIAO_DIEN /* Codebase Table: ui_events */
-- ============================================================================
CREATE TABLE SU_KIEN_GIAO_DIEN (
    ma_dinh_danh VARCHAR(36) PRIMARY KEY                     /* Codebase: ui_events.id */,
    ma_ca_kham_giao_dien VARCHAR(36) REFERENCES CA_KHAM_SIEU_AM(ma_dinh_danh) /* Codebase: ui_events.case_id */,
    ma_nguoi_dung VARCHAR(64) NOT NULL                       /* Codebase: ui_events.user_id */,
    loai_su_kien VARCHAR(50) NOT NULL                        /* Codebase: ui_events.event_type */,
    noi_dung_payload_json JSON                               /* Codebase: ui_events.payload_json */,
    thoi_gian_t_ms FLOAT NOT NULL                            /* Codebase: ui_events.t_ms */,
    thoi_diem_tao DATETIME                                   /* Codebase: ui_events.created_at */
);

-- ============================================================================
-- Bảng: PHIEN_LAM_VIEC_HITL /* Codebase Table: hitl_sessions */
-- ============================================================================
CREATE TABLE PHIEN_LAM_VIEC_HITL (
    ma_dinh_danh VARCHAR(36) PRIMARY KEY                     /* Codebase: hitl_sessions.id */,
    ma_ca_kham VARCHAR(36) NOT NULL REFERENCES CA_KHAM_SIEU_AM(ma_dinh_danh) /* Codebase: hitl_sessions.study_id */,
    ma_nguoi_thao_tac VARCHAR(64) NOT NULL                   /* Codebase: hitl_sessions.actor_id */,
    ma_nguoi_tham_gia VARCHAR(64) NOT NULL                   /* Codebase: hitl_sessions.participant_code */,
    vai_tro_nguoi_tham_gia VARCHAR(30) NOT NULL              /* Codebase: hitl_sessions.participant_role */,
    nguon_goc_du_lieu VARCHAR(30) NOT NULL                   /* Codebase: hitl_sessions.data_origin */,
    trang_thai VARCHAR(30) NOT NULL                          /* Codebase: hitl_sessions.status */,
    ma_lo_danh_gia VARCHAR(36) REFERENCES LO_XAC_NHAN_DANH_GIA(ma_dinh_danh) /* Codebase: hitl_sessions.review_batch_id */,
    thoi_diem_tao DATETIME                                   /* Codebase: hitl_sessions.created_at */,
    thoi_gian_hoan_thanh DATETIME                            /* Codebase: hitl_sessions.completed_at */
);

-- ============================================================================
-- Bảng: BAN_THAO_MAT_NA_THU_CONG /* Codebase Table: manual_mask_drafts */
-- ============================================================================
CREATE TABLE BAN_THAO_MAT_NA_THU_CONG (
    ma_dinh_danh VARCHAR(36) PRIMARY KEY                     /* Codebase: manual_mask_drafts.id */,
    ma_yeu_cau VARCHAR(36) NOT NULL                          /* Codebase: manual_mask_drafts.request_id */,
    ma_ca_kham VARCHAR(36) NOT NULL REFERENCES CA_KHAM_SIEU_AM(ma_dinh_danh) /* Codebase: manual_mask_drafts.study_id */,
    ma_anh VARCHAR(36) NOT NULL REFERENCES ANH_SIEU_AM(ma_dinh_danh) /* Codebase: manual_mask_drafts.image_id */,
    phien_ban_ban_thao INTEGER NOT NULL                      /* Codebase: manual_mask_drafts.revision */,
    phien_ban_ky_vong INTEGER NOT NULL                       /* Codebase: manual_mask_drafts.expected_revision */,
    ma_nguoi_thao_tac VARCHAR(36) NOT NULL REFERENCES NGUOI_DUNG(ma_dinh_danh) /* Codebase: manual_mask_drafts.actor_user_id */,
    nguon_goc_ban_thao VARCHAR(32) NOT NULL                  /* Codebase: manual_mask_drafts.provenance */,
    mat_na_rle_json JSON NOT NULL                            /* Codebase: manual_mask_drafts.mask_rle */,
    thoi_diem_tao DATETIME NOT NULL                          /* Codebase: manual_mask_drafts.created_at */
);

-- ============================================================================
-- Bảng: DU_DOAN_AI /* Codebase Table: predictions */
-- ============================================================================
CREATE TABLE DU_DOAN_AI (
    ma_dinh_danh VARCHAR(36) PRIMARY KEY                     /* Codebase: predictions.id */,
    ma_anh VARCHAR(36) NOT NULL REFERENCES ANH_SIEU_AM(ma_dinh_danh) /* Codebase: predictions.image_id */,
    phien_ban_mo_hinh VARCHAR(100)                           /* Codebase: predictions.model_version */,
    thoi_gian_suy_luan_ms INTEGER                            /* Codebase: predictions.inference_time_ms */,
    diem_tin_cay FLOAT                                       /* Codebase: predictions.confidence_score */,
    diem_chat_luong_iqa FLOAT                                /* Codebase: predictions.iqa_score */,
    mat_na_tho_rle_json JSON NOT NULL                        /* Codebase: predictions.raw_mask_rle */,
    thong_so_do_dac_json JSON NOT NULL                       /* Codebase: predictions.measurements */,
    nguon_goc_mo_hinh_json JSON                              /* Codebase: predictions.provenance_json */,
    ban_do_khong_chac_chan_blob BLOB                         /* Codebase: predictions.uncertainty_map_png */,
    ma_bam_khoa_luy_thua VARCHAR(64)                         /* Codebase: predictions.idempotency_key_digest */,
    ma_bam_yeu_cau_luy_thua VARCHAR(64)                      /* Codebase: predictions.idempotency_request_digest */,
    thong_tin_bo_sung_json JSON                              /* Codebase: predictions.response_extras_json */,
    thoi_diem_tao DATETIME                                   /* Codebase: predictions.created_at */
);

-- ============================================================================
-- Bảng: SU_KIEN_HITL /* Codebase Table: hitl_events */
-- ============================================================================
CREATE TABLE SU_KIEN_HITL (
    ma_dinh_danh VARCHAR(36) PRIMARY KEY                     /* Codebase: hitl_events.id */,
    ma_su_kien_hitl VARCHAR(36) NOT NULL                     /* Codebase: hitl_events.event_id */,
    ma_phien_hitl VARCHAR(36) NOT NULL REFERENCES PHIEN_LAM_VIEC_HITL(ma_dinh_danh) /* Codebase: hitl_events.session_id */,
    ma_nhiem_vu_hitl VARCHAR(36) NOT NULL                    /* Codebase: hitl_events.task_id */,
    ma_anh VARCHAR(36) NOT NULL REFERENCES ANH_SIEU_AM(ma_dinh_danh) /* Codebase: hitl_events.image_id */,
    ma_du_doan VARCHAR(36) REFERENCES DU_DOAN_AI(ma_dinh_danh) /* Codebase: hitl_events.prediction_id */,
    so_thu_tu_seq INTEGER NOT NULL                           /* Codebase: hitl_events.seq */,
    loai_su_kien VARCHAR(50) NOT NULL                        /* Codebase: hitl_events.event_type */,
    thoi_gian_client_utc VARCHAR(50) NOT NULL                /* Codebase: hitl_events.client_utc */,
    thoi_gian_troi_qua_ms FLOAT NOT NULL                     /* Codebase: hitl_events.elapsed_ms */,
    thoi_gian_phien_troi_qua_ms FLOAT NOT NULL               /* Codebase: hitl_events.session_elapsed_ms */,
    ma_bam_payload VARCHAR(64) NOT NULL                      /* Codebase: hitl_events.payload_hash */,
    du_lieu_payload_json JSON                                /* Codebase: hitl_events.payload */,
    ma_nguoi_thao_tac VARCHAR(64) NOT NULL                   /* Codebase: hitl_events.actor_id */,
    thoi_gian_tiep_nhan DATETIME                             /* Codebase: hitl_events.received_at */
);

-- ============================================================================
-- Bảng: DANH_GIA_BAC_SI /* Codebase Table: reviews */
-- ============================================================================
CREATE TABLE DANH_GIA_BAC_SI (
    ma_dinh_danh VARCHAR(36) PRIMARY KEY                     /* Codebase: reviews.id */,
    ma_anh VARCHAR(36) NOT NULL REFERENCES ANH_SIEU_AM(ma_dinh_danh) /* Codebase: reviews.image_id */,
    ma_du_doan VARCHAR(36) REFERENCES DU_DOAN_AI(ma_dinh_danh) /* Codebase: reviews.prediction_id */,
    ma_bac_si VARCHAR(64)                                    /* Codebase: reviews.doctor_id */,
    hanh_dong_bac_si VARCHAR(30)                             /* Codebase: reviews.doctor_action */,
    mat_na_xac_thuc_rle_json JSON NOT NULL                   /* Codebase: reviews.verified_mask_rle */,
    duong_kinh_lon_nhat_mm FLOAT                             /* Codebase: reviews.max_diameter_mm */,
    duong_kinh_truc_giao_mm FLOAT                            /* Codebase: reviews.ortho_diameter_mm */,
    tong_dien_tich_cm2 FLOAT                                 /* Codebase: reviews.total_area_cm2 */,
    loai_ton_thuong VARCHAR(100)                             /* Codebase: reviews.lesion_type */,
    ghi_chu_lam_sang TEXT                                    /* Codebase: reviews.clinical_notes */,
    thoi_gian_danh_gia_giay INTEGER                          /* Codebase: reviews.time_spent_seconds */,
    phan_hoi_hitl_json JSON                                  /* Codebase: reviews.hitl_feedback */,
    la_ground_truth_chinh_thuc BOOLEAN                       /* Codebase: reviews.is_official_ground_truth */,
    thoi_diem_tao DATETIME                                   /* Codebase: reviews.created_at */
);

-- ============================================================================
-- Bảng: HANG_DOI_HOC_CHU_DONG /* Codebase Table: active_learning_queue */
-- ============================================================================
CREATE TABLE HANG_DOI_HOC_CHU_DONG (
    ma_danh_gia VARCHAR(36) PRIMARY KEY REFERENCES DANH_GIA_BAC_SI(ma_dinh_danh) /* Codebase: active_learning_queue.review_id */,
    ma_ca_kham VARCHAR(36) NOT NULL REFERENCES CA_KHAM_SIEU_AM(ma_dinh_danh) /* Codebase: active_learning_queue.study_id */,
    ma_anh VARCHAR(36) NOT NULL REFERENCES ANH_SIEU_AM(ma_dinh_danh) /* Codebase: active_learning_queue.image_id */,
    ma_du_doan VARCHAR(36)                                   /* Codebase: active_learning_queue.prediction_id */,
    mau_du_lieu JSON NOT NULL                                /* Codebase: active_learning_queue.sample */,
    thoi_diem_tao DATETIME NOT NULL                          /* Codebase: active_learning_queue.created_at */
);

-- ============================================================================
-- Bảng: LO_PHAN_VUNG_TON_THUONG /* Codebase Table: region_assignment_batches */
-- ============================================================================
CREATE TABLE LO_PHAN_VUNG_TON_THUONG (
    ma_yeu_cau VARCHAR(36) PRIMARY KEY                       /* Codebase: region_assignment_batches.request_id */,
    ma_ca_kham VARCHAR(36) NOT NULL REFERENCES CA_KHAM_SIEU_AM(ma_dinh_danh) /* Codebase: region_assignment_batches.study_id */,
    ma_anh VARCHAR(36) NOT NULL REFERENCES ANH_SIEU_AM(ma_dinh_danh) /* Codebase: region_assignment_batches.image_id */,
    ma_danh_gia VARCHAR(36) NOT NULL REFERENCES DANH_GIA_BAC_SI(ma_dinh_danh) /* Codebase: region_assignment_batches.review_id */,
    ma_nguoi_thao_tac VARCHAR(64) NOT NULL                   /* Codebase: region_assignment_batches.actor_id */,
    ma_bam_yeu_cau VARCHAR(64) NOT NULL                      /* Codebase: region_assignment_batches.request_hash */,
    lan_hieu_chinh_duyet INTEGER NOT NULL                    /* Codebase: region_assignment_batches.review_revision */,
    noi_dung_phan_hoi_json JSON NOT NULL                     /* Codebase: region_assignment_batches.response_json */,
    thoi_diem_tao DATETIME NOT NULL                          /* Codebase: region_assignment_batches.created_at */
);

-- ============================================================================
-- Bảng: SU_KIEN_CALIPER_VUNG /* Codebase Table: region_caliper_events */
-- ============================================================================
CREATE TABLE SU_KIEN_CALIPER_VUNG (
    ma_yeu_cau VARCHAR(36) PRIMARY KEY                       /* Codebase: region_caliper_events.request_id */,
    ma_yeu_cau_phan_vung VARCHAR(36) NOT NULL REFERENCES LO_PHAN_VUNG_TON_THUONG(ma_yeu_cau) /* Codebase: region_caliper_events.assignment_request_id */,
    ma_ca_kham VARCHAR(36) NOT NULL REFERENCES CA_KHAM_SIEU_AM(ma_dinh_danh) /* Codebase: region_caliper_events.study_id */,
    ma_anh VARCHAR(36) NOT NULL REFERENCES ANH_SIEU_AM(ma_dinh_danh) /* Codebase: region_caliper_events.image_id */,
    ma_danh_gia VARCHAR(36) NOT NULL REFERENCES DANH_GIA_BAC_SI(ma_dinh_danh) /* Codebase: region_caliper_events.review_id */,
    ma_vung_ton_thuong VARCHAR(36) NOT NULL                  /* Codebase: region_caliper_events.region_id */,
    lan_hieu_chinh_duyet INTEGER NOT NULL                    /* Codebase: region_caliper_events.review_revision */,
    ma_bam_sha256_mask VARCHAR(64) NOT NULL                  /* Codebase: region_caliper_events.mask_sha256 */,
    nhan_caliper VARCHAR(2) NOT NULL                         /* Codebase: region_caliper_events.label */,
    phien_ban_so_do INTEGER NOT NULL                         /* Codebase: region_caliper_events.measurement_revision */,
    khong_gian_toa_do VARCHAR(40) NOT NULL                   /* Codebase: region_caliper_events.coordinate_space */,
    toa_do_diem_caliper_json JSON NOT NULL                   /* Codebase: region_caliper_events.points_json */,
    chieu_rong_goc INTEGER NOT NULL                          /* Codebase: region_caliper_events.source_width */,
    chieu_cao_goc INTEGER NOT NULL                           /* Codebase: region_caliper_events.source_height */,
    duong_kinh_pixel FLOAT NOT NULL                          /* Codebase: region_caliper_events.diameter_px */,
    duong_kinh_mm FLOAT                                      /* Codebase: region_caliper_events.diameter_mm */,
    khoang_cach_pixel_mm FLOAT                               /* Codebase: region_caliper_events.pixel_spacing_mm */,
    nguon_thang_do_calibration VARCHAR(16) NOT NULL          /* Codebase: region_caliper_events.calibration_source */,
    ma_bam_calibration VARCHAR(64) NOT NULL                  /* Codebase: region_caliper_events.calibration_hash */,
    ma_nguoi_thao_tac VARCHAR(64) NOT NULL                   /* Codebase: region_caliper_events.actor_id */,
    ma_bam_yeu_cau VARCHAR(64) NOT NULL                      /* Codebase: region_caliper_events.request_hash */,
    thoi_diem_tao DATETIME NOT NULL                          /* Codebase: region_caliper_events.created_at */
);

-- ============================================================================
-- Bảng: DANH_GIA_CDSS_VUNG /* Codebase Table: region_cdss_assessments */
-- ============================================================================
CREATE TABLE DANH_GIA_CDSS_VUNG (
    ma_yeu_cau VARCHAR(36) PRIMARY KEY                       /* Codebase: region_cdss_assessments.request_id */,
    ma_yeu_cau_phan_vung VARCHAR(36) NOT NULL REFERENCES LO_PHAN_VUNG_TON_THUONG(ma_yeu_cau) /* Codebase: region_cdss_assessments.assignment_request_id */,
    ma_ca_kham VARCHAR(36) NOT NULL REFERENCES CA_KHAM_SIEU_AM(ma_dinh_danh) /* Codebase: region_cdss_assessments.study_id */,
    ma_anh VARCHAR(36) NOT NULL REFERENCES ANH_SIEU_AM(ma_dinh_danh) /* Codebase: region_cdss_assessments.image_id */,
    ma_danh_gia VARCHAR(36) NOT NULL REFERENCES DANH_GIA_BAC_SI(ma_dinh_danh) /* Codebase: region_cdss_assessments.review_id */,
    ma_vung_ton_thuong VARCHAR(36) NOT NULL                  /* Codebase: region_cdss_assessments.region_id */,
    lan_hieu_chinh_duyet INTEGER NOT NULL                    /* Codebase: region_cdss_assessments.review_revision */,
    ma_bam_sha256_mask VARCHAR(64) NOT NULL                  /* Codebase: region_cdss_assessments.mask_sha256 */,
    phien_ban_danh_gia INTEGER NOT NULL                      /* Codebase: region_cdss_assessments.assessment_revision */,
    dau_hieu_hinh_anh_json JSON NOT NULL                     /* Codebase: region_cdss_assessments.vision_findings_json */,
    boi_canh_benh_nhan_json JSON NOT NULL                    /* Codebase: region_cdss_assessments.patient_context_json */,
    ma_su_kien_caliper_nguon VARCHAR(36) REFERENCES SU_KIEN_CALIPER_VUNG(ma_yeu_cau) /* Codebase: region_cdss_assessments.source_caliper_event_id */,
    phien_ban_caliper_nguon INTEGER                          /* Codebase: region_cdss_assessments.source_caliper_revision */,
    ket_qua_cdss_orads_iota_json JSON NOT NULL               /* Codebase: region_cdss_assessments.result_json */,
    ma_nguoi_thao_tac VARCHAR(64) NOT NULL                   /* Codebase: region_cdss_assessments.actor_id */,
    ma_bam_yeu_cau VARCHAR(64) NOT NULL                      /* Codebase: region_cdss_assessments.request_hash */,
    thoi_diem_tao DATETIME NOT NULL                          /* Codebase: region_cdss_assessments.created_at */
);
