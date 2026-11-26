"""Consolidate the SQLite patient master and rebuild the normalized clinical schema.

The offline CLI keeps a consistent, access-restricted SQLite backup for rollback.
The audit record contains counts and fingerprints only.
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from datetime import UTC, datetime

from sqlalchemy import MetaData
from sqlalchemy.dialects import sqlite as sqlite_dialect
from sqlalchemy.schema import CreateIndex, CreateTable

MA_MIGRATION = "20261124_schema_normalization"
MA_PRUNING = "20261125_schema_pruning"
MA_CHUAN_HOA_20261126 = "20261126_canonical_keys_and_naming"
ACTOR_MIGRATION = "system:schema-migration"

# Order matters only for readability (reviews before users so legacy doctor_id -> u.username lookup works).
BANG_TAI_TAO = (
    "patients",
    "studies",
    "images",
    "reviews",
    "users",
    "notifications",
    "hitl_sessions",
    "hitl_events",
    "region_assignment_batches",
    "region_caliper_events",
)

BANG_PHAI_RONG = ("manual_mask_drafts",)
GHI_DE_UP = {
    "reviews": {
        "doctor_user_id": "(SELECT CASE WHEN count(*) = 1 THEN min(u.id) END FROM users u "
        "WHERE reviews.doctor_id NOT IN ('UNVERIFIED_REVIEWER', '') "
        "AND (u.id=reviews.doctor_id OR u.username=reviews.doctor_id))"
    },
    "studies": {
        "is_demo": "CASE is_demo WHEN 'true' THEN 1 WHEN 'false' THEN 0 ELSE is_demo END",
        "patient_id": 'COALESCE("patient_directory_id", (SELECT canonical_id FROM temp.patient_identity_map '
        'WHERE legacy_id = studies.patient_id))'
    }
}

COT_NGHI_HUU = {
    "users": (
        "role", "is_global_admin", "hospital",
        "username", "password_hash", "must_change_password", "avatar", "tokens_revoked_at",
    ),
    "patients": (
        "birth_year", "nationality",
        "legacy_patient_id", "anonymized_pid", "source_pid_hmac", "pid_hmac_key_id", "pseudonym_created_at",
    ),
    "studies": ("patient_directory_id", "legacy_visit_id", "legacy_visit_created_at", "legacy_visit_code", "device_vendor"),
    "visits": ("patient_directory_id", "legacy_visit_id", "legacy_visit_created_at", "legacy_visit_code", "device_vendor"),
    "notifications": ("is_read", "facility_id", "dedup_key"),
    "region_assignment_batches": ("study_id", "image_id"),
    "region_caliper_events": (
        "study_id", "image_id", "review_id", "review_revision",
        "coordinate_space", "source_width", "source_height",
    ),
    "reviews": ("doctor_id", "is_official_ground_truth"),
    "predictions": ("uncertainty_map_png",),
    "hitl_sessions": ("participant_code",),
    "hitl_events": ("event_id",),
}

TRIGGER_NGHI_HUU = (
    # Duplicates of CHECK constraints declared on the rebuilt tables.
    "trg_images_laterality_insert",
    "trg_images_laterality_update",
    "trg_reviews_doctor_action_insert",
    "trg_reviews_doctor_action_update",
    "trg_studies_domain_insert",
    "trg_studies_domain_update",
    "trg_hitl_sessions_domain_insert",
    "trg_hitl_sessions_domain_update",
    "trg_hitl_events_event_type_insert",
    "trg_hitl_events_event_type_update",
    # images.study_id is immutable under trg_images_lineage_immutable.
    "trg_hitl_image_study_guard",
)

INDEX_NGHI_HUU = (
    "ix_users_role",
    "ix_users_username",
    "ix_studies_patient_directory_id",
    "ix_studies__normalized_patient_directory_id",
    "uq_studies_legacy_visit_code",
    "uq_visits_legacy_visit_code",
    "ix_patients_legacy_patient_id",
    "uq_patient_source_pid_hmac",
    "uq_patient_anonymized_pid",
    "uq_patients_source_pid_hmac",
    "uq_patients_anonymized_pid",
    "ix_notifications__normalized_recipient_id",
    "ix_notifications_facility_id",
    "ix_hitl_sessions__normalized_study_id",
    "ix_hitl_events__normalized_task_id",
    "ix_hitl_events__normalized_event_id",
    "ix_hitl_events_event_id",
    "ix_region_assignment_batches__normalized_review_id",
    "uq_patient_facility_source_pid_hmac",
    "uq_patient_facility_legacy_source_pid_hmac",
    "ix_images_replaces_image_id",
    "ix_notifications_dedup_key",
    "ix_hitl_events_session_id",
    "ix_region_assignment_batches_image_id",
    "ix_region_assignment_batches_study_id",
    "ix_region_caliper_latest",
)

class LoiChuanHoa(RuntimeError):
    """The database cannot be normalized without losing or inventing data."""


def _cot_theo_thu_tu(conn: sqlite3.Connection, bang: str) -> list[str]:
    return [row[1] for row in conn.execute(f'PRAGMA table_info("{bang}")')]


def _cot(conn: sqlite3.Connection, bang: str) -> set[str]:
    return {row[1] for row in conn.execute(f'PRAGMA table_info("{bang}")')}


def _co_bang(conn: sqlite3.Connection, bang: str) -> bool:
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (bang,)).fetchone() is not None


def can_chuan_hoa(conn: sqlite3.Connection) -> bool:
    """True when any retired column, trigger or index is still present, or a lineage guard is missing."""
    for bang, cot in COT_NGHI_HUU.items():
        if bang == "predictions":
            # A populated historical heatmap is an archival column. It is not
            # a reason to repeat the patient consolidation.
            continue
        if _co_bang(conn, bang) and _cot(conn, bang) & set(cot):
            return True
    if _co_bang(conn, "manual_mask_drafts") or _co_bang(conn, "patient_directory"):
        return True
    if _co_bang(conn, "patients") and "display_name" not in _cot(conn, "patients"):
        return True  # the pre-merge pseudonymized patients table
    ten = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type IN ('index','trigger')")}
    if ten & set(TRIGGER_NGHI_HUU) or ten & set(INDEX_NGHI_HUU):
        return True
    return _co_bang(conn, "images") and "trg_images_active_limit_insert" not in ten


# --------------------------------------------------------------------------- preconditions


def _mot(conn, sql, *args):
    return conn.execute(sql, args).fetchone()


def _kiem_tra_tien_dieu_kien(conn: sqlite3.Connection) -> None:
    """Abort when dropping a column would lose information or silently change authority."""
    loi: list[str] = []
    users = _cot(conn, "users")
    if "role" in users:
        if _mot(conn, "SELECT 1 FROM users WHERE role IS NOT NULL AND role NOT IN ('ADMIN','DOCTOR')"):
            loi.append("users.role has a non-canonical value")
        if _mot(conn, "SELECT COUNT(*) FROM users WHERE role='ADMIN'")[0] > 1 and not _mot(
            conn, "SELECT 1 FROM user_role_grants WHERE role='ADMIN'"
        ):
            loi.append("several users carry the legacy ADMIN role and none holds an ADMIN grant")
    if "is_global_admin" in users:
        # The derived rule is: global administrator <=> ADMIN grant. Both directions must already hold.
        if _mot(
            conn,
            "SELECT 1 FROM users u WHERE COALESCE(u.is_global_admin,0) <> "
            "EXISTS(SELECT 1 FROM user_role_grants g WHERE g.user_id=u.id AND g.role='ADMIN') ",
        ):
            loi.append("users.is_global_admin disagrees with the ADMIN grant")
    if _mot(conn, "SELECT 1 FROM users WHERE is_active IS NULL"):
        loi.append("users.is_active has NULL values")

    case_tbl = "visits" if _co_bang(conn, "visits") else ("studies" if _co_bang(conn, "studies") else None)
    if case_tbl and _mot(conn, f"SELECT 1 FROM {case_tbl} WHERE facility_id IS NULL OR created_at IS NULL"):
        loi.append(f"{case_tbl} has rows without facility or creation time")
    if _co_bang(conn, "images") and _mot(conn, "SELECT 1 FROM images WHERE created_at IS NULL"):
        loi.append("images has rows without creation time")

    if "is_read" in _cot(conn, "notifications") and _mot(
        conn, "SELECT 1 FROM notifications WHERE (is_read <> 0) <> (read_at IS NOT NULL)"
    ):
        loi.append("notifications.is_read disagrees with read_at")
    if "study_id" in _cot(conn, "region_assignment_batches") and _mot(
        conn,
        "SELECT 1 FROM region_assignment_batches b JOIN reviews r ON r.id=b.review_id "
        "JOIN images i ON i.id=r.image_id WHERE b.image_id IS NOT r.image_id OR b.study_id IS NOT i.study_id",
    ):
        loi.append("region_assignment_batches study/image disagree with the review")
    if "study_id" in _cot(conn, "region_caliper_events") and _mot(
        conn,
        "SELECT 1 FROM region_caliper_events e JOIN region_assignment_batches b ON b.request_id=e.assignment_request_id "
        "JOIN reviews r ON r.id=b.review_id JOIN images i ON i.id=r.image_id "
        "WHERE e.review_id IS NOT b.review_id OR e.review_revision IS NOT b.review_revision "
        "OR e.image_id IS NOT r.image_id OR e.study_id IS NOT i.study_id",
    ):
        loi.append("region_caliper_events context disagrees with its assignment")
    if _mot(
        conn,
        "SELECT 1 FROM region_assignment_batches b LEFT JOIN users u ON u.id=b.actor_id WHERE u.id IS NULL "
        "UNION ALL SELECT 1 FROM region_caliper_events e LEFT JOIN users u ON u.id=e.actor_id WHERE u.id IS NULL",
    ):
        loi.append("region actor ids do not reference users")
    for bang in BANG_PHAI_RONG:
        if _co_bang(conn, bang) and _mot(conn, f'SELECT 1 FROM "{bang}"'):
            loi.append(f"retired table {bang} still holds rows")

    # The two-active-image rule and replacement lineage become database constraints.
    case_fk = "visit_id" if "visit_id" in _cot(conn, "images") else "study_id"
    if _mot(
        conn,
        f"SELECT {case_fk} FROM images i WHERE NOT EXISTS (SELECT 1 FROM images r WHERE r.replaces_image_id=i.id) "
        f"GROUP BY {case_fk} HAVING COUNT(*) > 2",
    ):
        loi.append("a study has more than two active images")
    if _mot(
        conn,
        f"SELECT 1 FROM images r JOIN images o ON o.id=r.replaces_image_id WHERE r.{case_fk} <> o.{case_fk} "
        "UNION ALL SELECT 1 FROM images WHERE replaces_image_id IS NOT NULL "
        "GROUP BY replaces_image_id HAVING COUNT(*) > 1",
    ):
        loi.append("image replacement lineage crosses studies or forks")
    if _mot(conn, """
        WITH RECURSIVE lineage(origin, ancestor) AS (
            SELECT id, replaces_image_id FROM images WHERE replaces_image_id IS NOT NULL
            UNION
            SELECT lineage.origin, image.replaces_image_id
            FROM lineage JOIN images image ON image.id=lineage.ancestor
            WHERE image.replaces_image_id IS NOT NULL
        )
        SELECT 1 FROM lineage WHERE origin=ancestor LIMIT 1
    """):
        loi.append("image replacement lineage contains a cycle")
    session_fk = "visit_id" if "visit_id" in _cot(conn, "hitl_sessions") else "study_id"
    image_fk = "visit_id" if "visit_id" in _cot(conn, "images") else "study_id"
    if _mot(conn, f"""
        SELECT 1 FROM hitl_events event
        LEFT JOIN hitl_sessions session ON session.id=event.session_id
        LEFT JOIN images image ON image.id=event.image_id
        WHERE session.id IS NULL OR image.id IS NULL OR image.{image_fk} IS NOT session.{session_fk}
    """):
        loi.append("HITL image does not belong to the session study")
    if loi:
        raise LoiChuanHoa("Schema normalization refused: " + "; ".join(loi))


# --------------------------------------------------------------------------- helpers


def _doi_tuong(conn: sqlite3.Connection, bang: str | None = None) -> list[tuple[str, str, str, str]]:
    sql = "SELECT type, name, tbl_name, sql FROM sqlite_master WHERE sql IS NOT NULL AND type IN ('table','index','trigger','view')"
    rows = conn.execute(sql + " ORDER BY type, name").fetchall()
    return [row for row in rows if bang is None or row[2] == bang]


def _bang_orm_tu_ten_lich_su(bang: str) -> str:
    if bang == "studies":
        return "ca_kham"
    return ANH_XA_BANG_VIET_HOA.get(bang, bang)


def _sql_orm_ve_ten_lich_su(sql: str, bang: str, current_table: str) -> str:
    """Render current Vietnamese ORM identifiers in the historical English schema shape."""
    current_to_legacy = {current: legacy for legacy, current in ANH_XA_COT_VIET_HOA.items()}
    for legacy, current in ANH_XA_COT_THEO_BANG.get(current_table, {}).items():
        current_to_legacy[current] = legacy
    if "tao_luc" in current_to_legacy:
        current_to_legacy["tao_luc"] = "created_at"

    for current, legacy in sorted(current_to_legacy.items(), key=lambda item: len(item[0]), reverse=True):
        sql = re.sub(rf"\b{re.escape(current)}\b", legacy, sql)

    table_names = {current: legacy for legacy, current in ANH_XA_BANG_VIET_HOA.items()}
    table_names["ca_kham"] = "visits"
    for current, legacy in sorted(table_names.items(), key=lambda item: len(item[0]), reverse=True):
        sql = re.sub(rf"\b{re.escape(current)}\b", legacy, sql)

    # Per-table column aliases can also name a foreign key column (for example
    # hitl_events.session_id). References still target the legacy parent's id.
    for referenced_table in _LICH_SU_PK:
        sql = re.sub(
            rf"(REFERENCES\s+{re.escape(referenced_table)}\s*\()\s*[a-z_][a-z0-9_]*\b",
            r"\1id",
            sql,
            flags=re.I,
        )

    sql = re.sub(r"\buq_hinh_anh_anh_thay_the\b", "uq_images_replacement_target", sql)
    return _sql_lich_su(sql, bang)


def _ddl_orm(bang: str, ten_tam: str) -> tuple[str, list[str]]:
    """CREATE TABLE for the temporary name plus the ORM's indexes under their real names."""
    from backend.db.database import Base

    metadata = MetaData()
    for table in Base.metadata.sorted_tables:
        table.to_metadata(metadata)  # keeps self-references (images.replaces_image_id) resolvable
    dialect = sqlite_dialect.dialect()
    current_table = _bang_orm_tu_ten_lich_su(bang)
    target_table = Base.metadata.tables.get(current_table)
    if target_table is None:
        raise KeyError(f"Table {bang} not found in Base.metadata")
    temporary = target_table.to_metadata(metadata, name=ten_tam)
    for index in list(temporary.indexes):
        temporary.indexes.discard(index)
    create = str(CreateTable(temporary).compile(dialect=dialect))
    # to_metadata(name=...) also renames self-references; they must point at the original table.
    create = create.replace(f"REFERENCES {ten_tam} (", f"REFERENCES {bang} (")
    create = _sql_orm_ve_ten_lich_su(create, bang, current_table)
    if ten_tam in create.split("(", 1)[1]:
        raise LoiChuanHoa(f"temporary name leaked into the rebuilt definition of {bang}")
    indexes = [
        _sql_orm_ve_ten_lich_su(str(CreateIndex(index).compile(dialect=dialect)), bang, current_table)
        for index in target_table.indexes
    ]
    if bang == "studies":
        create = create.replace("patient_age INTEGER", "patient_age VARCHAR(20)")
    return create, indexes


_LICH_SU_PK = {
    "facilities": "facility_id",
    "users": "user_id",
    "user_role_grants": "user_role_grant_id",
    "pending_google_identity_links": "pending_google_identity_link_id",
    "patients": "patient_id",
    "visits": "visit_id",
    "studies": "visit_id",
    "visit_number_sequences": "visit_number_sequence_id",
    "images": "image_id",
    "pending_file_deletions": "pending_file_deletion_id",
    "predictions": "prediction_id",
    "reviews": "review_id",
    "audit_logs": "audit_log_id",
    "review_batches": "review_batch_id",
    "hitl_sessions": "hitl_session_id",
    "hitl_events": "hitl_event_id",
    "notifications": "notification_id",
}

