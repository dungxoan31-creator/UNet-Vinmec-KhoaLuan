"""Additional clinical write guards for the Vietnamese SQLite schema."""


def _rule(table, name, label, event, valid):
    operation = {"INSERT": "them", "UPDATE": "sua"}[event.split()[0]]
    return (
        f"CREATE TRIGGER trg_{table}_{name}_{operation} BEFORE {event} ON {table} "
        f"WHEN ({valid}) IS NOT TRUE "
        f"BEGIN SELECT RAISE(ABORT, 'Clinical integrity: {label}'); END;"
    )


def _doctor(user, facility):
    return f"""EXISTS (
        SELECT 1 FROM nguoi_dung u JOIN phan_quyen_nguoi_dung g ON g.nguoi_dung_id = u.nguoi_dung_id
        WHERE u.nguoi_dung_id = {user} AND u.co_so_y_te_id IS {facility}
          AND u.kich_hoat = 1 AND g.vai_tro = 'DOCTOR'
    )"""


def _case_facility(case_id):
    return f"(SELECT co_so_y_te_id FROM ca_kham WHERE ca_kham_id = {case_id})"


def _scope_guards():
    case_facility = _case_facility("NEW.ca_kham_id")
    image_case = "(SELECT ca_kham_id FROM hinh_anh WHERE hinh_anh_id = NEW.hinh_anh_id)"
    review_facility = _case_facility(image_case)
    author = "NEW.nguoi_thao_tac_id"
    legitimate_actor = f"""EXISTS (
        SELECT 1 FROM phien_tuong_tac s
        WHERE s.phien_tuong_tac_id = NEW.phien_tuong_tac_id
          AND (
            ({author} = s.nguoi_thao_tac_id AND {_doctor(author, _case_facility("s.ca_kham_id"))})
            OR (NEW.loai_su_kien = 'CONFIRM_SUCCEEDED' AND EXISTS (
                SELECT 1 FROM nguoi_dung u JOIN phan_quyen_nguoi_dung g ON g.nguoi_dung_id = u.nguoi_dung_id
                WHERE u.nguoi_dung_id = {author} AND u.kich_hoat = 1 AND g.vai_tro = 'ADMIN'
            ))
          )
    )"""
    rules = (
        ("danh_gia", "bac_si_dung_co_so", "reviews_reviewer", "bac_si_id, hinh_anh_id",
         _doctor("NEW.bac_si_id", review_facility), False),
        ("danh_gia", "nguoi_xac_nhan_dung_ca", "reviews_confirmation", "nguoi_xac_nhan_ground_truth_id, hinh_anh_id",
         f"""NEW.nguoi_xac_nhan_ground_truth_id IS NULL OR (
             {_doctor("NEW.nguoi_xac_nhan_ground_truth_id", review_facility)}
             AND NEW.nguoi_xac_nhan_ground_truth_id = (
                 SELECT bac_si_phu_trach_id FROM ca_kham WHERE ca_kham_id = {image_case}
             ))""", True),
        ("thong_bao", "nguoi_nhan_dung_co_so", "notifications_scope", "nguoi_nhan_id, ca_kham_id",
         f"""NEW.ca_kham_id IS NULL OR EXISTS (
             SELECT 1 FROM nguoi_dung WHERE nguoi_dung_id = NEW.nguoi_nhan_id
             AND co_so_y_te_id IS {case_facility}
         )""", True),
        ("khoa_ca_kham", "chu_so_huu_va_thoi_han", "case_leases_scope", "nguoi_so_huu_id, ca_kham_id, khoa_luc, het_han_luc",
         f"""{_doctor("NEW.nguoi_so_huu_id", case_facility)}
             AND julianday(NEW.het_han_luc) > julianday(NEW.khoa_luc)""", True),
        ("phien_tuong_tac", "nguoi_thao_tac_va_dot_danh_gia", "hitl_sessions_scope", "nguoi_thao_tac_id, ca_kham_id, dot_danh_gia_id",
         f"""{_doctor(author, case_facility)}
             AND (NEW.dot_danh_gia_id IS NULL OR EXISTS (
                 SELECT 1 FROM dot_danh_gia b WHERE b.dot_danh_gia_id = NEW.dot_danh_gia_id
                 AND b.ca_kham_id = NEW.ca_kham_id
             ))""", True),
        ("su_kien_tuong_tac", "nguoi_thao_tac_hop_le", "hitl_events_scope", "nguoi_thao_tac_id, phien_tuong_tac_id, loai_su_kien",
         legitimate_actor, True),
    )
    for table, name, label, columns, valid, guard_insert in rules:
        yield _rule(table, name, label, f"UPDATE OF {columns}", valid)
        if guard_insert:
            yield _rule(table, name, label, "INSERT", valid)

    references = (
        ("ca_kham", "bac_si_phu_trach_id"), ("benh_nhan", "nguoi_tiep_nhan_id"),
        ("danh_gia", "bac_si_id"), ("danh_gia", "nguoi_xac_nhan_ground_truth_id"),
        ("khoa_ca_kham", "nguoi_so_huu_id"), ("thong_bao", "nguoi_nhan_id"),
        ("phien_tuong_tac", "nguoi_thao_tac_id"), ("su_kien_tuong_tac", "nguoi_thao_tac_id"),
        ("dot_danh_gia", "nguoi_thao_tac_id"), ("dot_gan_vung", "nguoi_thao_tac_id"),
        ("su_kien_do_vung", "nguoi_thao_tac_id"),
    )
    used = " OR ".join(
        f"EXISTS (SELECT 1 FROM {table} WHERE {column} = OLD.nguoi_dung_id)"
        for table, column in references
    )
    yield _rule(
        "nguoi_dung", "co_so_nhat_quan", "users_linked_scope", "UPDATE OF co_so_y_te_id",
        f"NEW.co_so_y_te_id IS OLD.co_so_y_te_id OR NOT ({used})",
    )