_LICH_SU_GLOBAL = {
    "visits": "studies",
    "visit_date": "study_date",
    "assignee_user_id": "assignee_id",
    "received_by_user_id": "received_by_id",
    "recipient_user_id": "recipient_id",
    "ground_truth_confirmed_by_user_id": "ground_truth_confirmed_by",
    "hitl_session_id": "session_id",
    "fk_visits_patient_facility": "fk_studies_patient_facility",
    "ck_visits_is_demo": "ck_studies_is_demo",
    "uq_visits_idempotency_key_digest": "uq_studies_idempotency_key_digest",
    "uq_visits_visit_no": "uq_studies_visit_no",
    "ix_visits_facility_status_created": "ix_studies_facility_status_created",
    "ix_visits_facility_assignee_status": "ix_studies_facility_assignee_status",
    "ck_visits_status": "ck_studies_exam_status",
    "ck_visits_report_status": "ck_studies_status",
    "ck_visits_ovary_side": "ck_studies_ovary_side",
    "ck_visits_contralateral_status": "ck_studies_contralateral_status",
    "uq_patients_patient_facility": "uq_patients_id_facility",
    "uq_images_visit_content_hash": "uq_study_source_content_sha256",
    "uq_predictions_prediction_image": "uq_prediction_id_image",
    "uq_hitl_session_task_seq": "uq_session_task_seq",
    "trg_hitl_event_visit_match_insert": "trg_hitl_event_study_match_insert",
    "trg_hitl_event_visit_match_update": "trg_hitl_event_study_match_update",
    "trg_hitl_session_visit_guard": "trg_hitl_session_study_guard",
}


def _sql_lich_su(sql: str, table_name: str | None = None) -> str:
    """Translate canonical 2026-11-26 identifiers back to the 2026-11-24 intermediate shape."""
    pk_replacements = {
        "facility_id": "id",
        "user_id": "id",
        "user_role_grant_id": "id",
        "pending_google_identity_link_id": "id",
        "patient_id": "id",
        "visit_id": "id",
        "visit_number_sequence_id": "id",
        "image_id": "id",
        "pending_file_deletion_id": "id",
        "prediction_id": "id",
        "review_id": "id",
        "audit_log_id": "id",
        "assignment_request_id": "request_id",
        "caliper_request_id": "request_id",
        "review_batch_id": "id",
        "hitl_session_id": "id",
        "hitl_event_id": "id",
        "notification_id": "id",
    }
    own_pk = _LICH_SU_PK.get(table_name or "")
    # Rewrite qualified FK targets like REFERENCES patients (patient_id) -> REFERENCES patients (id)
    for tbl, pk in _LICH_SU_PK.items():
        sql = re.sub(rf"\bREFERENCES\s+{tbl}\s*\(\s*{pk}\b", f"REFERENCES {tbl} (id", sql)
        sql = re.sub(rf"\b{tbl}\.{pk}\b", f"{tbl}.id", sql)
    sql = re.sub(
        r"\bREFERENCES\s+region_assignment_batches\s*\(\s*assignment_request_id\b",
        "REFERENCES region_assignment_batches (request_id",
        sql,
    )
    if own_pk:
        # Rewrite standalone PK declaration/index reference inside its own table DDL
        sql = re.sub(rf"(?m)^(\s*){own_pk}\b", r"\1id", sql)
        sql = re.sub(rf"\b(PRIMARY KEY|UNIQUE|KEY)\s*\(([^)]*)\)", lambda m: f"{m.group(1)} ({re.sub(rf'\b{own_pk}\b', 'id', m.group(2))})", sql)
        sql = re.sub(rf"\bWHERE\s+{own_pk}\b", "WHERE id", sql)
        sql = re.sub(rf"\.(?:{own_pk})\b", ".id", sql)
    if table_name == "hitl_sessions":
        sql = re.sub(r"\bimage\.image_id\b", "image.id", sql)
    if table_name == "hitl_events":
        sql = re.sub(r"\b(?:session\.hitl_session_id|event\.hitl_session_id|OLD\.hitl_session_id)\b", lambda m: m.group().split(".")[0] + ".id", sql)
        sql = re.sub(r"\bimage\.image_id\b", "image.id", sql)
    if table_name in ("studies", "visits"):
        sql = re.sub(r"\bupdated_at\b", "visit_updated_at", sql)
    if table_name == "audit_logs":
        sql = re.sub(r"\bcreated_at\b", "timestamp", sql)
    if table_name == "region_assignment_batches":
        sql = re.sub(r"\bassignment_request_id\b", "request_id", sql)
        sql = re.sub(r"\bactor_user_id\b", "actor_id", sql)
    elif table_name == "region_caliper_events":
        sql = re.sub(r"\bcaliper_request_id\b", "request_id", sql)
        sql = re.sub(r"\bactor_user_id\b", "actor_id", sql)
    if table_name == "studies":
        # study_id in images/notifications/hitl_sessions triggers/constraints uses visit_id -> study_id
        pass
    # Translate visit_id -> study_id ONLY when NOT the PK of visits/studies
    def _sub(match):
        word = match.group()
        if word == "visit_id":
            return "id" if table_name in ("studies", "visits") else "study_id"
        return _LICH_SU_GLOBAL.get(word, word)

    pattern = "|".join(re.escape(k) for k in ("visit_id", *_LICH_SU_GLOBAL.keys()))
    sql = re.sub(rf"\b(?:{pattern})\b", _sub, sql)
    # Restore unqualified patient_id/user_id FKs that aren't own PKs on child tables
    return sql


def _trigger_orm() -> dict[str, list[str]]:
    from backend.db.database import HITL_STUDY_GUARD_TRIGGERS_SQLITE, IMAGE_LINEAGE_TRIGGERS_SQLITE

    return {
        "images": [_sql_lich_su(sql, "images") for sql in IMAGE_LINEAGE_TRIGGERS_SQLITE],
        "hitl_events": [_sql_lich_su(sql, "hitl_events") for sql in HITL_STUDY_GUARD_TRIGGERS_SQLITE[:2]],
        "hitl_sessions": [_sql_lich_su(sql, "hitl_sessions") for sql in HITL_STUDY_GUARD_TRIGGERS_SQLITE[2:]],
    }


def _ten_trigger(sql: str) -> str:
    words = sql.replace("IF NOT EXISTS", "").split()
    return words[2]


def _patient_identity_map(conn: sqlite3.Connection) -> dict[str, int]:
    """Classify legacy identities using facility-scoped digests and explicit study links."""
    if not _co_bang(conn, "patient_directory") or "patient_directory_id" not in _cot(conn, "studies"):
        raise LoiChuanHoa("The patient consolidation requires both legacy patient tables and study links.")
    directory = _cot(conn, "patient_directory")
    digest = "d.national_id_hmac" if "national_id_hmac" in directory else "NULL"
    checks = {
        "missing facility or dangling/cross-facility study link": """
            SELECT 1 FROM patients WHERE facility_id IS NULL
            UNION ALL
            SELECT 1 FROM studies s LEFT JOIN patients p ON p.id=s.patient_id
            LEFT JOIN patient_directory d ON d.id=s.patient_directory_id
            WHERE (s.patient_id IS NOT NULL AND (p.id IS NULL OR p.facility_id IS NOT s.facility_id))
               OR (s.patient_directory_id IS NOT NULL AND (d.id IS NULL OR d.facility_id IS NOT s.facility_id))""",
        "incompatible HMACs on an explicit study link": f"""
            SELECT 1 FROM studies s JOIN patients p ON p.id=s.patient_id
            JOIN patient_directory d ON d.id=s.patient_directory_id
            WHERE p.source_pid_hmac IS NOT NULL AND {digest} IS NOT NULL
            AND p.source_pid_hmac <> {digest}""",
    }
    if "patient_code" in directory:
        checks["duplicate patient code"] = """
            SELECT 1 FROM patient_directory WHERE patient_code IS NOT NULL
            GROUP BY upper(patient_code) HAVING COUNT(*) > 1
        """
    if "national_id_hmac" in directory:
        checks["conflicting directory HMAC"] = """
            SELECT 1 FROM patient_directory WHERE national_id_hmac IS NOT NULL
            GROUP BY facility_id, national_id_hmac HAVING COUNT(*) > 1
        """
    if "birth_date" in directory:
        checks["birth_year disagrees with birth_date"] = """
            SELECT 1 FROM patient_directory WHERE birth_date IS NOT NULL AND
              (birth_year IS NULL OR length(birth_date) <> 10 OR birth_year <> CAST(substr(birth_date,1,4) AS INTEGER))
        """
    legacy_columns = _cot(conn, "patients")
    if "legacy_source_pid_hmac" in legacy_columns:
        checks["legacy_source_pid_hmac has an independent value"] = """
            SELECT 1 FROM patients WHERE legacy_source_pid_hmac IS NOT NULL
            AND legacy_source_pid_hmac IS NOT source_pid_hmac
        """
    if "pid_hmac_scope_version" in legacy_columns:
        checks["pre-facility HMAC requires identity reconciliation"] = """
            SELECT 1 FROM patients WHERE source_pid_hmac IS NOT NULL AND pid_hmac_scope_version <> 1
        """
    for issue, sql in checks.items():
        if _mot(conn, sql):
            raise LoiChuanHoa(f"Unsafe patient consolidation: {issue}")
    conn.execute(f"""CREATE TEMP TABLE patient_identity_map AS
        WITH evidence(legacy_id, directory_id) AS (
            SELECT patient_id, patient_directory_id FROM studies
            WHERE patient_id IS NOT NULL AND patient_directory_id IS NOT NULL
            UNION
            SELECT p.id, d.id FROM patients p JOIN patient_directory d
              ON p.facility_id=d.facility_id AND p.source_pid_hmac={digest}
        )
        SELECT p.id AS legacy_id, e.directory_id, coalesce(e.directory_id,p.id) AS canonical_id
        FROM patients p LEFT JOIN evidence e ON e.legacy_id=p.id
    """)
    for key in ("legacy_id", "canonical_id"):
        if _mot(conn, f"SELECT 1 FROM temp.patient_identity_map GROUP BY {key} HAVING COUNT(*) > 1"):
            raise LoiChuanHoa("Unsafe patient consolidation: non-bijective identity evidence")
    if _mot(conn, """SELECT 1 FROM temp.patient_identity_map m JOIN patient_directory d
                    ON d.id=m.legacy_id WHERE m.directory_id IS NOT d.id"""):
        raise LoiChuanHoa("Unsafe patient consolidation: colliding legacy and directory identifiers")
    conn.execute("CREATE UNIQUE INDEX temp.patient_identity_legacy_id ON patient_identity_map(legacy_id)")
    matched, legacy_only = _mot(conn, """
        SELECT count(directory_id), count(*) - count(directory_id) FROM temp.patient_identity_map
    """)
    directory_count = _mot(conn, "SELECT count(*) FROM patient_directory")[0]
    return {"matched": matched, "legacy_only": legacy_only, "directory_only": directory_count - matched}


def _merge_patients(conn: sqlite3.Connection) -> None:
    temp_name = "patients__normalized"
    ddl, indexes = _ddl_orm("patients", temp_name)
    conn.execute(ddl)
    expected_objects = {
        "ix_patient_directory_facility_id", "ix_patient_directory_patient_code",
        "ix_patients_facility_id", "ix_patients__normalized_facility_id",
        "uq_patient_facility_legacy_source_pid_hmac", "uq_patient_facility_source_pid_hmac",
        "uq_patients_source_pid_hmac",
    }
    for source in ("patients", "patient_directory"):
        for kind, name, _, _ in _doi_tuong(conn, source):
            if kind in ("index", "trigger") and name not in expected_objects:
                raise LoiChuanHoa(f"Patient source contains an unmapped {kind}: {name}.")
    directory_columns = _cot(conn, "patient_directory")
    target_columns = _cot(conn, temp_name)
    retired_patient_columns = set(COT_NGHI_HUU.get("patients", ()))
    unknown_directory_columns = directory_columns - target_columns - retired_patient_columns
    known_legacy_columns = {
        "id", "anonymized_pid", "source_pid_hmac", "pid_hmac_key_id", "age_bucket", "menopausal_status",
        "created_at", "legacy_source_pid_hmac", "pid_hmac_scope_version", "facility_id",
    }
    unknown_legacy_columns = _cot(conn, "patients") - known_legacy_columns
    if unknown_directory_columns or unknown_legacy_columns:
        raise LoiChuanHoa("Patient source contains unmapped columns. Review the source before consolidation.")
    kept_directory_columns = sorted(directory_columns & target_columns)
    columns = ", ".join(f'"{column}"' for column in kept_directory_columns)
    values = ", ".join(
        "CASE d.is_active WHEN 'true' THEN 1 WHEN 'false' THEN 0 ELSE d.is_active END"
        if column == "is_active" else f'd."{column}"'
        for column in kept_directory_columns
    )
    conn.execute(f"""INSERT INTO {temp_name}
        ({columns})
        SELECT {values}
        FROM patient_directory d
    """)
    conn.execute(f"""INSERT INTO {temp_name}
        (id, facility_id, created_at, updated_at)
        SELECT p.id, p.facility_id, p.created_at, NULL
        FROM patients p JOIN temp.patient_identity_map m ON m.legacy_id=p.id
        WHERE m.directory_id IS NULL
    """)
    conn.execute("DROP TABLE patients")
    conn.execute("DROP TABLE patient_directory")
    conn.execute(f"ALTER TABLE {temp_name} RENAME TO patients")
    for sql in indexes:
        conn.execute(sql)


def _fingerprint(conn: sqlite3.Connection, *, omit_audit_id: int | None = None) -> str:
    """Hash the schema and stored values without emitting any patient or user data."""
    digest = hashlib.sha256()
    for obj in _doi_tuong(conn):
        digest.update(repr(tuple(obj)).encode())
        kind, name, _, _ = obj
        if kind != "table":
            continue
        metadata = conn.execute(f'PRAGMA table_info("{name}")').fetchall()
        primary_key = sorted((col for col in metadata if col[5]), key=lambda col: col[5])
        order = ", ".join('"' + col[1].replace('"', '""') + '"' for col in primary_key or metadata)
        table = '"' + name.replace('"', '""') + '"'
        where = ""
        if name == "audit_logs" and omit_audit_id is not None:
            audit_pk = "audit_log_id" if any(col[1] == "audit_log_id" for col in metadata) else "id"
            where = f" WHERE {audit_pk} <> ?"
        params = (omit_audit_id,) if where else ()
        for row in conn.execute(f"SELECT * FROM {table}{where} ORDER BY {order}", params):
            digest.update(b"row")
            for value in row:
                if isinstance(value, str):
                    digest.update(f"text:{len(value)}:".encode())
                    for offset in range(0, len(value), 65536):
                        digest.update(value[offset:offset + 65536].encode())
                elif isinstance(value, bytes):
                    digest.update(f"blob:{len(value)}:".encode())
                    digest.update(value)
                else:
                    digest.update(f"scalar:{value!r};".encode())
    return digest.hexdigest()


def _tai_tao_bang(conn, bang, create_sql, index_sql, giu_doi_tuong, ten_tam, ghi_de=None, *, compare_values=False):
    """Rebuild a table by copying common columns and applying declared value transforms."""
    cot_cu = _cot(conn, bang)
    conn.execute(create_sql)
    ghi_de = dict(ghi_de or {})
    if bang == "studies" and "is_demo" not in cot_cu:
        ghi_de.pop("is_demo", None)
    cot_moi = _cot_theo_thu_tu(conn, ten_tam)
    unknown = cot_cu - set(cot_moi) - set(COT_NGHI_HUU.get(bang, ()))
    if unknown:
        raise LoiChuanHoa(f"{bang} contains unmapped columns: {', '.join(sorted(unknown))}")
    chon = [(c, ghi_de.get(c, f'"{c}"')) for c in cot_moi if c in cot_cu or c in ghi_de]
    danh_sach = ", ".join(f'"{c}"' for c, _e in chon)
    source = f'SELECT {", ".join(e for _c, e in chon)} FROM "{bang}"'
    conn.execute(f'INSERT INTO "{ten_tam}" ({danh_sach}) {source}')
    so_cu = conn.execute(f'SELECT COUNT(*) FROM "{bang}"').fetchone()[0]
    so_moi = conn.execute(f'SELECT COUNT(*) FROM "{ten_tam}"').fetchone()[0]
    if so_cu != so_moi:
        raise LoiChuanHoa(f"row count changed while rebuilding {bang}")
    if compare_values:
        target = f'SELECT {danh_sach} FROM "{ten_tam}"'
        if any(_mot(conn, f"SELECT 1 FROM ({a} EXCEPT {b}) LIMIT 1") for a, b in ((source, target), (target, source))):
            raise LoiChuanHoa(f"row content changed while rebuilding {bang}")
    conn.execute(f'DROP TABLE "{bang}"')
    conn.execute(f'ALTER TABLE "{ten_tam}" RENAME TO "{bang}"')
    for sql in index_sql:
        conn.execute(sql)
    for sql in giu_doi_tuong:
        conn.execute(sql)


def dangling_foreign_keys(conn: sqlite3.Connection) -> set[tuple[str, str]]:
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    return {
        (table, fk[2])
        for table in tables
        for fk in conn.execute(f'PRAGMA foreign_key_list("{table}")')
        if fk[2] not in tables
    }


def _kiem_tra_sau(conn: sqlite3.Connection, *, inherited_dangling: frozenset = frozenset()) -> None:
    unexpected = dangling_foreign_keys(conn) - inherited_dangling
    if unexpected:
        table, parent = min(unexpected)
        raise LoiChuanHoa(f"{table} references missing table {parent}")
    if conn.execute("PRAGMA foreign_key_check").fetchall():
        raise LoiChuanHoa("foreign key violations after schema normalization")
    if conn.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
        raise LoiChuanHoa("integrity_check failed after schema normalization")


def _chay_trong_giao_dich(conn: sqlite3.Connection, ham, *, inherited_dangling: frozenset = frozenset()) -> None:
    if conn.in_transaction:
        raise LoiChuanHoa("schema normalization needs a connection without an open transaction")
    fk = bool(conn.execute("PRAGMA foreign_keys").fetchone()[0])
    conn.execute("PRAGMA foreign_keys = OFF")
    # Table rebuilds rename a fresh table over the dropped one; legacy mode leaves views/triggers untouched.
    legacy_alter = conn.execute("PRAGMA legacy_alter_table").fetchone()[0]
    conn.execute("PRAGMA legacy_alter_table = ON")
    try:
        conn.execute("BEGIN IMMEDIATE")
        ham()
        _kiem_tra_sau(conn, inherited_dangling=inherited_dangling)
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.execute(f"PRAGMA legacy_alter_table = {legacy_alter}")
        if fk:
            conn.execute("PRAGMA foreign_keys = ON")


# --------------------------------------------------------------------------- up


# Canonical Vietnamese read views (2026-11-26: vw_* prefix, excludes replaced images from vw_ca_kham.so_anh).
VIEW_MOI = {
    "vw_benh_nhan": """CREATE VIEW vw_benh_nhan AS
SELECT
    p.patient_id AS ma_ho_so,
    p.patient_code AS ma_benh_nhan,
    CASE WHEN length(p.birth_date) >= 4 THEN CAST(substr(p.birth_date, 1, 4) AS INTEGER) ELSE NULL END AS nam_sinh,
    p.gender AS gioi_tinh,
    p.is_active AS dang_hoat_dong,
    p.facility_id AS ma_co_so,
    f.name AS co_so,
    (SELECT COUNT(*) FROM visits v WHERE v.patient_id = p.patient_id AND v.facility_id = p.facility_id) AS so_lan_kham,
    p.created_at AS thoi_diem_tao
FROM patients p
LEFT JOIN facilities f ON f.facility_id = p.facility_id""",
    "vw_ca_kham": """CREATE VIEW vw_ca_kham AS
SELECT
    v.visit_id AS ma_ca,
    v.patient_id AS ma_ho_so,
    d.patient_code AS ma_benh_nhan,
    v.visit_no AS so_luot_kham,
    v.visit_date AS ngay_kham,
    v.status AS trang_thai_kham,
    v.report_status AS trang_thai_bao_cao,
    v.ovary_side AS ben_buong_trung,
    v.clinical_indication AS chi_dinh_lam_sang,
    v.assignee_user_id AS ma_bac_si_phu_trach,
    u.full_name AS bac_si_phu_trach,
    v.facility_id AS ma_co_so,
    v.is_demo AS la_ca_demo,
    (
        SELECT COUNT(*)
        FROM images i
        WHERE i.visit_id = v.visit_id
          AND NOT EXISTS (SELECT 1 FROM images replacement WHERE replacement.replaces_image_id = i.image_id)
    ) AS so_anh,
    v.created_at AS thoi_diem_tao
FROM visits v
LEFT JOIN patients d ON d.patient_id = v.patient_id AND d.facility_id = v.facility_id
LEFT JOIN users u ON u.user_id = v.assignee_user_id AND u.facility_id = v.facility_id""",
    "vw_hinh_anh": """CREATE VIEW vw_hinh_anh AS
SELECT
    i.image_id AS ma_anh,
    i.visit_id AS ma_ca,
    i.filename AS ten_tep,
    i.laterality AS ben_buong_trung,
    i.quality_status AS trang_thai_chat_luong,
    i.width AS chieu_rong,
    i.height AS chieu_cao,
    i.pixel_spacing_mm AS ty_le_diem_anh_mm,
    i.calibration_source AS nguon_hieu_chuan,
    v.facility_id AS ma_co_so,
    i.created_at AS thoi_diem_tao
FROM images i
JOIN visits v ON v.visit_id = i.visit_id""",
    "vw_ket_qua_ai": """CREATE VIEW vw_ket_qua_ai AS
SELECT
    p.prediction_id AS ma_du_doan,
    p.image_id AS ma_anh,
    i.visit_id AS ma_ca,
    i.laterality AS ben_buong_trung,
    p.model_version AS phien_ban_mo_hinh,
    p.confidence_score AS do_tin_cay,
    p.iqa_score AS diem_chat_luong_anh,
    p.inference_time_ms AS thoi_gian_suy_luan_ms,
    v.facility_id AS ma_co_so,
    p.created_at AS thoi_diem_tao
FROM predictions p
JOIN images i ON i.image_id = p.image_id
JOIN visits v ON v.visit_id = i.visit_id""",
    "vw_danh_gia": """CREATE VIEW vw_danh_gia AS
SELECT
    r.review_id AS ma_danh_gia,
    r.image_id AS ma_anh,
    i.visit_id AS ma_ca,
    i.laterality AS ben_buong_trung,
    r.prediction_id AS ma_du_doan,
    r.doctor_user_id AS ma_bac_si,
    r.doctor_action AS hanh_dong_bac_si,
    r.lesion_type AS loai_ton_thuong,
    r.max_diameter_mm AS duong_kinh_lon_nhat_mm,
    r.ortho_diameter_mm AS duong_kinh_vuong_goc_mm,
    r.total_area_cm2 AS dien_tich_cm2,
    r.time_spent_seconds AS thoi_gian_thuc_hien_giay,
    (
        r.ground_truth_confirmed_at IS NOT NULL
        AND r.ground_truth_confirmed_by_user_id IS NOT NULL
        AND r.ground_truth_mask_sha256 IS NOT NULL
    ) AS la_ground_truth_chinh_thuc,
    v.facility_id AS ma_co_so,
    r.created_at AS thoi_diem_tao
FROM reviews r
JOIN images i ON i.image_id = r.image_id
JOIN visits v ON v.visit_id = i.visit_id""",
    "vw_nhat_ky_kiem_toan": """CREATE VIEW vw_nhat_ky_kiem_toan AS
SELECT
    a.audit_log_id AS ma_nhat_ky,
    a.created_at AS thoi_gian_ghi_nhan,
    a.action_type AS loai_hanh_dong,
    a.entity_name AS ten_thuc_the,
    a.entity_id AS ma_thuc_the,
    a.actor_id AS ma_nguoi_thao_tac,
    CASE WHEN json_valid(a.details) THEN
        nullif(coalesce(json_extract(a.details, '$.facility_id'),
                        json_extract(a.details, '$.actor_facility_context')), 'ALL')
    END AS ma_co_so
FROM audit_logs a""",
}

LEGACY_UNPREFIXED_VIEWS = (
    "studies",
    "benh_nhan",
    "ca_khao_sat",
    "hinh_anh",
    "ket_qua_ai",
    "ban_danh_gia",
    "nhat_ky_kiem_toan",
)


def _view_sql_for_legacy_schema(conn: sqlite3.Connection, sql: str) -> str:
    if _co_bang(conn, "visits") and "visit_id" in _cot(conn, "visits"):
        return sql
    study_table = "visits" if _co_bang(conn, "visits") else "studies"
    fk_visit = "visit_id" if _co_bang(conn, "images") and "visit_id" in _cot(conn, "images") else "study_id"
    replacements = {
        "p.patient_id": "p.id",
        "d.patient_id": "d.id",
        "f.facility_id": "f.id",
        "v.visit_id": "v.id",
        "v.visit_date": "v.study_date",
        "v.assignee_user_id": "v.assignee_id",
        "u.user_id": "u.id",
        "i.image_id": "i.id",
        "replacement.replaces_image_id": "replacement.replaces_image_id",
        "p.prediction_id": "p.id",
        "r.review_id": "r.id",
        "r.ground_truth_confirmed_by_user_id": "r.ground_truth_confirmed_by",
        "a.audit_log_id": "a.id",
        "a.created_at": "a.timestamp",
    }
    for new, old in replacements.items():
        sql = sql.replace(new, old)
    if fk_visit == "study_id":
        sql = sql.replace("i.visit_id", "i.study_id")
    if study_table == "studies":
        sql = re.sub(r"\bvisits\b", "studies", sql)
    return sql


def tao_view_tieng_viet(conn: sqlite3.Connection) -> None:
    if _co_bang(conn, "visits") and "visit_id" in _cot(conn, "visits"):
        for trg in ("trg_studies_view_insert", "trg_studies_view_update", "trg_studies_view_delete"):
            conn.execute(f'DROP TRIGGER IF EXISTS "{trg}"')
        for legacy_view in LEGACY_UNPREFIXED_VIEWS:
            conn.execute(f'DROP VIEW IF EXISTS "{legacy_view}"')
    for sql in VIEW_MOI.values():
        sql = _view_sql_for_legacy_schema(conn, sql)
        conn.execute(sql.replace("CREATE VIEW ", "CREATE VIEW IF NOT EXISTS ", 1))


def ap_dung_chuan_hoa(conn: sqlite3.Connection, *, expected_fingerprint: str | None = None) -> bool:
    """Apply the normalization in one transaction. Returns False when already applied."""
    if not can_chuan_hoa(conn):
        return False

    applied = False

    def thuc_hien():
        nonlocal applied
        if not can_chuan_hoa(conn):
            return
        _kiem_tra_tien_dieu_kien(conn)
        truoc = _doi_tuong(conn)
        before_digest = _fingerprint(conn)
        if expected_fingerprint is not None and before_digest != expected_fingerprint:
            raise LoiChuanHoa("Database changed after backup. Stop all writers before retrying.")
        identity_counts = _patient_identity_map(conn)
        dem_truoc = {b: _mot(conn, f'SELECT COUNT(*) FROM "{b}"')[0] for b in BANG_TAI_TAO}
        dem_truoc["patients"] = sum(identity_counts.values())

        # Existing grants are authoritative. Retiring a flag must never grant access.
        conn.execute("UPDATE users SET token_version = 1 WHERE token_version IS NULL")

        views = [row for row in truoc if row[0] == "view"]
        for _type, name, _tbl, _sql in views:
            conn.execute(f'DROP VIEW "{name}"')
        for name in TRIGGER_NGHI_HUU:
            conn.execute(f'DROP TRIGGER IF EXISTS "{name}"')
        conn.execute("DROP TABLE IF EXISTS manual_mask_drafts")
        _merge_patients(conn)

        trigger_orm = _trigger_orm()
        ten_trigger_orm = {_ten_trigger(sql) for sqls in trigger_orm.values() for sql in sqls}
        for bang in BANG_TAI_TAO:
            if bang == "patients":
                continue
            ten_tam = f"{bang}__normalized"
            create_sql, index_sql = _ddl_orm(bang, ten_tam)
            ten_index_orm = {sql.split()[3 if sql.startswith("CREATE UNIQUE") else 2] for sql in index_sql}
            giu = []
            for loai, ten, _tbl, sql in _doi_tuong(conn, bang):
                if loai == "index" and ten not in INDEX_NGHI_HUU and ten not in ten_index_orm:
                    giu.append(sql)
                if loai == "trigger" and ten not in TRIGGER_NGHI_HUU and ten not in ten_trigger_orm:
                    giu.append(sql)
            _tai_tao_bang(
                conn, bang, create_sql, index_sql, giu, ten_tam, ghi_de=GHI_DE_UP.get(bang)
            )
            for sql in trigger_orm.get(bang, []):
                conn.execute(sql)
        conn.execute("DROP TABLE temp.patient_identity_map")
        for _type, name, _tbl, sql in views:
            if name not in VIEW_MOI and name not in LEGACY_UNPREFIXED_VIEWS:
                conn.execute(sql)
        from backend.db.database import _ensure_audit_immutability, _ensure_region_snapshot_guards

        _ensure_audit_immutability(conn)
        _ensure_region_snapshot_guards(conn)
        tao_view_tieng_viet(conn)
        for (name,) in conn.execute("SELECT name FROM sqlite_schema WHERE type='view'").fetchall():
            identifier = '"' + name.replace('"', '""') + '"'
            try:
                conn.execute(f"SELECT * FROM {identifier} LIMIT 0")
            except sqlite3.OperationalError as exc:
                raise LoiChuanHoa(f"View {name} could not be preserved through normalization.") from exc

        dem_sau = {b: conn.execute(f'SELECT COUNT(*) FROM "{b}"').fetchone()[0] for b in BANG_TAI_TAO}
        if dem_sau != dem_truoc:
            raise LoiChuanHoa("row counts changed during schema normalization")
        conn.execute(
            "INSERT INTO audit_logs (entity_name, entity_id, action_type, actor_id, details, timestamp) "
            "VALUES ('schema', ?, 'SCHEMA_MIGRATION_UP', ?, ?, ?)",
            (
                MA_MIGRATION,
                ACTOR_MIGRATION,
                json.dumps({
                    "before_fingerprint": before_digest,
                    "after_fingerprint": _fingerprint(conn),
                    "row_counts": dem_sau,
                    "patient_identity_counts": identity_counts,
                }),
                datetime.now(UTC).isoformat(sep=" "),
            ),
        )

        applied = True

    _chay_trong_giao_dich(conn, thuc_hien)
    return applied


def ap_dung_chuan_hoa_khi_khoi_dong(conn: sqlite3.Connection) -> None:
    """Keep patient consolidation offline so the verified backup is always available."""
    if _co_bang(conn, "patient_directory") or (
        _co_bang(conn, "patients") and "display_name" not in _cot(conn, "patients")
    ):
        raise LoiChuanHoa(
            "Database patient schema predates the 2026-11-24 normalization. Stop all writers and run "
            "'.venv/Scripts/python.exe scripts/apply_schema_normalization.py --db <path>'."
        )


# --------------------------------------------------------------------------- down