def _case_guards():
    final_reports = "('SIGNED_PRELIM', 'APPROVED', 'LOCKED')"
    active = """i.ca_kham_id = NEW.ca_kham_id AND NOT EXISTS (
        SELECT 1 FROM hinh_anh replacement WHERE replacement.anh_thay_the_id = i.hinh_anh_id
    )"""
    latest = """SELECT newest.danh_gia_id FROM danh_gia newest
        WHERE newest.hinh_anh_id = i.hinh_anh_id ORDER BY newest.tao_luc DESC, newest.danh_gia_id DESC LIMIT 1"""
    completed_review = """r.bac_si_id IS NOT NULL
        AND json_type(r.mat_na_rle_xac_nhan) IN ('object', 'array')
        AND (r.phan_hoi_hitl_json IS NULL OR json_type(r.phan_hoi_hitl_json) = 'null'
            OR (json_type(r.phan_hoi_hitl_json) = 'object' AND (
                json_type(r.phan_hoi_hitl_json, '$.review_status') IS NULL
                OR json_extract(r.phan_hoi_hitl_json, '$.review_status') IS 'COMPLETED'
            )))"""
    can_finalize = f"""NEW.benh_nhan_id IS NOT NULL
        AND {_doctor("NEW.bac_si_phu_trach_id", "NEW.co_so_y_te_id")}
        AND NEW.trang_thai_bao_cao IN ('REVIEWED', 'SIGNED_PRELIM', 'APPROVED', 'LOCKED')
        AND (NEW.trang_thai_bao_cao <> 'LOCKED' OR NEW.trang_thai_kham = 'COMPLETED')
        AND EXISTS (SELECT 1 FROM hinh_anh i WHERE {active})
        AND (NEW.ben_buong_trung <> 'BOTH' OR 2 = (
            SELECT COUNT(DISTINCT i.ben_ton_thuong) FROM hinh_anh i
            WHERE {active} AND i.ben_ton_thuong IN ('L', 'R')
        ))
        AND NOT EXISTS (
            SELECT 1 FROM hinh_anh i WHERE {active}
              AND (i.trang_thai_chat_luong IN ('NEEDS_REUPLOAD','REJECTED') OR NOT EXISTS (
                SELECT 1 FROM danh_gia r JOIN nguoi_dung reviewer ON reviewer.nguoi_dung_id = r.bac_si_id
                WHERE r.danh_gia_id = ({latest}) AND ({completed_review})
                  AND reviewer.co_so_y_te_id IS NEW.co_so_y_te_id
            ))
        )"""
    # Existing signed records may complete under the same sign-off. Initial signing
    # still requires the audit snapshot for the revision being committed.
    signature = f"""NEW.trang_thai_bao_cao NOT IN ('SIGNED_PRELIM', 'APPROVED')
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
            AND {_doctor("a.nguoi_thao_tac_id", "NEW.co_so_y_te_id")}
            AND length(trim(json_extract(a.chi_tiet_json, '$.conclusion'))) > 0
            AND length(json_extract(a.chi_tiet_json, '$.signoff_digest')) = 64
        )"""
    final_columns = "trang_thai_kham, trang_thai_bao_cao, benh_nhan_id, bac_si_phu_trach_id, ben_buong_trung"
    yield _rule("ca_kham", "dieu_kien_hoan_tat", "visits.final_state", f"UPDATE OF {final_columns}",
                f"""NOT (NEW.trang_thai_kham = 'COMPLETED' OR NEW.trang_thai_bao_cao IN {final_reports})
                OR (({can_finalize}) AND ({signature}))""")
    yield _rule("ca_kham", "phien_ban_tang_dan", "visits_revision", "UPDATE OF phien_ban_danh_gia",
                "NEW.phien_ban_danh_gia >= OLD.phien_ban_danh_gia")
    yield _rule("ca_kham", "giu_trang_thai_da_ky", "visits_signed_state", "UPDATE OF trang_thai_kham, trang_thai_bao_cao",
                f"""OLD.trang_thai_bao_cao NOT IN {final_reports}
                   OR (NEW.trang_thai_bao_cao IN {final_reports}
                     AND NOT (OLD.trang_thai_bao_cao IN ('APPROVED', 'LOCKED') AND NEW.trang_thai_bao_cao = 'SIGNED_PRELIM')
                     AND NOT (OLD.trang_thai_bao_cao = 'LOCKED' AND NEW.trang_thai_bao_cao <> 'LOCKED')
                     AND NOT (OLD.trang_thai_kham = 'COMPLETED' AND NEW.trang_thai_kham <> 'COMPLETED'))""")
    years = """CASE WHEN substr(NEW.tuoi_benh_nhan, -5) = ' tuổi'
        THEN substr(NEW.tuoi_benh_nhan, 1, length(NEW.tuoi_benh_nhan) - 5) ELSE CAST(NEW.tuoi_benh_nhan AS TEXT) END"""
    age = f"""NEW.tuoi_benh_nhan IS NULL OR (
        ({years}) <> '' AND ({years}) NOT GLOB '*[^0-9]*' AND CAST(({years}) AS INTEGER) BETWEEN 0 AND 150
    )"""
    spacing = """NEW.khoang_cach_pixel_mm IS NULL OR (
        typeof(NEW.khoang_cach_pixel_mm) IN ('integer', 'real') AND NEW.khoang_cach_pixel_mm > 0
        AND NEW.khoang_cach_pixel_mm <= 1.7976931348623157e308
    )"""
    for event in ("INSERT", "UPDATE"):
        yield _rule("ca_kham", "tuoi_hop_le", "visits_age",
                    event if event == "INSERT" else event + " OF tuoi_benh_nhan", age)
        yield _rule("hinh_anh", "khoang_cach_pixel_hop_le", "images_spacing",
                    event if event == "INSERT" else event + " OF khoang_cach_pixel_mm", spacing)
    final_review = f"""EXISTS (
        SELECT 1 FROM ca_kham c JOIN hinh_anh i ON i.ca_kham_id = c.ca_kham_id
        WHERE i.hinh_anh_id IN (OLD.hinh_anh_id, NEW.hinh_anh_id)
          AND (c.trang_thai_kham = 'COMPLETED' OR c.trang_thai_bao_cao IN {final_reports})
    )"""
    clinical_columns = (
        "danh_gia_id", "hinh_anh_id", "ket_qua_ai_id", "bac_si_id", "hanh_dong_bac_si",
        "mat_na_rle_xac_nhan", "duong_kinh_lon_nhat_mm", "duong_kinh_truc_giao_mm", "tong_dien_tich_cm2",
        "loai_ton_thuong", "ghi_chu_lam_sang", "thoi_gian_danh_gia_giay", "tao_luc",
    )
    changed = " OR ".join(f"NEW.{column} IS NOT OLD.{column}" for column in clinical_columns)
    yield _rule("danh_gia", "giu_noi_dung_da_duyet", "reviews_finalized", "UPDATE", f"""NOT ({final_review}) OR NOT (
        {changed} OR json_remove(coalesce(NEW.phan_hoi_hitl_json, '{{}}'), '$.overlay_qc')
            IS NOT json_remove(coalesce(OLD.phan_hoi_hitl_json, '{{}}'), '$.overlay_qc')
    )""")


CLINICAL_GUARDS_VIET = (*_scope_guards(), *_case_guards())