def ha_cap_chuan_hoa(conn: sqlite3.Connection, backup: sqlite3.Connection, *, migration_id=MA_MIGRATION) -> None:
    """Restore the verified pre-migration snapshot only if the normalized database is unchanged."""
    def thuc_hien():
        audit_cols = _cot(conn, "audit_logs")
        audit_pk = "audit_log_id" if "audit_log_id" in audit_cols else "id"
        audit_ts = "created_at" if "created_at" in audit_cols else "timestamp"
        row = _mot(conn, f"""
            SELECT {audit_pk}, details, {audit_ts} FROM audit_logs WHERE entity_name='schema' AND entity_id=?
            AND action_type='SCHEMA_MIGRATION_UP' ORDER BY {audit_pk} DESC LIMIT 1
        """, migration_id)
        if row is None or (migration_id == MA_MIGRATION and can_chuan_hoa(conn)):
            raise LoiChuanHoa("No active migration to roll back.")
        up_id, details, timestamp = row
        data = json.loads(details)
        if _fingerprint(conn, omit_audit_id=up_id) != data.get("after_fingerprint"):
            raise LoiChuanHoa("Database changed since normalization. Keep the database and recover forward.")
        if _fingerprint(backup) != data.get("before_fingerprint"):
            raise LoiChuanHoa("Backup does not match the pre-migration database.")
        for kind, name, _, _ in _doi_tuong(conn):
            if kind in ("trigger", "view"):
                conn.execute(f'DROP {kind} "{name}"')
        for kind, name, _, _ in _doi_tuong(conn):
            if kind == "table" and not name.startswith("sqlite_"):
                conn.execute(f'DROP TABLE "{name}"')
        original = _doi_tuong(backup)
        for kind, name, _, sql in original:
            if kind != "table" or name.startswith("sqlite_"):
                continue
            conn.execute(sql)
            placeholders = ", ".join("?" for _ in _cot_theo_thu_tu(backup, name))
            conn.executemany(f'INSERT INTO "{name}" VALUES ({placeholders})', backup.execute(f'SELECT * FROM "{name}"'))
        if _co_bang(backup, "sqlite_sequence"):
            conn.execute("DELETE FROM sqlite_sequence")
            conn.executemany("INSERT INTO sqlite_sequence VALUES (?, ?)", backup.execute("SELECT * FROM sqlite_sequence"))
        # INSTEAD OF triggers require their target views to exist first.
        for object_type in ("index", "view", "trigger"):
            for kind, _, _, sql in original:
                if kind == object_type:
                    conn.execute(sql)
        restored_cols = _cot(conn, "audit_logs")
        restored_ts = "created_at" if "created_at" in restored_cols else "timestamp"
        conn.executemany(
            f"INSERT INTO audit_logs (entity_name, entity_id, action_type, actor_id, details, {restored_ts}) "
            "VALUES ('schema', ?, ?, ?, ?, ?)",
            [
                (migration_id, "SCHEMA_MIGRATION_UP", ACTOR_MIGRATION, details, timestamp),
                (migration_id, "SCHEMA_MIGRATION_DOWN", ACTOR_MIGRATION, '{}', datetime.now(UTC).isoformat(sep=" ")),
            ],
        )

    # Hold a source read transaction for both fingerprint validation and data restoration.
    with backup:
        backup.execute("BEGIN")
        inherited = frozenset(dangling_foreign_keys(backup))
        _chay_trong_giao_dich(conn, thuc_hien, inherited_dangling=inherited)


def kiem_tra_postgres(connection) -> None:
    """PostgreSQL deployments need an equivalent reviewed migration; never run new code on the old shape."""
    from sqlalchemy import text

    stale = connection.execute(
        text(
            "SELECT table_name, column_name FROM information_schema.columns WHERE table_schema = current_schema() "
            "AND (table_name, column_name) IN (('users','role'),('users','is_global_admin'),('users','hospital'),"
            "('users','username'),('users','password_hash'),('patients','nationality'),('patients','birth_year'),"
            "('reviews','is_official_ground_truth'),('notifications','is_read'),('studies','patient_directory_id'))"
        )
    ).first()
    if stale is not None:
        raise LoiChuanHoa(
            f"PostgreSQL schema predates {MA_PRUNING} ({stale[0]}.{stale[1]}); apply the equivalent migration first."
        )


# --------------------------------------------------------------------------- 2026-11-25 schema pruning

BANG_PRUNING = (
    "users",
    "patients",
    "visits",
    "predictions",
    "reviews",
    "notifications",
    "hitl_sessions",
    "hitl_events",
    "region_caliper_events",
)

COT_PRUNING_20261125 = {
    "users": ("username", "password_hash", "must_change_password", "avatar", "tokens_revoked_at"),
    "patients": (
        "birth_year",
        "nationality",
        "legacy_patient_id",
        "anonymized_pid",
        "source_pid_hmac",
        "pid_hmac_key_id",
        "pseudonym_created_at",
    ),
    "visits": ("legacy_visit_code", "device_vendor"),
    "predictions": ("uncertainty_map_png",),
    "reviews": ("is_official_ground_truth",),
    "notifications": ("facility_id", "dedup_key"),
    "hitl_sessions": ("participant_code",),
    "hitl_events": ("event_id",),
    "region_caliper_events": ("coordinate_space", "source_width", "source_height"),
}


def can_pruning(conn: sqlite3.Connection) -> bool:
    """True when active_learning_queue or any pruned 2026-11-25 column still exists."""
    if _co_bang(conn, "active_learning_queue"):
        return True
    for bang, cols in COT_PRUNING_20261125.items():
        if _co_bang(conn, bang) and (_cot(conn, bang) & set(cols)):
            return True
    return False


def _clean_review_feedback_dict(feedback: dict) -> tuple[dict, bool]:
    cleaned = dict(feedback)
    changed = False
    if "orads_score" in cleaned:
        score = cleaned.pop("orads_score")
        if score not in (None, "") and not cleaned.get("orads"):
            cleaned["orads"] = score
        changed = True
    if "morphologyDesc" in cleaned:
        desc = cleaned.pop("morphologyDesc")
        if desc not in (None, "") and not cleaned.get("morphology_description"):
            cleaned["morphology_description"] = desc
        changed = True
    for dup_key in ("review_source", "doctor_action", "lesion_type", "clinical_notes"):
        if dup_key in cleaned:
            cleaned.pop(dup_key, None)
            changed = True
    return cleaned, changed


def ap_dung_pruning(conn: sqlite3.Connection, *, expected_fingerprint: str | None = None) -> bool:
    """Apply the 2026-11-25 schema pruning offline in one audited transaction."""
    if not can_pruning(conn):
        return False

    applied = False

    def thuc_hien():
        nonlocal applied
        if not can_pruning(conn):
            return

        from backend.db import clinical_hardening
        from backend.db.database import (
            Base,
            HITL_STUDY_GUARD_TRIGGERS_SQLITE,
            IMAGE_LINEAGE_TRIGGERS_SQLITE,
            _ensure_audit_immutability,
            _ensure_region_snapshot_guards,
        )

        had_hardening = clinical_hardening.applied(conn)
        before_digest = _fingerprint(conn)
        if expected_fingerprint is not None and before_digest != expected_fingerprint:
            raise LoiChuanHoa("Database changed after backup. Stop all writers before retrying.")

        if _co_bang(conn, "users") and "username" in _cot(conn, "users"):
            if _mot(
                conn,
                "SELECT 1 FROM users WHERE username IS NOT NULL GROUP BY username HAVING COUNT(*) > 1",
            ):
                raise LoiChuanHoa("Duplicate users.username prevents canonical actor_id mapping")
            username_map = dict(
                conn.execute("SELECT username, id FROM users WHERE username IS NOT NULL").fetchall()
            )
        else:
            username_map = {}

        if _co_bang(conn, "hitl_events") and "event_id" in _cot(conn, "hitl_events"):
            if _mot(
                conn,
                "SELECT 1 FROM hitl_events WHERE event_id IS NOT NULL GROUP BY event_id HAVING COUNT(*) > 1",
            ):
                raise LoiChuanHoa("Duplicate hitl_events.event_id prevents primary-key consolidation")

        before_tables = [
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_schema WHERE type='table' AND name NOT LIKE 'sqlite_%' "
                "AND name <> 'active_learning_queue'"
            ).fetchall()
        ]
        dem_truoc = {t: _mot(conn, f'SELECT COUNT(*) FROM "{t}"')[0] for t in before_tables}

        had_studies_view = (
            conn.execute("SELECT 1 FROM sqlite_schema WHERE type='view' AND name='studies'").fetchone() is not None
        )
        had_studies_triggers = (
            conn.execute(
                "SELECT 1 FROM sqlite_schema WHERE type='trigger' AND tbl_name='studies'"
            ).fetchone()
            is not None
        )

        # Drop views & triggers cleanly so table rebuilds and canonical actor_id updates succeed.
        for kind, name, _tbl, _sql in _doi_tuong(conn):
            if kind in ("view", "trigger"):
                conn.execute(f'DROP {kind} "{name}"')

        if username_map:
            for tbl in ("hitl_sessions", "hitl_events", "review_batches"):
                if not _co_bang(conn, tbl) or "actor_id" not in _cot(conn, tbl):
                    continue
                for old_actor, uid in username_map.items():
                    if old_actor and old_actor != uid:
                        conn.execute(f'UPDATE "{tbl}" SET actor_id = ? WHERE actor_id = ?', (uid, old_actor))
            if _co_bang(conn, "audit_logs"):
                for old_actor, uid in username_map.items():
                    if old_actor and old_actor != uid:
                        conn.execute(
                            "UPDATE audit_logs SET actor_id = ? "
                            "WHERE actor_id = ? AND action_type <> 'CLINICAL_CASE_SIGNOFF'",
                            (uid, old_actor),
                        )

    if _co_bang(conn, "reviews") and "hitl_feedback" in _cot(conn, "reviews"):
        rev_pk = "review_id" if "review_id" in _cot(conn, "reviews") else "id"
        for r_id, raw_fb in conn.execute(
            f"SELECT {rev_pk}, hitl_feedback FROM reviews WHERE hitl_feedback IS NOT NULL"
        ).fetchall():
            try:
                fb = json.loads(raw_fb) if isinstance(raw_fb, str) else raw_fb
            except (TypeError, ValueError):
                continue
            if isinstance(fb, dict):
                cleaned, changed = _clean_review_feedback_dict(fb)
                if changed:
                    conn.execute(
                        f"UPDATE reviews SET hitl_feedback = ? WHERE {rev_pk} = ?",
                        (json.dumps(cleaned, ensure_ascii=False), r_id),
                    )


RENAMED_SOURCE_COLS_20261126: dict[str, dict[str, str]] = {
    "facilities": {"facility_id": "id"},
    "users": {"user_id": "id"},
    "user_role_grants": {"user_role_grant_id": "id"},
    "pending_google_identity_links": {"pending_google_identity_link_id": "id"},
    "patients": {"patient_id": "id", "received_by_user_id": "received_by_id"},
    "visits": {
        "visit_id": "id",
        "visit_date": "study_date",
        "updated_at": "visit_updated_at",
        "assignee_user_id": "assignee_id",
    },
    "visit_number_sequences": {"visit_number_sequence_id": "id"},
    "images": {"image_id": "id"},
    "pending_file_deletions": {"pending_file_deletion_id": "id"},
    "predictions": {"prediction_id": "id"},
    "reviews": {
        "review_id": "id",
        "ground_truth_confirmed_by_user_id": "ground_truth_confirmed_by",
    },
    "audit_logs": {"audit_log_id": "id", "created_at": "timestamp"},
    "region_assignment_batches": {"assignment_request_id": "request_id", "actor_user_id": "actor_id"},
    "region_caliper_events": {"caliper_request_id": "request_id", "actor_user_id": "actor_id"},
    "review_batches": {"review_batch_id": "id"},
    "hitl_sessions": {"hitl_session_id": "id"},
    "hitl_events": {"hitl_event_id": "id", "hitl_session_id": "session_id"},
    "notifications": {"notification_id": "id", "recipient_user_id": "recipient_id"},
}


def _copy_overrides_20261126(
    conn: sqlite3.Connection, bang: str, *, include_age_conversion: bool = True
) -> tuple[dict[str, str], set[str]]:
    cot_cu = _cot(conn, bang)
    renames = RENAMED_SOURCE_COLS_20261126.get(bang, {})
    overrides: dict[str, str] = {}
    ignored_old = set(COT_PRUNING_20261125.get(bang, ()))
    for new_col, old_col in renames.items():
        if new_col not in cot_cu and old_col in cot_cu:
            overrides[new_col] = f'"{old_col}"'
            ignored_old.add(old_col)
    if bang == "users" and "token_version" in cot_cu:
        overrides["token_version"] = "COALESCE(token_version, 1)"
    elif bang == "visits" and include_age_conversion and "patient_age" in cot_cu:
        from backend.db import clinical_hardening

        overrides["patient_age"] = clinical_hardening._age_storage
    elif bang == "hitl_events" and "event_id" in cot_cu:
        pk_src = "hitl_event_id" if "hitl_event_id" in cot_cu else "id"
        target_pk = "hitl_event_id" if "hitl_event_id" in cot_cu or pk_src == "id" else "id"
        overrides[target_pk] = f'COALESCE(NULLIF(event_id, \'\'), "{pk_src}")'
        ignored_old.add("event_id")
    return overrides, ignored_old


def _rebuild_table_from_metadata(
    conn: sqlite3.Connection,
    bang: str,
    target_table,
    *,
    ignored_old: set[str],
    overrides: dict[str, str],
) -> None:
    dialect = sqlite_dialect.dialect()
    ten_tam = f"{bang}__migrated"
    temp_meta = MetaData()
    for t in target_table.metadata.sorted_tables:
        t.to_metadata(temp_meta)
    temporary = target_table.to_metadata(temp_meta, name=ten_tam)
    for idx in list(temporary.indexes):
        temporary.indexes.discard(idx)
    create_sql = str(CreateTable(temporary).compile(dialect=dialect))
    create_sql = create_sql.replace(f"REFERENCES {ten_tam} (", f"REFERENCES {bang} (")
    index_sql = [str(CreateIndex(idx).compile(dialect=dialect)) for idx in target_table.indexes]

    cot_cu = _cot(conn, bang)
    conn.execute(create_sql)
    cot_moi = _cot_theo_thu_tu(conn, ten_tam)
    unknown = cot_cu - set(cot_moi) - ignored_old
    if unknown:
        raise LoiChuanHoa(f"{bang} contains unmapped columns: {', '.join(sorted(unknown))}")
    chon = [(c, overrides.get(c, f'"{c}"')) for c in cot_moi if c in cot_cu or c in overrides]
    danh_sach = ", ".join(f'"{c}"' for c, _e in chon)
    source = f'SELECT {", ".join(e for _c, e in chon)} FROM "{bang}"'
    conn.execute(f'INSERT INTO "{ten_tam}" ({danh_sach}) {source}')
    if conn.execute(f'SELECT COUNT(*) FROM "{bang}"').fetchone()[0] != conn.execute(
        f'SELECT COUNT(*) FROM "{ten_tam}"'
    ).fetchone()[0]:
        raise LoiChuanHoa(f"row count changed while rebuilding {bang}")
    conn.execute(f'DROP TABLE "{bang}"')
    conn.execute(f'ALTER TABLE "{ten_tam}" RENAME TO "{bang}"')
    for sql in index_sql:
        conn.execute(sql)


def _rewrite_legacy_actor_usernames(conn: sqlite3.Connection) -> None:
    if not _co_bang(conn, "users") or "username" not in _cot(conn, "users"):
        return
    if _mot(conn, "SELECT 1 FROM users WHERE username IS NOT NULL GROUP BY username HAVING COUNT(*) > 1"):
        raise LoiChuanHoa("Duplicate users.username prevents canonical actor_id mapping")
    user_pk = "user_id" if "user_id" in _cot(conn, "users") else "id"
    username_map = dict(
        conn.execute(f"SELECT username, {user_pk} FROM users WHERE username IS NOT NULL").fetchall()
    )
    if not username_map:
        return
    for tbl in ("hitl_sessions", "hitl_events", "review_batches"):
        if not _co_bang(conn, tbl) or "actor_id" not in _cot(conn, tbl):
            continue
        for old_actor, uid in username_map.items():
            if old_actor and old_actor != uid:
                conn.execute(f'UPDATE "{tbl}" SET actor_id = ? WHERE actor_id = ?', (uid, old_actor))
    if _co_bang(conn, "audit_logs"):
        for old_actor, uid in username_map.items():
            if old_actor and old_actor != uid:
                conn.execute(
                    "UPDATE audit_logs SET actor_id = ? "
                    "WHERE actor_id = ? AND action_type <> 'CLINICAL_CASE_SIGNOFF'",
                    (uid, old_actor),
                )


def ap_dung_pruning(conn: sqlite3.Connection, *, expected_fingerprint: str | None = None) -> bool:
    """Apply the 2026-11-25 schema pruning (and upgrade to canonical keys/naming) offline in one audited transaction."""
    if not can_pruning(conn):
        return False

    applied = False

    def thuc_hien():
        nonlocal applied
        if not can_pruning(conn):
            return

        from backend.db import clinical_hardening
        from backend.db.database import (
            Base,
            HITL_STUDY_GUARD_TRIGGERS_SQLITE,
            IMAGE_LINEAGE_TRIGGERS_SQLITE,
            _ensure_audit_immutability,
            _ensure_region_snapshot_guards,
        )

        had_hardening = clinical_hardening.applied(conn)
        before_digest = _fingerprint(conn)
        if expected_fingerprint is not None and before_digest != expected_fingerprint:
            raise LoiChuanHoa("Database changed after backup. Stop all writers before retrying.")

        if _co_bang(conn, "hitl_events") and "event_id" in _cot(conn, "hitl_events"):
            if _mot(
                conn,
                "SELECT 1 FROM hitl_events WHERE event_id IS NOT NULL GROUP BY event_id HAVING COUNT(*) > 1",
            ):
                raise LoiChuanHoa("Duplicate hitl_events.event_id prevents primary-key consolidation")

        before_tables = [
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_schema WHERE type='table' AND name NOT LIKE 'sqlite_%' "
                "AND name <> 'active_learning_queue'"
            ).fetchall()
        ]
        dem_truoc = {t: _mot(conn, f'SELECT COUNT(*) FROM "{t}"')[0] for t in before_tables}

        # Drop views & triggers cleanly so table rebuilds and canonical actor_id updates succeed.
        for kind, name, _tbl, _sql in _doi_tuong(conn):
            if kind in ("view", "trigger"):
                conn.execute(f'DROP {kind} "{name}"')

        _rewrite_legacy_actor_usernames(conn)

        if _co_bang(conn, "reviews") and "hitl_feedback" in _cot(conn, "reviews"):
            for r_id, raw_fb in conn.execute(
                "SELECT %s, hitl_feedback FROM reviews WHERE hitl_feedback IS NOT NULL"
                % ("review_id" if "review_id" in _cot(conn, "reviews") else "id")
            ).fetchall():
                try:
                    fb = json.loads(raw_fb) if isinstance(raw_fb, str) else raw_fb
                except (TypeError, ValueError):
                    continue
                if isinstance(fb, dict):
                    cleaned, changed = _clean_review_feedback_dict(fb)
                    if changed:
                        pk_col = "review_id" if "review_id" in _cot(conn, "reviews") else "id"
                        conn.execute(
                            f"UPDATE reviews SET hitl_feedback = ? WHERE {pk_col} = ?",
                            (json.dumps(cleaned, ensure_ascii=False), r_id),
                        )

        conn.execute("DROP TABLE IF EXISTS active_learning_queue")

        # This historical step still operates on English tables. Keep their
        # existing FK and CHECK definitions for the physical rename migration.
        if "event_id" in _cot(conn, "hitl_events"):
            pk = "hitl_event_id" if "hitl_event_id" in _cot(conn, "hitl_events") else "id"
            conn.execute(
                f'UPDATE hitl_events SET "{pk}" = event_id '
                f'WHERE event_id IS NOT NULL AND event_id <> \'\' AND "{pk}" IS NOT event_id'
            )
        for bang, retired in COT_PRUNING_20261125.items():
            columns = set(retired) & _cot(conn, bang)
            if not columns:
                continue
            for _seq, index, _unique, origin, _partial in conn.execute(f'PRAGMA index_list("{bang}")'):
                quoted = '"' + index.replace('"', '""') + '"'
                if origin == "c" and columns.intersection(
                    row[2] for row in conn.execute(f"PRAGMA index_info({quoted})")
                ):
                    conn.execute(f"DROP INDEX {quoted}")
            for column in sorted(columns):
                conn.execute(f'ALTER TABLE "{bang}" DROP COLUMN "{column}"')

        if had_hardening:
            clinical_hardening._install_guards(conn)
        else:
            tao_view_tieng_viet(conn)
            _ensure_audit_immutability(conn)
            if _co_bang(conn, "hitl_events") and _co_bang(conn, "hitl_sessions") and _co_bang(conn, "images"):
                for sql in HITL_STUDY_GUARD_TRIGGERS_SQLITE:
                    conn.execute(clinical_hardening._canonical_sql(sql))
            if _co_bang(conn, "images"):
                for sql in IMAGE_LINEAGE_TRIGGERS_SQLITE:
                    conn.execute(clinical_hardening._canonical_sql(sql))
            _ensure_region_snapshot_guards(conn)

        for (name,) in conn.execute("SELECT name FROM sqlite_schema WHERE type='view'").fetchall():
            ident = '"' + name.replace('"', '""') + '"'
            conn.execute(f"SELECT * FROM {ident} LIMIT 0")

        if had_hardening:
            failures = clinical_hardening.preflight(conn)
            if failures:
                raise LoiChuanHoa(
                    f"Clinical integrity preflight failed after pruning: {json.dumps(failures, sort_keys=True)}"
                )

        dem_sau = {t: _mot(conn, f'SELECT COUNT(*) FROM "{t}"')[0] for t in before_tables}
        if dem_sau != dem_truoc:
            raise LoiChuanHoa("Row counts changed during schema pruning")

        audit_ts = "created_at" if "created_at" in _cot(conn, "audit_logs") else "timestamp"
        conn.execute(
            f"INSERT INTO audit_logs (entity_name, entity_id, action_type, actor_id, details, {audit_ts}) "
            "VALUES ('schema', ?, 'SCHEMA_MIGRATION_UP', ?, ?, ?)",
            (
                MA_PRUNING,
                ACTOR_MIGRATION,
                json.dumps(
                    {
                        "before_fingerprint": before_digest,
                        "after_fingerprint": _fingerprint(conn),
                        "row_counts": dem_sau,
                        "dropped_tables": ["active_learning_queue"],
                    }
                ),
                datetime.now(UTC).isoformat(sep=" "),
            ),
        )
        applied = True

    _chay_trong_giao_dich(conn, thuc_hien)
    return applied


# --------------------------------------------------------------------------- 2026-11-26 canonical keys & naming


def can_chuan_hoa_khoa_va_ten(conn: sqlite3.Connection) -> bool:
    """True when tables/views/indexes/triggers have not yet been upgraded to 2026-11-26 canonical naming."""
    if not _co_bang(conn, "visits"):
        return False
    for bang, renames in RENAMED_SOURCE_COLS_20261126.items():
        if not _co_bang(conn, bang):
            continue
        cols = _cot(conn, bang)
        for new_col, old_col in renames.items():
            if new_col not in cols and old_col in cols:
                return True
    objects = {row[1] for row in _doi_tuong(conn)}
    if objects & set(LEGACY_UNPREFIXED_VIEWS):
        return True
    if not set(VIEW_MOI.keys()).issubset(objects):
        return True
    legacy_names = {
        "uq_study_source_content_sha256",
        "uq_patients_id_facility",
        "uq_prediction_id_image",
        "uq_session_task_seq",
        "ix_studies_facility_status_created",
        "ix_studies_facility_assignee_status",
        "uq_studies_visit_no",
        "uq_studies_idempotency_key_digest",
        "trg_studies_view_insert",
        "trg_studies_view_update",
        "trg_studies_view_delete",
        "trg_hitl_event_study_match_insert",
        "trg_hitl_event_study_match_update",
        "trg_hitl_session_study_guard",
    }
    return bool(objects & legacy_names)


def ap_dung_chuan_hoa_khoa_va_ten(
    conn: sqlite3.Connection, *, expected_fingerprint: str | None = None
) -> bool:
    """Upgrade an existing SQLite database to 2026-11-26 canonical PK/FK/column/view names."""
    if not can_chuan_hoa_khoa_va_ten(conn):
        return False

    applied = False

    def thuc_hien():
        nonlocal applied
        if not can_chuan_hoa_khoa_va_ten(conn):
            return

        from backend.db import clinical_hardening
        from backend.db.database import (
            Base,
            HITL_STUDY_GUARD_TRIGGERS_SQLITE,
            IMAGE_LINEAGE_TRIGGERS_SQLITE,
            _ensure_audit_immutability,
            _ensure_region_snapshot_guards,
        )

        had_hardening = clinical_hardening.applied(conn)
        before_digest = _fingerprint(conn)
        if expected_fingerprint is not None and before_digest != expected_fingerprint:
            raise LoiChuanHoa("Database changed after backup. Stop all writers before retrying.")

        before_tables = [
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_schema WHERE type='table' AND name NOT LIKE 'sqlite_%' "
                "AND name <> 'active_learning_queue'"
            ).fetchall()
        ]
        dem_truoc = {t: _mot(conn, f'SELECT COUNT(*) FROM "{t}"')[0] for t in before_tables}

        for kind, name, _tbl, _sql in _doi_tuong(conn):
            if kind in ("view", "trigger"):
                conn.execute(f'DROP {kind} "{name}"')

        _rewrite_legacy_actor_usernames(conn)
        conn.execute("DROP TABLE IF EXISTS active_learning_queue")

        target_metadata = clinical_hardening.sqlite_metadata(Base.metadata) if had_hardening else Base.metadata
        for target_table in target_metadata.sorted_tables:
            bang = target_table.name
            if not _co_bang(conn, bang):
                continue
            overrides, ignored_old = _copy_overrides_20261126(conn, bang, include_age_conversion=had_hardening)
            _rebuild_table_from_metadata(
                conn,
                bang,
                target_table,
                ignored_old=ignored_old,
                overrides=overrides,
            )

        if had_hardening:
            clinical_hardening._install_guards(conn)
        else:
            tao_view_tieng_viet(conn)
            _ensure_audit_immutability(conn)
            if _co_bang(conn, "hitl_events") and _co_bang(conn, "hitl_sessions") and _co_bang(conn, "images"):
                for sql in HITL_STUDY_GUARD_TRIGGERS_SQLITE:
                    conn.execute(clinical_hardening._canonical_sql(sql))
            if _co_bang(conn, "images"):
                for sql in IMAGE_LINEAGE_TRIGGERS_SQLITE:
                    conn.execute(clinical_hardening._canonical_sql(sql))
            _ensure_region_snapshot_guards(conn)

        for (name,) in conn.execute("SELECT name FROM sqlite_schema WHERE type='view'").fetchall():
            ident = '"' + name.replace('"', '""') + '"'
            conn.execute(f"SELECT * FROM {ident} LIMIT 0")

        if had_hardening:
            failures = clinical_hardening.preflight(conn)
            if failures:
                raise LoiChuanHoa(
                    f"Clinical integrity preflight failed after canonical naming upgrade: {json.dumps(failures, sort_keys=True)}"
                )

        dem_sau = {t: _mot(conn, f'SELECT COUNT(*) FROM "{t}"')[0] for t in before_tables}
        if dem_sau != dem_truoc:
            raise LoiChuanHoa("Row counts changed during canonical naming upgrade")

        conn.execute(
            "INSERT INTO audit_logs (entity_name, entity_id, action_type, actor_id, details, created_at) "
            "VALUES ('schema', ?, 'SCHEMA_MIGRATION_UP', ?, ?, ?)",
            (
                MA_CHUAN_HOA_20261126,
                ACTOR_MIGRATION,
                json.dumps(
                    {
                        "before_fingerprint": before_digest,
                        "after_fingerprint": _fingerprint(conn),
                        "row_counts": dem_sau,
                    }
                ),
                datetime.now(UTC).isoformat(sep=" "),
            ),
        )
        applied = True

    _chay_trong_giao_dich(conn, thuc_hien)
    return applied



# --------------------------------------------------------------------------- 2026-11-26 physical Vietnamese schema
MA_VIET_HOA_20261126 = "20261126_physical_vietnamese_schema"

ANH_XA_BANG_VIET_HOA = {
    "audit_logs": "nhat_ky_kiem_toan",
    "auth_rate_limits": "gioi_han_xac_thuc",
    "case_leases": "khoa_ca_kham",
    "facilities": "co_so_y_te",
    "hitl_events": "su_kien_tuong_tac",
    "hitl_sessions": "phien_tuong_tac",
    "images": "hinh_anh",
    "notifications": "thong_bao",
    "patients": "benh_nhan",
    "pending_file_deletions": "hang_doi_xoa_tep",
    "pending_google_identity_links": "yeu_cau_lien_ket_google",
    "predictions": "ket_qua_ai",
    "region_assignment_batches": "dot_gan_vung",
    "region_caliper_events": "su_kien_do_vung",
    "review_batches": "dot_danh_gia",
    "reviews": "danh_gia",
    "user_role_grants": "phan_quyen_nguoi_dung",
    "users": "nguoi_dung",
    "visit_number_sequences": "bo_dem_ca_kham",
    "visits": "ca_kham",
}

KHOA_CHINH_THEO_BANG_VIET_HOA = {
    "nhat_ky_kiem_toan": "nhat_ky_kiem_toan_id",
    "khoa_ca_kham": "ca_kham_id",
    "co_so_y_te": "co_so_y_te_id",
    "su_kien_tuong_tac": "su_kien_tuong_tac_id",
    "phien_tuong_tac": "phien_tuong_tac_id",
    "hinh_anh": "hinh_anh_id",
    "thong_bao": "thong_bao_id",
    "benh_nhan": "benh_nhan_id",
    "hang_doi_xoa_tep": "hang_doi_xoa_tep_id",
    "yeu_cau_lien_ket_google": "yeu_cau_lien_ket_google_id",
    "ket_qua_ai": "ket_qua_ai_id",
    "dot_gan_vung": "dot_gan_vung_id",
    "su_kien_do_vung": "su_kien_do_vung_id",
    "dot_danh_gia": "dot_danh_gia_id",
    "danh_gia": "danh_gia_id",
    "phan_quyen_nguoi_dung": "phan_quyen_nguoi_dung_id",
    "nguoi_dung": "nguoi_dung_id",
    "bo_dem_ca_kham": "bo_dem_ca_kham_id",
    "ca_kham": "ca_kham_id",
}

ANH_XA_COT_VIET_HOA = {
    "audit_log_id": "nhat_ky_kiem_toan_id",
    "entity_name": "ten_thuc_the",
    "entity_id": "thuc_the_id",
    "action_type": "loai_hanh_dong",
    "actor_id": "nguoi_thao_tac_id",
    "details": "chi_tiet_json",
    "created_at": "tao_luc",
    "timestamp": "tao_luc",

    "subject_key": "khoa_dinh_danh",
    "window_started_at": "thoi_gian_bat_dau_so",
    "attempt_count": "so_lan_thu",

    "facility_id": "co_so_y_te_id",
    "facility_code": "ma_co_so_viet_tat",
    "name": "ten",
    "is_active": "kich_hoat",
    "config": "cau_hinh_json",

    "pending_file_deletion_id": "hang_doi_xoa_tep_id",
    "relative_path": "duong_dan_tuong_doi",

    "visit_number_sequence_id": "bo_dem_ca_kham_id",
    "next_value": "gia_tri_tiep_theo",

    "user_id": "nguoi_dung_id",
    "email": "email",
    "email_verified": "email_da_xac_thuc",
    "google_subject": "dinh_danh_google_subject",
    "full_name": "ho_va_ten",
    "department": "khoa_phong",
    "title": "tieu_de",
    "token_version": "phien_ban_token",

    "patient_id": "benh_nhan_id",
    "patient_code": "ma_benh_nhan",
    "display_name": "ten_hien_thi",
    "birth_date": "ngay_sinh",
    "phone": "so_dien_thoai",
    "gender": "gioi_tinh",
    "national_id_hmac": "ma_bam_cccd_hmac",
    "received_by_user_id": "nguoi_tiep_nhan_id",
    "version": "phien_ban",
    "updated_at": "cap_nhat_luc",

    "pending_google_identity_link_id": "yeu_cau_lien_ket_google_id",
    "status": "trang_thai",
    "reviewed_at": "duyet_luc",
    "reviewed_by_user_id": "nguoi_duyet_id",

    "user_role_grant_id": "phan_quyen_nguoi_dung_id",
    "role": "vai_tro",

    "visit_id": "ca_kham_id",
    "patient_age": "tuoi_benh_nhan",
    "menopausal_status": "tinh_trang_man_kinh",
    "visit_no": "ma_ca_kham",
    "is_demo": "la_ca_demo",
    "idempotency_key_digest": "ma_bam_khoa_luy_thua",
    "idempotency_request_digest": "ma_bam_yeu_cau_luy_thua",
    "visit_date": "ngay_kham",
    "report_status": "trang_thai_bao_cao",
    "probe_type": "loai_dau_do",
    "ovary_side": "ben_buong_trung",
    "contralateral_status": "trang_thai_doi_ben",
    "clinical_indication": "chi_dinh_lam_sang",
    "review_revision": "phien_ban_danh_gia",
    "assignee_user_id": "bac_si_phu_trach_id",

    "owner_user_id": "nguoi_so_huu_id",
    "tab_id": "the_id",
    "page_instance_id": "phien_trang_id",
    "token_hash": "ma_bam_token",
    "acquired_at": "khoa_luc",
    "expires_at": "het_han_luc",

    "image_id": "hinh_anh_id",
    "filename": "ten_tep",
    "laterality": "ben_ton_thuong",
    "raw_path": "duong_dan_goc",
    "source_content_sha256": "ma_bam_noi_dung_sha256",
    "upload_idempotency_key_digest": "ma_bam_khoa_tai_len",
    "upload_idempotency_request_digest": "ma_bam_yeu_cau_tai_len",
    "quality_status": "trang_thai_chat_luong",
    "quality_reason": "ly_do_chat_luong",
    "replaces_image_id": "anh_thay_the_id",
    "width": "chieu_rong",
    "height": "chieu_cao",
    "pixel_spacing_mm": "khoang_cach_pixel_mm",
    "calibration_source": "nguon_hieu_chuan",

    "notification_id": "thong_bao_id",
    "recipient_user_id": "nguoi_nhan_id",
    "event_type": "loai_su_kien",
    "title": "tieu_de",
    "message": "noi_dung",
    "read_at": "doc_luc",

    "review_batch_id": "dot_danh_gia_id",
    "request_id": "ma_yeu_cau",
    "request_hash": "ma_bam_yeu_cau",
    "response_json": "du_lieu_phan_hoi_json",

    "hitl_session_id": "phien_tuong_tac_id",
    "participant_role": "vai_tro_nguoi_tham_gia",
    "data_origin": "nguon_goc_du_lieu",
    "completed_at": "hoan_thanh_luc",

    "prediction_id": "ket_qua_ai_id",
    "model_version": "phien_ban_mo_hinh",
    "inference_time_ms": "thoi_gian_suy_luan_ms",
    "confidence_score": "diem_tin_cay",
    "iqa_score": "diem_chat_luong_iqa",
    "raw_mask_rle": "mat_na_rle_goc",
    "measurements": "thong_so_do_dac_json",
    "provenance_json": "nguon_goc_json",
    "response_extras_json": "du_lieu_bo_sung_json",

    "hitl_event_id": "su_kien_tuong_tac_id",
    "task_id": "nhiem_vu_id",
    "seq": "so_thu_tu",
    "client_utc": "thoi_gian_client_utc",
    "elapsed_ms": "thoi_gian_troi_qua_ms",
    "session_elapsed_ms": "thoi_gian_phien_ms",
    "payload_hash": "ma_bam_payload",
    "payload": "du_lieu_payload_json",
    "received_at": "tiep_nhan_luc",

    "review_id": "danh_gia_id",
    "doctor_user_id": "bac_si_id",
    "doctor_action": "hanh_dong_bac_si",
    "verified_mask_rle": "mat_na_rle_xac_nhan",
    "max_diameter_mm": "duong_kinh_lon_nhat_mm",
    "ortho_diameter_mm": "duong_kinh_truc_giao_mm",
    "total_area_cm2": "tong_dien_tich_cm2",
    "lesion_type": "loai_ton_thuong",
    "clinical_notes": "ghi_chu_lam_sang",
    "time_spent_seconds": "thoi_gian_danh_gia_giay",
    "hitl_feedback": "phan_hoi_hitl_json",
    "ground_truth_confirmed_by_user_id": "nguoi_xac_nhan_ground_truth_id",
    "ground_truth_confirmed_at": "xac_nhan_ground_truth_luc",
    "ground_truth_mask_sha256": "ma_bam_mat_na_ground_truth",

    "assignment_request_id": "dot_gan_vung_id",
    "actor_user_id": "nguoi_thao_tac_id",

    "caliper_request_id": "su_kien_do_vung_id",
    "region_id": "vung_id",
    "mask_sha256": "ma_bam_mat_na_sha256",
    "label": "nhan",
    "measurement_revision": "phien_ban_do",
    "points_json": "toa_do_diem_json",
    "diameter_px": "duong_kinh_pixel",
    "diameter_mm": "duong_kinh_mm",
    "calibration_hash": "ma_bam_hieu_chuan",
}

ANH_XA_COT_THEO_BANG = {
    "co_so_y_te": {"facility_id": "co_so_y_te_id"},
    "nguoi_dung": {"user_id": "nguoi_dung_id", "facility_id": "co_so_y_te_id"},
    "phan_quyen_nguoi_dung": {"user_role_grant_id": "phan_quyen_nguoi_dung_id", "user_id": "nguoi_dung_id"},
    "yeu_cau_lien_ket_google": {
        "pending_google_identity_link_id": "yeu_cau_lien_ket_google_id",
        "user_id": "nguoi_dung_id",
        "reviewed_by_user_id": "nguoi_duyet_id",
    },
    "benh_nhan": {
        "patient_id": "benh_nhan_id",
        "facility_id": "co_so_y_te_id",
        "received_by_user_id": "nguoi_tiep_nhan_id",
        "received_by_id": "nguoi_tiep_nhan_id",
    },
    "ca_kham": {
        "visit_id": "ca_kham_id",
        "patient_id": "benh_nhan_id",
        "facility_id": "co_so_y_te_id",
        "assignee_user_id": "bac_si_phu_trach_id",
        "assignee_id": "bac_si_phu_trach_id",
        "study_date": "ngay_kham",
        "visit_updated_at": "cap_nhat_luc",
        "status": "trang_thai_kham",
    },
    "khoa_ca_kham": {
        "visit_id": "ca_kham_id",
        "study_id": "ca_kham_id",
        "owner_user_id": "nguoi_so_huu_id",
    },
    "hinh_anh": {
        "image_id": "hinh_anh_id",
        "visit_id": "ca_kham_id",
        "study_id": "ca_kham_id",
        "replaces_image_id": "anh_thay_the_id",
        "calibration_source": "nguon_hieu_chuan",
    },
    "thong_bao": {
        "notification_id": "thong_bao_id",
        "recipient_user_id": "nguoi_nhan_id",
        "recipient_id": "nguoi_nhan_id",
        "visit_id": "ca_kham_id",
        "study_id": "ca_kham_id",
    },
    "dot_danh_gia": {
        "review_batch_id": "dot_danh_gia_id",
        "actor_id": "nguoi_thao_tac_id",
        "visit_id": "ca_kham_id",
        "study_id": "ca_kham_id",
    },
    "phien_tuong_tac": {
        "hitl_session_id": "phien_tuong_tac_id",
        "visit_id": "ca_kham_id",
        "study_id": "ca_kham_id",
        "actor_id": "nguoi_thao_tac_id",
        "review_batch_id": "dot_danh_gia_id",
    },
    "ket_qua_ai": {
        "prediction_id": "ket_qua_ai_id",
        "image_id": "hinh_anh_id",
    },
    "su_kien_tuong_tac": {
        "hitl_event_id": "su_kien_tuong_tac_id",
        "hitl_session_id": "phien_tuong_tac_id",
        "session_id": "phien_tuong_tac_id",
        "task_id": "nhiem_vu_id",
        "image_id": "hinh_anh_id",
        "prediction_id": "ket_qua_ai_id",
        "actor_id": "nguoi_thao_tac_id",
    },
    "danh_gia": {
        "review_id": "danh_gia_id",
        "image_id": "hinh_anh_id",
        "prediction_id": "ket_qua_ai_id",
        "doctor_user_id": "bac_si_id",
        "ground_truth_confirmed_by_user_id": "nguoi_xac_nhan_ground_truth_id",
        "ground_truth_confirmed_by": "nguoi_xac_nhan_ground_truth_id",
    },
    "dot_gan_vung": {
        "assignment_request_id": "dot_gan_vung_id",
        "request_id": "dot_gan_vung_id",
        "review_id": "danh_gia_id",
        "actor_user_id": "nguoi_thao_tac_id",
    },
    "su_kien_do_vung": {
        "caliper_request_id": "su_kien_do_vung_id",
        "request_id": "su_kien_do_vung_id",
        "assignment_request_id": "dot_gan_vung_id",
        "actor_user_id": "nguoi_thao_tac_id",
        "calibration_source": "nguon_hieu_chuan",
        "calibration_hash": "ma_bam_hieu_chuan",
    },
    "nhat_ky_kiem_toan": {
        "audit_log_id": "nhat_ky_kiem_toan_id",
        "actor_id": "nguoi_thao_tac_id",
        "details": "chi_tiet_json",
    },
    "gioi_han_xac_thuc": {"subject_key": "khoa_dinh_danh"},
    "hang_doi_xoa_tep": {"pending_file_deletion_id": "hang_doi_xoa_tep_id"},
    "bo_dem_ca_kham": {"visit_number_sequence_id": "bo_dem_ca_kham_id"},
}

IMAGE_LINEAGE_TRIGGERS_VIET = (
    """
    CREATE TRIGGER trg_hinh_anh_toi_da_hai_anh_them BEFORE INSERT ON hinh_anh
    WHEN NEW.anh_thay_the_id IS NULL AND (
        SELECT COUNT(*) FROM hinh_anh AS current_image
        WHERE current_image.ca_kham_id = NEW.ca_kham_id
        AND NOT EXISTS (
            SELECT 1 FROM hinh_anh AS replacement
            WHERE replacement.anh_thay_the_id = current_image.hinh_anh_id
        )
    ) >= 2
    BEGIN SELECT RAISE(ABORT, 'A visit may contain at most two active images.'); END;
    """,
    """
    CREATE TRIGGER trg_hinh_anh_thay_the_hop_le_them BEFORE INSERT ON hinh_anh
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
    """,
    """
    CREATE TRIGGER trg_hinh_anh_quan_he_bat_bien_sua
    BEFORE UPDATE OF ca_kham_id, anh_thay_the_id ON hinh_anh
    WHEN NEW.ca_kham_id IS NOT OLD.ca_kham_id
      OR NEW.anh_thay_the_id IS NOT OLD.anh_thay_the_id
    BEGIN
        SELECT RAISE(ABORT, 'Image visit and replacement lineage are immutable.');
    END;
    """,
)


HITL_STUDY_GUARD_TRIGGERS_VIET = (
    """
    CREATE TRIGGER trg_su_kien_tuong_tac_ca_kham_khop_them
    BEFORE INSERT ON su_kien_tuong_tac
    WHEN NOT EXISTS (
        SELECT 1 FROM phien_tuong_tac AS phien
        JOIN hinh_anh AS anh ON anh.ca_kham_id = phien.ca_kham_id
        WHERE phien.phien_tuong_tac_id = NEW.phien_tuong_tac_id
          AND anh.hinh_anh_id = NEW.hinh_anh_id
    )
    BEGIN SELECT RAISE(ABORT, 'HITL image must belong to the session visit.'); END;
    """,
    """
    CREATE TRIGGER trg_su_kien_tuong_tac_ca_kham_khop_sua
    BEFORE UPDATE OF phien_tuong_tac_id, hinh_anh_id ON su_kien_tuong_tac
    WHEN NOT EXISTS (
        SELECT 1 FROM phien_tuong_tac AS phien
        JOIN hinh_anh AS anh ON anh.ca_kham_id = phien.ca_kham_id
        WHERE phien.phien_tuong_tac_id = NEW.phien_tuong_tac_id
          AND anh.hinh_anh_id = NEW.hinh_anh_id
    )
    BEGIN SELECT RAISE(ABORT, 'HITL image must belong to the session visit.'); END;
    """,
    """
    CREATE TRIGGER trg_phien_tuong_tac_ca_kham_bat_bien_sua
    BEFORE UPDATE OF ca_kham_id ON phien_tuong_tac
    WHEN EXISTS (
        SELECT 1 FROM su_kien_tuong_tac AS su_kien
        JOIN hinh_anh AS anh ON anh.hinh_anh_id = su_kien.hinh_anh_id
        WHERE su_kien.phien_tuong_tac_id = OLD.phien_tuong_tac_id
          AND anh.ca_kham_id <> NEW.ca_kham_id
    )
    BEGIN SELECT RAISE(ABORT, 'HITL session visit is referenced by events.'); END;
    """,
)


TRIGGER_TIENG_VIET = (
    """
    CREATE TRIGGER trg_nhat_ky_kiem_toan_khong_cap_nhat
    BEFORE UPDATE ON nhat_ky_kiem_toan
    BEGIN
        SELECT RAISE(ABORT, 'Audit log entries are immutable and cannot be updated.');
    END;
    """,
    """
    CREATE TRIGGER trg_nhat_ky_kiem_toan_khong_xoa
    BEFORE DELETE ON nhat_ky_kiem_toan
    BEGIN
        SELECT RAISE(ABORT, 'Audit log entries are append-only and cannot be deleted.');
    END;
    """,
    """
    CREATE TRIGGER trg_nhat_ky_kiem_toan_khong_thay_the
    BEFORE INSERT ON nhat_ky_kiem_toan
    WHEN EXISTS (SELECT 1 FROM nhat_ky_kiem_toan WHERE nhat_ky_kiem_toan_id = NEW.nhat_ky_kiem_toan_id)
    BEGIN
        SELECT RAISE(ABORT, 'Audit log entries cannot be replaced.');
    END;
    """,
    """
    CREATE TRIGGER trg_ca_kham_bac_si_phu_trach_them BEFORE INSERT ON ca_kham
    WHEN (NEW.bac_si_phu_trach_id IS NULL OR EXISTS (
        SELECT 1 FROM nguoi_dung u WHERE u.nguoi_dung_id = NEW.bac_si_phu_trach_id 
        AND (u.co_so_y_te_id IS NEW.co_so_y_te_id) AND u.kich_hoat = 1 
        AND EXISTS (SELECT 1 FROM phan_quyen_nguoi_dung g WHERE g.nguoi_dung_id = u.nguoi_dung_id AND g.vai_tro = 'DOCTOR')
    )) IS NOT TRUE
    BEGIN SELECT RAISE(ABORT, 'Clinical integrity: ca_kham.bac_si_phu_trach'); END;
    """,
    """
    CREATE TRIGGER trg_ca_kham_bac_si_phu_trach_sua BEFORE UPDATE OF bac_si_phu_trach_id, co_so_y_te_id ON ca_kham
    WHEN (OLD.bac_si_phu_trach_id IS NOT NEW.bac_si_phu_trach_id OR OLD.co_so_y_te_id IS NOT NEW.co_so_y_te_id)
    AND (NEW.bac_si_phu_trach_id IS NULL OR EXISTS (
        SELECT 1 FROM nguoi_dung u WHERE u.nguoi_dung_id = NEW.bac_si_phu_trach_id 
        AND (u.co_so_y_te_id IS NEW.co_so_y_te_id) AND u.kich_hoat = 1 
        AND EXISTS (SELECT 1 FROM phan_quyen_nguoi_dung g WHERE g.nguoi_dung_id = u.nguoi_dung_id AND g.vai_tro = 'DOCTOR')
    )) IS NOT TRUE
    BEGIN SELECT RAISE(ABORT, 'Clinical integrity: ca_kham.bac_si_phu_trach'); END;
    """,
    """
    CREATE TRIGGER trg_benh_nhan_nguoi_tiep_nhan_them BEFORE INSERT ON benh_nhan
    WHEN (NEW.nguoi_tiep_nhan_id IS NULL OR EXISTS (
        SELECT 1 FROM nguoi_dung u WHERE u.nguoi_dung_id = NEW.nguoi_tiep_nhan_id 
        AND (u.co_so_y_te_id IS NEW.co_so_y_te_id) AND u.kich_hoat = 1 
        AND EXISTS (SELECT 1 FROM phan_quyen_nguoi_dung g WHERE g.nguoi_dung_id = u.nguoi_dung_id AND g.vai_tro = 'DOCTOR')
    )) IS NOT TRUE
    BEGIN SELECT RAISE(ABORT, 'Clinical integrity: benh_nhan.nguoi_tiep_nhan'); END;
    """,
    """
    CREATE TRIGGER trg_benh_nhan_nguoi_tiep_nhan_sua BEFORE UPDATE OF nguoi_tiep_nhan_id, co_so_y_te_id ON benh_nhan
    WHEN (OLD.nguoi_tiep_nhan_id IS NOT NEW.nguoi_tiep_nhan_id OR OLD.co_so_y_te_id IS NOT NEW.co_so_y_te_id)
    AND (NEW.nguoi_tiep_nhan_id IS NULL OR EXISTS (
        SELECT 1 FROM nguoi_dung u WHERE u.nguoi_dung_id = NEW.nguoi_tiep_nhan_id 
        AND (u.co_so_y_te_id IS NEW.co_so_y_te_id) AND u.kich_hoat = 1 
        AND EXISTS (SELECT 1 FROM phan_quyen_nguoi_dung g WHERE g.nguoi_dung_id = u.nguoi_dung_id AND g.vai_tro = 'DOCTOR')
    )) IS NOT TRUE
    BEGIN SELECT RAISE(ABORT, 'Clinical integrity: benh_nhan.nguoi_tiep_nhan'); END;
    """,
    """
    CREATE TRIGGER trg_danh_gia_bac_si_them BEFORE INSERT ON danh_gia
    WHEN (EXISTS (
        SELECT 1 FROM nguoi_dung u WHERE u.nguoi_dung_id = NEW.bac_si_id 
        AND (u.co_so_y_te_id IS (SELECT v.co_so_y_te_id FROM ca_kham v JOIN hinh_anh i ON i.ca_kham_id = v.ca_kham_id WHERE i.hinh_anh_id = NEW.hinh_anh_id))
        AND u.kich_hoat = 1 
        AND EXISTS (SELECT 1 FROM phan_quyen_nguoi_dung g WHERE g.nguoi_dung_id = u.nguoi_dung_id AND g.vai_tro = 'DOCTOR')
    )) IS NOT TRUE
    BEGIN SELECT RAISE(ABORT, 'Clinical integrity: danh_gia.bac_si'); END;
    """,
    """
    CREATE TRIGGER trg_ca_kham_da_khoa_hinh_anh_them BEFORE INSERT ON hinh_anh
    WHEN EXISTS (SELECT 1 FROM ca_kham v WHERE v.ca_kham_id = NEW.ca_kham_id AND (v.trang_thai_kham = 'COMPLETED' OR v.trang_thai_bao_cao IN ('SIGNED_PRELIM', 'APPROVED', 'LOCKED')))
    BEGIN SELECT RAISE(ABORT, 'Finalized cases cannot receive new images.'); END;
    """,
    """
    CREATE TRIGGER trg_ca_kham_da_khoa_hinh_anh_xoa BEFORE DELETE ON hinh_anh
    WHEN EXISTS (SELECT 1 FROM ca_kham v WHERE v.ca_kham_id = OLD.ca_kham_id AND (v.trang_thai_kham = 'COMPLETED' OR v.trang_thai_bao_cao IN ('SIGNED_PRELIM', 'APPROVED', 'LOCKED')))
    BEGIN SELECT RAISE(ABORT, 'Images from finalized cases cannot be deleted.'); END;
    """,
    """
    CREATE TRIGGER trg_ca_kham_da_khoa_danh_gia_them BEFORE INSERT ON danh_gia
    WHEN EXISTS (SELECT 1 FROM ca_kham v JOIN hinh_anh i ON i.ca_kham_id = v.ca_kham_id WHERE i.hinh_anh_id = NEW.hinh_anh_id AND (v.trang_thai_kham = 'COMPLETED' OR v.trang_thai_bao_cao IN ('SIGNED_PRELIM', 'APPROVED', 'LOCKED')))
    BEGIN SELECT RAISE(ABORT, 'Finalized cases cannot receive new reviews.'); END;
    """,
    """
    CREATE TRIGGER trg_dot_gan_vung_ban_chup_bat_bien BEFORE UPDATE ON dot_gan_vung
    BEGIN SELECT RAISE(ABORT, 'Region assignment snapshots are immutable.'); END;
    """,
    """
    CREATE TRIGGER trg_dot_gan_vung_ban_chup_khong_thay_the BEFORE INSERT ON dot_gan_vung
    WHEN EXISTS (SELECT 1 FROM dot_gan_vung WHERE dot_gan_vung_id = NEW.dot_gan_vung_id)
    BEGIN SELECT RAISE(ABORT, 'Existing region assignment snapshots cannot be replaced.'); END;
    """,
    """
    CREATE TRIGGER trg_danh_gia_hinh_anh_bat_bien BEFORE UPDATE OF hinh_anh_id ON danh_gia
    WHEN OLD.hinh_anh_id IS NOT NEW.hinh_anh_id
    AND EXISTS (SELECT 1 FROM dot_gan_vung b WHERE b.danh_gia_id = OLD.danh_gia_id)
    BEGIN SELECT RAISE(ABORT, 'A review with a region assignment cannot change images.'); END;
    """,
) + IMAGE_LINEAGE_TRIGGERS_VIET + HITL_STUDY_GUARD_TRIGGERS_VIET


def can_viet_hoa_toan_dien(conn: sqlite3.Connection) -> bool:
    """True when any legacy English table still exists or translation views are present."""
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    views = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='view'").fetchall()}
    if any(t in tables for t in ANH_XA_BANG_VIET_HOA.keys()):
        return True
    if any(v.startswith("vw_") for v in views):
        return True
    return False


def ap_dung_viet_hoa_toan_dien(
    conn: sqlite3.Connection, *, expected_fingerprint: str | None = None
) -> bool:
    """Migrate SQLite database to 100% direct physical Vietnamese schema with zero synonym views."""
    if not can_viet_hoa_toan_dien(conn):
        return False

    applied = False

    def thuc_hien():
        nonlocal applied
        if not can_viet_hoa_toan_dien(conn):
            return

        from pathlib import Path
        schema_file = Path(__file__).parent / "schema_tieng_viet.sql"
        if not schema_file.exists():
            raise LoiChuanHoa(f"Required DDL file not found: {schema_file}")
        sql_ddl = schema_file.read_text(encoding="utf-8")

        before_digest = _fingerprint(conn)
        if expected_fingerprint is not None and before_digest != expected_fingerprint:
            raise LoiChuanHoa("Database changed after backup. Stop all writers before retrying.")

        # Capture before counts of all existing tables
        existing_tables = [
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
            ).fetchall()
        ]
        dem_truoc = {}
        for t in existing_tables:
            if t in ANH_XA_BANG_VIET_HOA:
                dem_truoc[ANH_XA_BANG_VIET_HOA[t]] = _mot(conn, f'SELECT COUNT(*) FROM "{t}"')[0]
            else:
                dem_truoc[t] = _mot(conn, f'SELECT COUNT(*) FROM "{t}"')[0]

        # Drop all views and triggers
        objects = conn.execute("SELECT type, name FROM sqlite_master WHERE type IN ('trigger', 'view')").fetchall()
        for obj_type, obj_name in objects:
            conn.execute(f'DROP {obj_type} "{obj_name}"')

        # Execute DDL inside the surrounding transaction. executescript() commits implicitly.
        # Install indexes and triggers after copying so they cannot interrupt a multi-table copy.
        delayed_sql = []
        statement = ""
        for line in sql_ddl.splitlines(keepends=True):
            statement += line
            if not sqlite3.complete_statement(statement):
                continue
            current = statement.strip()
            statement = ""
            if not current or current.upper().startswith("PRAGMA FOREIGN_KEYS"):
                continue
            if current.upper().startswith(("CREATE INDEX", "CREATE UNIQUE INDEX", "CREATE TRIGGER")):
                delayed_sql.append(current)
            else:
                # Some legacy patient databases already use the canonical facility table.
                if (
                    current.startswith("CREATE TABLE co_so_y_te (")
                    and _co_bang(conn, "co_so_y_te")
                    and not _co_bang(conn, "facilities")
                ):
                    continue
                conn.execute(current)
        if statement.strip():
            raise LoiChuanHoa("Generated Vietnamese schema has an incomplete SQL statement")

        # Copy data row-by-row with mapped columns
        for old_table, new_table in ANH_XA_BANG_VIET_HOA.items():
            if not _co_bang(conn, old_table):
                continue
            src_cols = [r[1] for r in conn.execute(f'PRAGMA table_info("{old_table}")').fetchall()]
            dst_cols = {r[1] for r in conn.execute(f'PRAGMA table_info("{new_table}")').fetchall()}
            table_spec = ANH_XA_COT_THEO_BANG.get(new_table, {})
            mapped_pairs = []
            for sc in src_cols:
                if sc == "id" and new_table in KHOA_CHINH_THEO_BANG_VIET_HOA:
                    tc = KHOA_CHINH_THEO_BANG_VIET_HOA[new_table]
                elif sc in table_spec:
                    tc = table_spec[sc]
                elif sc in ANH_XA_COT_VIET_HOA:
                    tc = ANH_XA_COT_VIET_HOA[sc]
                else:
                    tc = sc
                if tc in dst_cols:
                    mapped_pairs.append((sc, tc))

            src_col_list = ", ".join(f'"{sc}"' for sc, tc in mapped_pairs)
            dst_col_list = ", ".join(f'"{tc}"' for sc, tc in mapped_pairs)
            placeholders = ", ".join("?" for _ in mapped_pairs)

            rows = conn.execute(f'SELECT {src_col_list} FROM "{old_table}"').fetchall()
            conn.executemany(f'INSERT INTO "{new_table}" ({dst_col_list}) VALUES ({placeholders})', rows)
            conn.execute(f'DROP TABLE "{old_table}"')

        for ddl in delayed_sql:
            conn.execute(ddl)

        # Install required guards after all rows and indexes have been restored.
        for trg_sql in TRIGGER_TIENG_VIET:
            conn.execute(trg_sql.replace("CREATE TRIGGER ", "CREATE TRIGGER IF NOT EXISTS ", 1))

        # The transaction helper restores the connection's foreign-key setting after commit.
        fk_violations = conn.execute("PRAGMA foreign_key_check").fetchall()
        if fk_violations:
            raise LoiChuanHoa(f"Foreign key violations after Vietnamese migration: {fk_violations}")

        integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
        if integrity != "ok":
            raise LoiChuanHoa(f"Integrity check failed after Vietnamese migration: {integrity}")

        dem_sau = {
            t: _mot(conn, f'SELECT COUNT(*) FROM "{t}"')[0]
            for t in ANH_XA_BANG_VIET_HOA.values()
            if _co_bang(conn, t)
        }
        for t, cnt in dem_sau.items():
            if t in dem_truoc and cnt != dem_truoc[t]:
                raise LoiChuanHoa(f"Row count mismatch on {t}: expected {dem_truoc[t]}, got {cnt}")

        conn.execute(
            "INSERT INTO nhat_ky_kiem_toan (ten_thuc_the, thuc_the_id, loai_hanh_dong, nguoi_thao_tac_id, chi_tiet_json, tao_luc) "
            "VALUES ('schema', ?, 'SCHEMA_MIGRATION_UP', ?, ?, ?)",
            (
                MA_VIET_HOA_20261126,
                ACTOR_MIGRATION,
                json.dumps(
                    {
                        "before_fingerprint": before_digest,
                        "after_fingerprint": _fingerprint(conn),
                        "row_counts": dem_sau,
                    }
                ),
                datetime.now(UTC).isoformat(sep=" "),
            ),
        )
        applied = True

    _chay_trong_giao_dich(conn, thuc_hien)
    return applied


# --------------------------------------------------------------------------- 2026-11-26 Vietnamese physical primary keys
MA_CHUAN_HOA_KHOA_CHINH_20261126 = "20261126_vietnamese_primary_key_columns"
TEN_INDEX_GIOI_HAN_XAC_THUC = "ix_gioi_han_xac_thuc_khoang_thoi_gian"
TRIGGER_CU_VIET_HOA = frozenset(
    {
        "trg_nhat_ky_kiem_toan_no_update",
        "trg_nhat_ky_kiem_toan_no_delete",
        "trg_nhat_ky_kiem_toan_no_replace",
        "trg_ca_kham_bac_si_phu_trach_insert",
        "trg_ca_kham_bac_si_phu_trach_update",
        "trg_benh_nhan_nguoi_tiep_nhan_insert",
        "trg_benh_nhan_nguoi_tiep_nhan_update",
        "trg_danh_gia_bac_si_insert",
        "trg_ca_kham_finalized_images_insert",
        "trg_ca_kham_finalized_images_delete",
        "trg_ca_kham_finalized_reviews_insert",
        "trg_hinh_anh_max_cardinality_insert",
        "trg_dot_gan_vung_snapshot_immutable",
        "trg_dot_gan_vung_snapshot_no_replace",
        "trg_danh_gia_vung_anh_immutable",
    }
)


def _ten_triggers_hien_tai() -> set[str]:
    return {re.search(r"CREATE TRIGGER\s+(\w+)", sql, re.I).group(1) for sql in TRIGGER_TIENG_VIET}


def _metadata_khoa_chinh(conn: sqlite3.Connection):
    from backend.db import clinical_hardening
    from backend.db.database import Base

    metadata = clinical_hardening.sqlite_metadata(Base.metadata) if clinical_hardening.applied(conn) else Base.metadata
    return metadata


def _chu_ky_index(conn: sqlite3.Connection, bang: str, ten: str) -> tuple:
    row = conn.execute(f'PRAGMA index_list("{bang}")').fetchall()
    info = next((item for item in row if item[1] == ten), None)
    if info is None:
        raise LoiChuanHoa(f"Missing SQLite index metadata for {bang}.{ten}")
    _seq, _name, unique, _origin, partial = info
    cols = tuple(
        (r[2], r[3], (r[4] or "BINARY").upper())
        for r in conn.execute(f'PRAGMA index_xinfo("{ten}")')
        if r[5]
    )
    sql = conn.execute("SELECT sql FROM sqlite_schema WHERE type='index' AND name=?", (ten,)).fetchone()[0]
    match = re.search(r"\bWHERE\b(.*)$", sql or "", re.I | re.S)
    where = re.sub(r"\s+", " ", match.group(1).strip()).lower() if match else ""
    return bang, bool(unique), bool(partial), cols, where


def _indexes(conn: sqlite3.Connection, bang: str) -> list[tuple[str, tuple]]:
    result = []
    for _seq, ten, _unique, origin, _partial in conn.execute(f'PRAGMA index_list("{bang}")'):
        if origin == "c":
            result.append((ten, _chu_ky_index(conn, bang, ten)))
    return result


def _tat_ca_indexes(conn: sqlite3.Connection, bang: str) -> list[tuple[str, tuple]]:
    return [
        (name, _chu_ky_index(conn, bang, name))
        for _seq, name, _unique, _origin, _partial in conn.execute(f'PRAGMA index_list("{bang}")')
    ]


def _co_index_trung_lap_hoac_tien_to(conn: sqlite3.Connection, bang: str) -> bool:
    rows = [sig for _name, sig in _tat_ca_indexes(conn, bang)]
    if len(rows) != len(set(rows)):
        return True
    for shorter in rows:
        _table, unique, partial, columns, where = shorter
        if unique or partial or where or not columns:
            continue
        for longer in rows:
            _other_table, other_unique, other_partial, other_columns, other_where = longer
            if (
                not other_unique
                and not other_partial
                and not other_where
                and len(columns) < len(other_columns)
                and columns == other_columns[: len(columns)]
            ):
                return True
    return False


def can_chuan_hoa_ten_khoa_chinh(conn: sqlite3.Connection) -> bool:
    """Whether a Vietnamese physical schema still needs canonical key/object names."""
    from backend.db import clinical_hardening

    metadata = _metadata_khoa_chinh(conn)
    expected_tables = set(metadata.tables) | {"gioi_han_xac_thuc"}
    current_tables = {
        row[0]
        for row in conn.execute(
            "SELECT name FROM sqlite_schema WHERE type='table' AND name NOT LIKE 'sqlite_%'"
        )
    }
    if current_tables != expected_tables:
        return True
    if conn.execute("SELECT 1 FROM sqlite_schema WHERE type='view' LIMIT 1").fetchone():
        return True

    for table in metadata.sorted_tables:
        expected_columns = {column.name for column in table.columns}
        actual_columns = {
            row[1] for row in conn.execute(f'PRAGMA table_info("{table.name}")')
        }
        if actual_columns != expected_columns:
            return True
        pk = tuple(
            col.name for col in sorted(
                (col for col in table.columns if col.primary_key),
                key=lambda col: list(table.primary_key.columns).index(col),
            )
        )
        expected_pk = "ca_kham_id" if table.name == "khoa_ca_kham" else f"{table.name}_id"
        if pk != (expected_pk,):
            raise LoiChuanHoa(f"Unexpected model primary key for {table.name}: {pk}")
        actual_pk = tuple(
            row[1]
            for row in sorted(
                (row for row in conn.execute(f'PRAGMA table_info("{table.name}")') if row[5]),
                key=lambda row: row[5],
            )
        )
        if actual_pk != (expected_pk,):
            return True
        expected_constraints = {constraint.name for constraint in table.constraints if constraint.name}
        actual_sql = conn.execute(
            "SELECT sql FROM sqlite_schema WHERE type='table' AND name=?", (table.name,)
        ).fetchone()[0]
        actual_constraints = set(re.findall(r"\bCONSTRAINT\s+[\"`]?([a-z][a-z0-9_]*)", actual_sql or "", re.I))
        if expected_constraints != actual_constraints:
            return True
        expected_indexes = {index.name for index in table.indexes}
        actual_indexes = {name for name, _sig in _indexes(conn, table.name)}
        if expected_indexes != actual_indexes or _co_index_trung_lap_hoac_tien_to(conn, table.name):
            return True

        expected_fks = []
        for fk in table.foreign_key_constraints:
            expected_fks.append(
                (
                    tuple(col.name for col in fk.columns),
                    fk.elements[0].column.table.name,
                    tuple(element.column.name for element in fk.elements),
                    (fk.onupdate or "NO ACTION").upper(),
                    (fk.ondelete or "NO ACTION").upper(),
                )
            )
        actual_fks_by_id: dict[int, list[tuple]] = {}
        for row in conn.execute(f'PRAGMA foreign_key_list("{table.name}")'):
            actual_fks_by_id.setdefault(row[0], []).append(row)
        actual_fks = []
        for rows in actual_fks_by_id.values():
            rows.sort(key=lambda item: item[1])
            actual_fks.append(
                (
                    tuple(row[3] for row in rows),
                    rows[0][2],
                    tuple(row[4] for row in rows),
                    rows[0][5].upper(),
                    rows[0][6].upper(),
                )
            )
        if sorted(actual_fks) != sorted(expected_fks):
            return True

    rate_pk = tuple(row[1] for row in sorted(
        (row for row in conn.execute('PRAGMA table_info("gioi_han_xac_thuc")') if row[5]),
        key=lambda row: row[5],
    ))
    if rate_pk != ("khoa_dinh_danh",):
        raise LoiChuanHoa("gioi_han_xac_thuc.khoa_dinh_danh must remain the primary key")
    rate_indexes = {name for name, _sig in _indexes(conn, "gioi_han_xac_thuc")}
    if rate_indexes != {TEN_INDEX_GIOI_HAN_XAC_THUC}:
        return True

    trigger_names = {
        row[0]
        for row in conn.execute("SELECT name FROM sqlite_schema WHERE type='trigger'")
    }
    expected_triggers = _ten_triggers_hien_tai() if clinical_hardening.applied(conn) else set()
    if trigger_names not in (expected_triggers, set()):
        return True
    if any(
        re.search(r"\b(?:OLD|NEW|[a-z_]+)\.id\b", (row[1] or ""), re.I)
        for row in conn.execute("SELECT name, sql FROM sqlite_schema WHERE type='trigger'")
    ):
        return True
    return False


def _kiem_tra_index_nguon(conn: sqlite3.Connection, metadata) -> None:
    expected: dict[str, set[tuple]] = {}
    probe = sqlite3.connect(":memory:")
    for table in metadata.sorted_tables:
        signatures = set()
        probe.execute(str(CreateTable(table).compile(dialect=sqlite_dialect.dialect())))
        for index in table.indexes:
            probe.execute(str(CreateIndex(index).compile(dialect=sqlite_dialect.dialect())))
            signatures.add(_chu_ky_index(probe, table.name, index.name))
        for _seq, name, _unique, origin, _partial in probe.execute(f'PRAGMA index_list("{table.name}")'):
            if origin in ("pk", "u"):
                signatures.add(_chu_ky_index(probe, table.name, name))
        expected[table.name] = signatures
    probe.close()
    expected["gioi_han_xac_thuc"] = {
        ("gioi_han_xac_thuc", False, False, (("thoi_gian_bat_dau_so", 0, "BINARY"),), "")
    }

    for table, allowed in expected.items():
        current_pk = tuple(
            row[1]
            for row in sorted(
                (row for row in conn.execute(f'PRAGMA table_info("{table}")') if row[5]),
                key=lambda row: row[5],
            )
        )
        target_pk = "ca_kham_id" if table == "khoa_ca_kham" else f"{table}_id"
        actual = []
        for _name, signature in _indexes(conn, table):
            if current_pk == ("id",):
                signature = (
                    signature[0], signature[1], signature[2],
                    tuple((target_pk if col == "id" else col, desc, coll) for col, desc, coll in signature[3]),
                    signature[4],
                )
            actual.append(signature)
        for signature in actual:
            if signature in allowed:
                continue
            # The old full index on replacement IDs duplicates the lookup coverage of
            # the unique partial index: every equality lookup implies IS NOT NULL.
            # Keep this removal narrow so other unmodeled indexes still block migration.
            known_redundant = (
                table == "hinh_anh"
                and signature == (
                    "hinh_anh", False, False,
                    (("anh_thay_the_id", 0, "BINARY"),), "",
                )
                and any(
                    other[1] and other[2]
                    and other[3] == (("anh_thay_the_id", 0, "BINARY"),)
                    and other[4] == "anh_thay_the_id is not null"
                    for other in allowed
                )
            )
            if known_redundant:
                continue
            # Remove equal duplicates and non-unique prefix indexes only; an unmodeled useful index blocks migration.
            duplicate_or_prefix = signature in actual and actual.count(signature) > 1
            _tbl, unique, partial, columns, where = signature
            redundant_prefix = False
            if not unique and not partial and not where and columns:
                redundant_prefix = any(
                    not other[1]
                    and not other[2]
                    and not other[4]
                    and len(columns) < len(other[3])
                    and columns == other[3][: len(columns)]
                    for other in allowed
                )
            if not duplicate_or_prefix and not redundant_prefix:
                raise LoiChuanHoa(f"Unmodeled index {table}: {signature!r}; preserve or review it before migration")


def ap_dung_chuan_hoa_ten_khoa_chinh(
    conn: sqlite3.Connection, *, expected_fingerprint: str | None = None
) -> bool:
    """Rename SQLite physical PK/FK columns and rebuild declared indexes without changing row values."""
    from backend.db import clinical_hardening
    from backend.db.database import Base

    if not can_chuan_hoa_ten_khoa_chinh(conn):
        return False

    metadata = _metadata_khoa_chinh(conn)
    hardening = clinical_hardening.applied(conn)
    applied = False

    def thuc_hien():
        nonlocal applied
        before_fingerprint = _fingerprint(conn)
        if expected_fingerprint is not None and before_fingerprint != expected_fingerprint:
            raise LoiChuanHoa("Database changed after backup. Stop all writers before retrying.")

        tables = {row[0] for row in conn.execute(
            "SELECT name FROM sqlite_schema WHERE type='table' AND name NOT LIKE 'sqlite_%'"
        )}
        expected_tables = set(metadata.tables) | {"gioi_han_xac_thuc"}
        if tables != expected_tables:
            raise LoiChuanHoa(f"Unexpected table set; missing={sorted(expected_tables-tables)}, extra={sorted(tables-expected_tables)}")
        views = {row[0] for row in conn.execute("SELECT name FROM sqlite_schema WHERE type='view'")}
        if views:
            raise LoiChuanHoa(f"Views must be removed or reviewed before physical naming migration: {sorted(views)}")

        existing_triggers = {
            row[0]
            for row in conn.execute("SELECT name FROM sqlite_schema WHERE type='trigger'")
        }
        allowed_triggers = _ten_triggers_hien_tai() | TRIGGER_CU_VIET_HOA
        if existing_triggers - allowed_triggers:
            raise LoiChuanHoa(f"Unrecognized triggers block migration: {sorted(existing_triggers-allowed_triggers)}")
        if hardening and existing_triggers not in (
            _ten_triggers_hien_tai(),
            TRIGGER_CU_VIET_HOA,
            _ten_triggers_hien_tai() | TRIGGER_CU_VIET_HOA,
        ):
            raise LoiChuanHoa("Clinical-hardening trigger set is incomplete; refusing to change it")
        if not hardening and existing_triggers:
            raise LoiChuanHoa("Triggers exist without a complete hardening set; refusing to change their behavior")

        _kiem_tra_index_nguon(conn, metadata)
        before_counts = {}
        source_columns = {}
        target_columns = {}
        primary_keys = {}
        source_rows = {}
        source_column_aliases = {
            "hinh_anh": {"nguon_hieu_chuan": "nguon_thang_do_calibration"},
            "su_kien_do_vung": {
                "nguon_hieu_chuan": "nguon_thang_do_calibration",
                "ma_bam_hieu_chuan": "ma_bam_calibration",
            },
        }
        for table in metadata.sorted_tables:
            name = table.name
            expected_pk = "ca_kham_id" if name == "khoa_ca_kham" else f"{name}_id"
            cols = _cot_theo_thu_tu(conn, name)
            aliases = source_column_aliases.get(name, {})
            mapping = []
            for column in table.columns:
                if column.name in cols:
                    source_name = column.name
                elif column.name in aliases and aliases[column.name] in cols:
                    source_name = aliases[column.name]
                elif column.name == expected_pk and "id" in cols:
                    source_name = "id"
                else:
                    source_name = ""
                mapping.append((column.name, source_name))
            if any(src not in cols for _dst, src in mapping) or set(cols) != {src for _dst, src in mapping}:
                raise LoiChuanHoa(f"{name} columns differ from declared schema outside the primary-key rename: {cols}")
            pk_col = expected_pk if expected_pk in cols else "id"
            if pk_col not in cols:
                raise LoiChuanHoa(f"{name} has no recognized primary-key column")
            primary_keys[name] = (pk_col, expected_pk)
            before_counts[name] = conn.execute(f'SELECT COUNT(*) FROM "{name}"').fetchone()[0]
            source_columns[name] = [src for _dst, src in mapping]
            target_columns[name] = [dst for dst, _src in mapping]
            source_rows[name] = conn.execute(
                f'SELECT {", ".join(chr(34)+c+chr(34) for c in source_columns[name])} '
                f'FROM "{name}" ORDER BY "{pk_col}"'
            ).fetchall()

        rate_cols = set(_cot(conn, "gioi_han_xac_thuc"))
        if rate_cols != {"khoa_dinh_danh", "thoi_gian_bat_dau_so", "so_lan_thu"}:
            raise LoiChuanHoa("gioi_han_xac_thuc columns differ from its preserved special schema")
        rate_row = conn.execute(
            "SELECT khoa_dinh_danh FROM gioi_han_xac_thuc ORDER BY khoa_dinh_danh LIMIT 1"
        ).fetchone()
        rate_count = conn.execute("SELECT COUNT(*) FROM gioi_han_xac_thuc").fetchone()[0]
        rate_data = conn.execute(
            "SELECT khoa_dinh_danh, thoi_gian_bat_dau_so, so_lan_thu "
            "FROM gioi_han_xac_thuc ORDER BY khoa_dinh_danh"
        ).fetchall()

        conn.execute("DROP INDEX IF EXISTS ix_gioi_han_xac_thuc_window")
        conn.execute(f'DROP INDEX IF EXISTS "{TEN_INDEX_GIOI_HAN_XAC_THUC}"')
        for name in sorted(existing_triggers):
            conn.execute(f'DROP TRIGGER "{name}"')

        temporary_tables = {}
        for table in metadata.sorted_tables:
            name = table.name
            temp_name = f"__chuan_hoa_khoa_{name}"
            if _co_bang(conn, temp_name):
                raise LoiChuanHoa(f"Temporary table already exists: {temp_name}")
            temp_meta = MetaData()
            for ref in metadata.sorted_tables:
                ref.to_metadata(temp_meta)
            temporary = table.to_metadata(temp_meta, name=temp_name)
            temporary.indexes.clear()
            create_sql = str(CreateTable(temporary).compile(dialect=sqlite_dialect.dialect()))
            create_sql = re.sub(
                rf"(REFERENCES\s+)[\"`\[]?{re.escape(temp_name)}[\"`\]]?\b",
                lambda match: f'{match.group(1)}"{name}"',
                create_sql,
                flags=re.I,
            )
            conn.execute(create_sql)
            temporary_tables[name] = temp_name

        for table in metadata.sorted_tables:
            name = table.name
            temp_name = temporary_tables[name]
            insert_cols = ", ".join(f'"{col}"' for col in target_columns[name])
            select_cols = ", ".join(f'"{col}"' for col in source_columns[name])
            conn.execute(
                f'INSERT INTO "{temp_name}" ({insert_cols}) SELECT {select_cols} FROM "{name}"'
            )
            copied = conn.execute(
                f'SELECT {insert_cols} FROM "{temp_name}" '
                f'ORDER BY "{primary_keys[name][1]}"'
            ).fetchall()
            if copied != source_rows[name]:
                raise LoiChuanHoa(
                    f"Row values changed while rebuilding {name}: "
                    f"before={source_rows[name][:1]!r}; after={copied[:1]!r}; "
                    f"source_columns={source_columns[name]!r}; target_columns={target_columns[name]!r}"
                )
            if conn.execute(f'SELECT COUNT(*) FROM "{temp_name}"').fetchone()[0] != before_counts[name]:
                raise LoiChuanHoa(f"Row count changed while rebuilding {name}")

        for name in reversed([table.name for table in metadata.sorted_tables]):
            conn.execute(f'DROP TABLE "{name}"')
        for name, temp_name in temporary_tables.items():
            conn.execute(f'ALTER TABLE "{temp_name}" RENAME TO "{name}"')
        for table in metadata.sorted_tables:
            for index in table.indexes:
                conn.execute(str(CreateIndex(index).compile(dialect=sqlite_dialect.dialect())))

        if rate_count != len(rate_data) or (rate_row[0] if rate_row else None) != (rate_data[0][0] if rate_data else None):
            raise LoiChuanHoa("Rate-limit table primary-key values changed during migration")
        conn.execute(
            f'CREATE INDEX "{TEN_INDEX_GIOI_HAN_XAC_THUC}" '
            "ON gioi_han_xac_thuc (thoi_gian_bat_dau_so)"
        )
        if conn.execute(
            "SELECT khoa_dinh_danh, thoi_gian_bat_dau_so, so_lan_thu "
            "FROM gioi_han_xac_thuc ORDER BY khoa_dinh_danh"
        ).fetchall() != rate_data:
            raise LoiChuanHoa("Rate-limit table values changed during migration")

        if hardening:
            for sql in TRIGGER_TIENG_VIET:
                conn.execute(sql)
        for name, (old_pk, new_pk) in primary_keys.items():
            values = conn.execute(f'SELECT "{new_pk}" FROM "{name}" ORDER BY "{new_pk}"').fetchall()
            original_values = [row[source_columns[name].index(old_pk)] for row in source_rows[name]]
            if values != [(value,) for value in original_values]:
                raise LoiChuanHoa(f"Primary-key values changed while rebuilding {name}")

        if clinical_hardening.applied(conn) != hardening:
            raise LoiChuanHoa("Clinical-hardening state changed during migration")
        applied = True

    _chay_trong_giao_dich(conn, thuc_hien)
    if can_chuan_hoa_ten_khoa_chinh(conn):
        raise LoiChuanHoa("Canonical naming checks still report pending schema changes")
    return applied
