"""Offline, transactional integrity upgrade for the canonical SQLite schema."""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime

from backend.db.schema_normalization import (
    ACTOR_MIGRATION,
    VIEW_MOI,
    LoiChuanHoa,
    _chay_trong_giao_dich,
    _doi_tuong,
    _fingerprint,
    _tai_tao_bang,
)

MIGRATION = "clinical_integrity_v1"

CANONICAL_NAMES = {
    "ix_hitl_sessions_study_id": "ix_hitl_sessions_visit_id",
    "trg_hitl_session_study_guard": "trg_hitl_session_visit_guard",
    "trg_hitl_event_study_match_insert": "trg_hitl_event_visit_match_insert",
    "trg_hitl_event_study_match_update": "trg_hitl_event_visit_match_update",
    "uq_study_source_content_sha256": "uq_images_visit_content_hash",
    "uq_study_idempotency_key_digest": "uq_visits_idempotency_key_digest",
    "uq_patients_id_facility": "uq_patients_patient_facility",
    "uq_prediction_id_image": "uq_predictions_prediction_image",
    "uq_session_task_seq": "uq_hitl_session_task_seq",
    "ck_studies_exam_status": "ck_visits_status",
    "ck_studies_status": "ck_visits_report_status",
}


def _canonical_sql(ddl):
    for old, new in CANONICAL_NAMES.items():
        ddl = re.sub(rf"\b{old}\b", new, ddl)
    return re.sub(r"\b((?:ix|uq|ck|fk)_)(?:studies)(_\w+)\b", r"\1visits\2", ddl)


def _integer(column, lower=0, upper=None):
    ceiling = f" AND {column} <= {upper}" if upper is not None else ""
    return f"typeof({column}) = 'integer' AND {column} >= {lower}{ceiling}"


def _measurement(column, *, positive=False):
    comparison = ">" if positive else ">="
    return f"typeof({column}) IN ('integer', 'real') AND {column} {comparison} 0 AND {column} <= 1.7976931348623157e308"


def _unit_interval(column):
    return f"typeof({column}) IN ('integer', 'real') AND {column} >= 0 AND {column} <= 1"


def _optional(column, predicate):
    return f"({column} IS NULL OR ({predicate}))"


def _boolean(column):
    return f"typeof({column}) = 'integer' AND {column} IN (0, 1)"


_date = "substr(visit_date, 1, 10)"
_date_check = (
    f"({_date} BETWEEN '0001-01-01' AND '9999-12-31' AND date({_date}, '+0 days') IS {_date}) "
    "AND (length(visit_date) = 10 OR (length(visit_date) = 16 AND substr(visit_date, 11, 1) = ' ' "
    "AND substr(visit_date, 12, 5) GLOB '[0-2][0-9]:[0-5][0-9]' AND substr(visit_date, 12, 2) < '24'))"
)

CHECKS = {
    "facilities": {
        "boolean": _boolean("is_active"),
        "config_json": _optional("config", "json_valid(config)"),
    },
    "users": {
        "booleans": " AND ".join(map(_boolean, ("is_active", "email_verified"))),
        "token_version": _integer("token_version"),
    },
    "patients": {
        "version": _integer("version", 1),
    },
    "visits": {
        "calendar": _date_check,
        "revision": _integer("review_revision"),
        "age": _optional("patient_age", _integer("patient_age", 0, 150)),
        "clinical_identity": (
            "(status <> 'COMPLETED' AND report_status NOT IN ('SIGNED_PRELIM', 'APPROVED', 'LOCKED')) "
            "OR (patient_id IS NOT NULL AND assignee_user_id IS NOT NULL)"
        ),
    },
    "images": {
        "dimensions": " AND ".join(_optional(c, _integer(c, 1)) for c in ("width", "height")),
        "spacing": _optional("pixel_spacing_mm", _measurement("pixel_spacing_mm", positive=True)),
        "calibration_source": (
            "calibration_source IS NULL OR upper(calibration_source) IN "
            "('NONE', 'UNKNOWN', 'MANUAL', 'MANUAL_CALIPER', 'DICOM')"
        ),
    },
    "predictions": {
        "inference_time": _optional("inference_time_ms", _integer("inference_time_ms")),
        "scores": " AND ".join(_optional(c, _unit_interval(c)) for c in ("confidence_score", "iqa_score")),
        "json": (
            "json_valid(raw_mask_rle) AND json_valid(measurements) "
            "AND (provenance_json IS NULL OR json_valid(provenance_json)) "
            "AND (response_extras_json IS NULL OR json_valid(response_extras_json))"
        ),
    },
    "reviews": {
        "measurements": " AND ".join(
            _optional(c, _measurement(c)) for c in ("max_diameter_mm", "ortho_diameter_mm", "total_area_cm2")
        ),
        "duration": _optional("time_spent_seconds", _integer("time_spent_seconds")),
        "ground_truth": (
            "(ground_truth_confirmed_by_user_id IS NOT NULL "
            "AND julianday(ground_truth_confirmed_at) IS NOT NULL "
            "AND ground_truth_mask_sha256 IS NOT NULL AND length(ground_truth_mask_sha256) = 64 "
            "AND ground_truth_mask_sha256 NOT GLOB '*[^0-9a-f]*') OR "
            "(ground_truth_confirmed_by_user_id IS NULL "
            "AND ground_truth_confirmed_at IS NULL AND ground_truth_mask_sha256 IS NULL)"
        ),
        "json": "json_valid(verified_mask_rle) AND (hitl_feedback IS NULL OR json_valid(hitl_feedback))",
    },
    "audit_logs": {
        "json": _optional("details", "json_valid(details)"),
    },
    "case_leases": {"interval": "coalesce(julianday(expires_at) > julianday(acquired_at), 0)"},
    "review_batches": {"json": "json_valid(response_json)"},
    "hitl_events": {
        "sequence": "typeof(seq) = 'integer' AND (seq >= 0 OR event_type = 'CONFIRM_SUCCEEDED')",
        "elapsed": " AND ".join(_measurement(c) for c in ("elapsed_ms", "session_elapsed_ms")),
        "json": _optional("payload", "json_valid(payload)"),
    },
    "region_assignment_batches": {
        "revision": _integer("review_revision"),
        "json": "json_valid(response_json)",
    },
    "region_caliper_events": {
        "diameters": f"{_measurement('diameter_px')} AND {_optional('diameter_mm', _measurement('diameter_mm'))}",
        "spacing": _optional("pixel_spacing_mm", _measurement("pixel_spacing_mm", positive=True)),
        "json": "json_valid(points_json)",
    },
}

# Legacy captures use an integer followed by the Vietnamese unit. Accept only
# exact representations that can be converted without guessing a clinical value.
_age_number = "CASE WHEN substr(patient_age, -5) = ' tuổi' THEN substr(patient_age, 1, length(patient_age)-5) ELSE patient_age END"
_age_storage = (
    "CASE WHEN patient_age IS NULL OR trim(patient_age) = '' THEN NULL "
    f"WHEN CAST(CAST(({_age_number}) AS INTEGER) AS TEXT) = CAST(({_age_number}) AS TEXT) "
    f"THEN CAST(({_age_number}) AS INTEGER) ELSE patient_age END"
)


def _user(identity, facility, *, clinical=False):
    scope = f"u.facility_id IS {facility}"
    eligibility = (
        " AND u.is_active = 1 AND EXISTS (SELECT 1 FROM user_role_grants g "
        "WHERE g.user_id = u.user_id AND g.role = 'DOCTOR')" if clinical else ""
    )
    return f"EXISTS (SELECT 1 FROM users u WHERE u.user_id = {identity} AND ({scope}){eligibility})"


def _facility(table, predicate):
    return f"(SELECT v.facility_id FROM visits v {table} WHERE {predicate})"


def _tenant_rules(row, *, writing):
    visit = _facility("", f"v.visit_id = {row}.visit_id")
    review = _facility("JOIN images i ON i.visit_id = v.visit_id", f"i.image_id = {row}.image_id")
    visit_id = f"(SELECT i.visit_id FROM images i WHERE i.image_id = {row}.image_id)"
    assignee = f"(SELECT v.assignee_user_id FROM visits v WHERE v.visit_id = {visit_id})"
    session_facility = "(SELECT facility_id FROM visits WHERE visit_id = s.visit_id)"
    supervisor = (
        f"{row}.event_type = 'CONFIRM_SUCCEEDED' AND EXISTS (SELECT 1 FROM user_role_grants admin "
        f"WHERE admin.role = 'ADMIN' AND admin.user_id = {row}.actor_id)"
    )
    active_admin = (
        f"EXISTS (SELECT 1 FROM user_role_grants admin JOIN users ua ON ua.user_id = admin.user_id "
        f"WHERE admin.role = 'ADMIN' AND admin.user_id = {row}.actor_id AND ua.is_active = 1)"
    )
    return {
        ("visits", "assignee"): (
            f"{row}.assignee_user_id IS NULL OR {_user(f'{row}.assignee_user_id', f'{row}.facility_id', clinical=writing)}",
            ("assignee_user_id", "facility_id"),
        ),
        ("patients", "receiver"): (
            f"{row}.received_by_user_id IS NULL OR {_user(f'{row}.received_by_user_id', f'{row}.facility_id', clinical=writing)}",
            ("received_by_user_id", "facility_id"),
        ),
        ("notifications", "scope"): (
            f"EXISTS (SELECT 1 FROM users u WHERE u.user_id = {row}.recipient_user_id "
            f"AND ({row}.visit_id IS NULL OR u.facility_id IS {visit}))",
            ("recipient_user_id", "visit_id"),
        ),
        ("reviews", "reviewer"): (
            ("" if writing else f"{row}.doctor_user_id IS NULL OR ")
            + _user(f"{row}.doctor_user_id", review, clinical=writing),
            ("doctor_user_id", "image_id"),
        ),
        ("reviews", "confirmation"): (
            f"{row}.ground_truth_confirmed_by_user_id IS NULL OR ("
            f"{_user(f'{row}.ground_truth_confirmed_by_user_id', review, clinical=writing)}"
            + (f" AND {row}.ground_truth_confirmed_by_user_id = {assignee}" if writing else "")
            + ")",
            ("ground_truth_confirmed_by_user_id", "ground_truth_confirmed_at", "ground_truth_mask_sha256", "image_id"),
        ),
        ("case_leases", "owner"): (
            _user(f"{row}.owner_user_id", visit, clinical=writing),
            ("owner_user_id", "visit_id"),
        ),
        ("hitl_sessions", "actor"): (
            _user(f"{row}.actor_id", visit, clinical=writing)
            + f" AND ({row}.review_batch_id IS NULL OR EXISTS (SELECT 1 FROM review_batches b "
            f"WHERE b.review_batch_id = {row}.review_batch_id AND b.visit_id = {row}.visit_id))",
            ("actor_id", "visit_id", "review_batch_id"),
        ),
        ("hitl_events", "actor"): (
            ("" if writing else f"{row}.actor_id IS NULL OR ")
            + f"EXISTS (SELECT 1 FROM hitl_sessions s WHERE s.hitl_session_id = {row}.hitl_session_id "
            + f"AND (s.actor_id = {row}.actor_id OR ({supervisor})) "
            + f"AND {_user(f'{row}.actor_id', session_facility, clinical=writing)}"
            + ")",
            ("actor_id", "hitl_session_id", "event_type"),
        ),
    }


def _latest_review(image):
    return (
        f"(SELECT r.review_id FROM reviews r WHERE r.image_id = {image} "
        "ORDER BY r.created_at DESC, r.review_id DESC LIMIT 1)"
    )


_completed_review = (
    "r.doctor_user_id IS NOT NULL AND "
    "(CASE WHEN json_valid(r.verified_mask_rle) THEN json_type(r.verified_mask_rle) IN ('object', 'array') END) "
    "AND (r.hitl_feedback IS NULL OR CASE WHEN json_valid(r.hitl_feedback) THEN "
    "(json_type(r.hitl_feedback) = 'null' OR (json_type(r.hitl_feedback) = 'object' "
    "AND (json_type(r.hitl_feedback, '$.review_status') IS NULL "
    "OR json_extract(r.hitl_feedback, '$.review_status') IS 'COMPLETED'))) END)"
)


def _active_images(visit):
    return f"i.visit_id = {visit} AND NOT EXISTS (SELECT 1 FROM images replacement WHERE replacement.replaces_image_id = i.image_id)"


def _complete(visit):
    active = _active_images(f"{visit}.visit_id")
    return (
        f"{visit}.report_status IN ('REVIEWED', 'SIGNED_PRELIM', 'APPROVED', 'LOCKED') "
        f"AND EXISTS (SELECT 1 FROM images i WHERE {active}) "
        f"AND ({visit}.ovary_side <> 'BOTH' OR 2 = (SELECT count(DISTINCT i.laterality) FROM images i "
        f"WHERE {active} AND i.laterality IN ('L', 'R'))) "
        f"AND NOT EXISTS (SELECT 1 FROM images i WHERE {active} AND "
        "(i.quality_status IN ('NEEDS_REUPLOAD', 'REJECTED') OR NOT EXISTS (SELECT 1 FROM reviews r WHERE "
        f"r.review_id = {_latest_review('i.image_id')} AND {_completed_review} AND "
        f"{_user('r.doctor_user_id', f'{visit}.facility_id')})))"
    )


def _signoff(visit):
    # The API additionally verifies the digest and renders the signed snapshot.
    # SQLite validates the signer, revision, instant, and review identities.
    return f"""EXISTS (
        SELECT 1 FROM audit_logs a
        WHERE a.audit_log_id = (
            SELECT latest.audit_log_id FROM audit_logs latest
            WHERE latest.entity_name = 'study' AND latest.entity_id = {visit}.visit_id
              AND latest.action_type = 'CLINICAL_CASE_SIGNOFF'
            ORDER BY latest.created_at DESC, latest.audit_log_id DESC LIMIT 1
        )
        AND json_extract(a.details, '$.status') = {visit}.report_status
        AND json_extract(a.details, '$.digest_version') = 2
        AND json_type(a.details, '$.review_revision') = 'integer'
        AND json_extract(a.details, '$.review_revision') = {visit}.review_revision
        AND json_extract(a.details, '$.facility_id') = {visit}.facility_id
        AND json_extract(a.details, '$.patient_id') = {visit}.patient_id
        AND json_type(a.details, '$.conclusion') = 'text'
        AND length(trim(json_extract(a.details, '$.conclusion'))) > 0
        AND length(trim(json_extract(a.details, '$.doctor_name'))) > 0
        AND length(trim(json_extract(a.details, '$.doctor_title'))) > 0
        AND length(json_extract(a.details, '$.signoff_digest')) = 64
        AND json_extract(a.details, '$.signoff_digest') NOT GLOB '*[^0-9a-f]*'
        AND strftime('%d/%m/%Y %H:%M', a.created_at) = json_extract(a.details, '$.signed_at')
        AND (
            json_extract(a.details, '$.doctor_id') = a.actor_id
            OR json_extract(a.details, '$.doctor_username') = a.actor_id
        )
        AND EXISTS (SELECT 1 FROM users signer WHERE signer.user_id = json_extract(a.details, '$.doctor_id'))
        AND {_user("json_extract(a.details, '$.doctor_id')", f'{visit}.facility_id', clinical=True)}
        AND (json_extract(a.details, '$.doctor_id') = {visit}.assignee_user_id OR EXISTS (
            SELECT 1 FROM user_role_grants WHERE role = 'ADMIN'
            AND user_id = json_extract(a.details, '$.doctor_id')
        ))
        AND json_type(a.details, '$.image_measurements') = 'array'
        AND json_array_length(a.details, '$.image_measurements') > 0
        AND json_array_length(a.details, '$.image_measurements') = (
            SELECT count(*) FROM images i JOIN reviews r ON r.review_id = {_latest_review('i.image_id')}
            WHERE {_active_images(f'{visit}.visit_id')}
              AND coalesce(json_extract(r.hitl_feedback, '$.disposition'), '') <> 'EXCLUDED'
        )
        AND NOT EXISTS (
            SELECT 1 FROM json_each(a.details, '$.image_measurements') signed
            WHERE NOT EXISTS (
                SELECT 1 FROM images i JOIN reviews r ON r.review_id = {_latest_review('i.image_id')}
                WHERE {_active_images(f'{visit}.visit_id')}
                  AND i.image_id = json_extract(signed.value, '$.image_id')
                  AND r.review_id = json_extract(signed.value, '$.review_id')
                  AND i.laterality IS json_extract(signed.value, '$.laterality')
                  AND coalesce(json_extract(r.hitl_feedback, '$.disposition'), '') <> 'EXCLUDED'
            )
        )
        AND NOT EXISTS (
            SELECT 1 FROM json_each(a.details, '$.image_measurements')
            GROUP BY json_extract(value, '$.review_id') HAVING count(*) > 1
        )
    )"""


def _rule(table, name, event, failure):
    operation = event.split()[0].lower()
    return (
        f"CREATE TRIGGER trg_{table}_{name}_{operation} BEFORE {event} ON {table} "
        f"WHEN {failure} BEGIN SELECT RAISE(ABORT, 'Clinical integrity: {table}.{name}'); END"
    )


def _changed(columns):
    return "(" + " OR ".join(f"OLD.{c} IS NOT NEW.{c}" for c in columns) + ")"


def _clinical_feedback(row):
    feedback = f"{row}.hitl_feedback"
    return f"""CASE WHEN {feedback} IS NULL OR json_type({feedback}) = 'null' THEN '{{}}'
        ELSE json_remove({feedback}, '$.overlay_qc') END"""


def _triggers():
    for (table, name), (predicate, columns) in _tenant_rules("NEW", writing=True).items():
        yield _rule(table, name, "INSERT", f"({predicate}) IS NOT TRUE")
        yield _rule(table, name, f"UPDATE OF {', '.join(columns)}", f"{_changed(columns)} AND ({predicate}) IS NOT TRUE")

    # User identities and facility affiliation may be transferred only after
    # dependent clinical relationships have been resolved explicitly.
    references = (
        ("visits", "assignee_user_id"), ("patients", "received_by_user_id"), ("reviews", "doctor_user_id"),
        ("reviews", "ground_truth_confirmed_by_user_id"), ("case_leases", "owner_user_id"),
        ("notifications", "recipient_user_id"), ("hitl_sessions", "actor_id"), ("hitl_events", "actor_id"),
        ("review_batches", "actor_id"),
        ("region_assignment_batches", "actor_user_id"), ("region_caliper_events", "actor_user_id"),
    )
    used = " OR ".join(
        f"EXISTS (SELECT 1 FROM {table} WHERE {column} = OLD.user_id)"
        for table, column in references
    )
    yield _rule("users", "linked_scope", "UPDATE OF user_id, facility_id",
                f"{_changed(('user_id', 'facility_id'))} AND ({used})")
    # REPLACE deletes its conflicting row even with recursive_triggers OFF.
    yield _rule("users", "identity", "INSERT",
                "EXISTS (SELECT 1 FROM users WHERE user_id = NEW.user_id "
                "OR email = NEW.email COLLATE NOCASE OR google_subject = NEW.google_subject)")
    yield _rule("users", "hitl_history", "DELETE",
                "EXISTS (SELECT 1 FROM hitl_sessions WHERE actor_id = OLD.user_id) "
                "OR EXISTS (SELECT 1 FROM hitl_events WHERE actor_id = OLD.user_id)")
    yield _rule("visits", "identity", "INSERT",
                "EXISTS (SELECT 1 FROM visits WHERE visit_id = NEW.visit_id OR visit_no = NEW.visit_no "
                "OR idempotency_key_digest = NEW.idempotency_key_digest)")
    yield _rule("visits", "scope", "UPDATE OF visit_id, facility_id", _changed(("visit_id", "facility_id")))
    yield _rule("visits", "revision", "UPDATE OF review_revision", "NEW.review_revision < OLD.review_revision")
    yield _rule(
        "hitl_sessions",
        "identity",
        "UPDATE OF hitl_session_id, visit_id, actor_id",
        _changed(("hitl_session_id", "visit_id", "actor_id")),
    )
    yield _rule("hitl_sessions", "identity", "INSERT", "EXISTS (SELECT 1 FROM hitl_sessions WHERE hitl_session_id = NEW.hitl_session_id)")
    # A review batch can be linked at finalization and must keep its visit.
    yield _rule("review_batches", "scope", "UPDATE OF visit_id",
                "OLD.visit_id IS NOT NEW.visit_id AND EXISTS (SELECT 1 FROM hitl_sessions WHERE review_batch_id = OLD.review_batch_id)")

    final = "NEW.status = 'COMPLETED' OR NEW.report_status IN ('SIGNED_PRELIM', 'APPROVED', 'LOCKED')"
    yield _rule("visits", "final_state", "INSERT", final)
    yield _rule(
        "visits", "final_state", "UPDATE OF status, report_status, patient_id, assignee_user_id, ovary_side",
        f"{_changed(('status', 'report_status', 'patient_id', 'assignee_user_id', 'ovary_side'))} AND ({final}) "
        f"AND (({_complete('NEW')}) IS NOT TRUE OR "
        f"({_user('NEW.assignee_user_id', 'NEW.facility_id', clinical=True)}) IS NOT TRUE "
        "OR (NEW.report_status = 'LOCKED' AND NEW.status <> 'COMPLETED'))",
    )
    yield _rule(
        "visits", "signature", "UPDATE OF report_status, review_revision, patient_id, assignee_user_id, ovary_side",
        "NEW.report_status IN ('SIGNED_PRELIM', 'APPROVED') AND ("
        f"{_changed(('report_status', 'patient_id', 'assignee_user_id', 'ovary_side'))} OR "
        "(NEW.review_revision IS NOT OLD.review_revision AND NOT (OLD.status = 'IN_PROGRESS' "
        "AND NEW.status = 'COMPLETED' AND NEW.review_revision = OLD.review_revision + 1))) "
        f"AND ({_signoff('NEW')}) IS NOT TRUE",
    )
    yield _rule("visits", "locked", "UPDATE",
                "OLD.report_status = 'LOCKED' AND "
                + _changed(("status", "report_status", "review_revision", "patient_id", "assignee_user_id", "ovary_side")))
    yield _rule(
        "visits", "signed_context", "UPDATE",
        "OLD.report_status IN ('SIGNED_PRELIM', 'APPROVED', 'LOCKED') AND "
        "(NEW.report_status NOT IN ('SIGNED_PRELIM', 'APPROVED', 'LOCKED') "
        "OR (OLD.report_status = 'APPROVED' AND NEW.report_status = 'SIGNED_PRELIM') "
        "OR (OLD.status = 'COMPLETED' AND NEW.status <> 'COMPLETED') "
        f"OR {_changed(('patient_id', 'assignee_user_id', 'visit_date', 'patient_age', 'ovary_side', 'contralateral_status', 'clinical_indication', 'menopausal_status', 'probe_type'))})",
    )

    finalized = "(v.status = 'COMPLETED' OR v.report_status IN ('SIGNED_PRELIM', 'APPROVED', 'LOCKED'))"
    for ref, event in (("NEW", "INSERT"), ("OLD", "DELETE")):
        yield _rule("images", "finalized", event,
                    f"EXISTS (SELECT 1 FROM visits v WHERE v.visit_id = {ref}.visit_id AND {finalized})")
        yield _rule("reviews", "finalized", event,
                    f"EXISTS (SELECT 1 FROM visits v JOIN images i ON i.visit_id = v.visit_id "
                    f"WHERE i.image_id = {ref}.image_id AND {finalized})")
    yield _rule("images", "finalized", "UPDATE",
                f"{_changed(('image_id', 'quality_status', 'laterality', 'raw_path', 'width', 'height', 'pixel_spacing_mm', 'calibration_source'))} "
                f"AND EXISTS (SELECT 1 FROM visits v WHERE v.visit_id = OLD.visit_id AND {finalized})")
    review_fields = (
        "review_id", "image_id", "prediction_id", "doctor_user_id", "doctor_action", "verified_mask_rle",
        "max_diameter_mm", "ortho_diameter_mm", "total_area_cm2", "lesion_type", "clinical_notes",
        "time_spent_seconds", "created_at",
    )
    yield _rule("reviews", "finalized", "UPDATE",
                f"({_changed(review_fields)} OR (OLD.hitl_feedback IS NOT NEW.hitl_feedback AND "
                f"({_clinical_feedback('OLD')}) IS NOT ({_clinical_feedback('NEW')}))) "
                f"AND EXISTS (SELECT 1 FROM visits v JOIN images i ON i.visit_id = v.visit_id "
                f"WHERE i.image_id IN (OLD.image_id, NEW.image_id) AND {finalized})")
    yield _rule("reviews", "replace", "INSERT", "EXISTS (SELECT 1 FROM reviews WHERE review_id = NEW.review_id)")
    yield _rule("images", "replace", "INSERT",
                "EXISTS (SELECT 1 FROM images WHERE image_id = NEW.image_id OR "
                "(visit_id = NEW.visit_id AND source_content_sha256 = NEW.source_content_sha256) OR "
                "upload_idempotency_key_digest = NEW.upload_idempotency_key_digest)")
    yield _rule(
        "reviews", "confirm_current", "UPDATE OF ground_truth_confirmed_by_user_id, ground_truth_confirmed_at, ground_truth_mask_sha256",
        f"{_changed(('ground_truth_confirmed_by_user_id', 'ground_truth_confirmed_at', 'ground_truth_mask_sha256'))} AND "
        f"(OLD.ground_truth_confirmed_by_user_id IS NOT NULL OR (NEW.ground_truth_confirmed_by_user_id IS NOT NULL AND ("
        f"NEW.review_id IS NOT {_latest_review('NEW.image_id')} OR "
        "coalesce(json_extract(NEW.hitl_feedback, '$.review_status'), 'COMPLETED') <> 'COMPLETED' OR "
        "json_extract(NEW.hitl_feedback, '$.disposition') IS 'EXCLUDED')))",
    )
    yield _rule("reviews", "confirm_current", "INSERT", "NEW.ground_truth_confirmed_by_user_id IS NOT NULL")
    yield _rule(
        "reviews", "confirmed_snapshot", "UPDATE",
        "OLD.ground_truth_confirmed_by_user_id IS NOT NULL AND "
        + _changed(("verified_mask_rle", "image_id", "ground_truth_confirmed_at", "ground_truth_mask_sha256")),
    )


def preflight(conn):
    """Return violation counts keyed by invariant, without disclosing row data."""
    failures = {}
    for table, rules in CHECKS.items():
        if not conn.execute("SELECT 1 FROM sqlite_schema WHERE type='table' AND name=?", (table,)).fetchone():
            if table in {"region_caliper_events", "region_assignment_batches"}:
                continue
            raise LoiChuanHoa(f"Expected canonical table {table}")
        for name, predicate in rules.items():
            if table == "visits" and name == "age":
                predicate = re.sub(r"\bpatient_age\b", f"({_age_storage})", predicate)
            count = conn.execute(f"SELECT count(*) FROM {table} WHERE ({predicate}) IS NOT TRUE").fetchone()[0]
            if count:
                failures[f"{table}.{name}"] = count
    for (table, name), (predicate, _) in _tenant_rules("row", writing=False).items():
        count = conn.execute(f"SELECT count(*) FROM {table} row WHERE ({predicate}) IS NOT TRUE").fetchone()[0]
        if count:
            failures[f"{table}.{name}"] = count
    count = conn.execute(
        f"SELECT count(*) FROM visits v WHERE v.status = 'COMPLETED' AND ({_complete('v')}) IS NOT TRUE"
    ).fetchone()[0]
    if count:
        failures["visits.completed_review"] = count
    count = conn.execute("""
        SELECT count(*) FROM visits v WHERE v.report_status IN ('SIGNED_PRELIM', 'APPROVED')
        AND NOT EXISTS (
            SELECT 1 FROM audit_logs a
            WHERE a.audit_log_id = (
                SELECT latest.audit_log_id FROM audit_logs latest
                WHERE latest.entity_name = 'study' AND latest.entity_id = v.visit_id
                  AND latest.action_type = 'CLINICAL_CASE_SIGNOFF'
                ORDER BY latest.created_at DESC, latest.audit_log_id DESC LIMIT 1
            )
            AND a.created_at IS NOT NULL
            AND json_extract(a.details, '$.status') = v.report_status
            AND json_type(a.details, '$.review_revision') = 'integer'
            AND json_array_length(a.details, '$.image_measurements') > 0
            AND NOT EXISTS (
                SELECT 1 FROM json_each(a.details, '$.image_measurements') signed
                WHERE NOT EXISTS (
                    SELECT 1 FROM reviews r JOIN images i ON i.image_id = r.image_id
                    WHERE r.review_id = json_extract(signed.value, '$.review_id') AND i.visit_id = v.visit_id
                      AND i.image_id = json_extract(signed.value, '$.image_id')
                )
            )
        )
    """).fetchone()[0]
    if count:
        failures["visits.missing_signoff"] = count
    return failures


def applied(conn):
    return conn.execute(
        "SELECT 1 FROM sqlite_schema WHERE type='trigger' AND name IN ("
        "'trg_visits_signature_update', 'trg_nhat_ky_kiem_toan_no_update', "
        "'trg_ca_kham_bac_si_phu_trach_insert', 'trg_nhat_ky_kiem_toan_khong_cap_nhat', "
        "'trg_ca_kham_bac_si_phu_trach_them')"
    ).fetchone() is not None


def _install_guards(conn):
    if conn.execute("SELECT 1 FROM sqlite_schema WHERE type='table' AND name='ca_kham'").fetchone():
        from backend.db.schema_normalization import TRIGGER_TIENG_VIET
        for sql in TRIGGER_TIENG_VIET:
            conn.execute(sql.replace("CREATE TRIGGER ", "CREATE TRIGGER IF NOT EXISTS ", 1))
        return

    from backend.db.database import (
        HITL_STUDY_GUARD_TRIGGERS_SQLITE,
        IMAGE_LINEAGE_TRIGGERS_SQLITE,
        _ensure_audit_immutability,
        _ensure_region_snapshot_guards,
    )

    for trg in ("trg_studies_view_insert", "trg_studies_view_update", "trg_studies_view_delete"):
        conn.execute(f'DROP TRIGGER IF EXISTS "{trg}"')
    for legacy_view in (
        "studies",
        "benh_nhan",
        "ca_khao_sat",
        "hinh_anh",
        "ket_qua_ai",
        "ban_danh_gia",
        "nhat_ky_kiem_toan",
    ):
        conn.execute(f'DROP VIEW IF EXISTS "{legacy_view}"')
    for sql in VIEW_MOI.values():
        conn.execute(sql.replace("CREATE VIEW ", "CREATE VIEW IF NOT EXISTS ", 1))
    _ensure_audit_immutability(conn)
    for sql in (*HITL_STUDY_GUARD_TRIGGERS_SQLITE, *IMAGE_LINEAGE_TRIGGERS_SQLITE):
        conn.execute(_canonical_sql(sql))
    if conn.execute("SELECT 1 FROM sqlite_schema WHERE type='table' AND name='region_assignment_batches'").fetchone():
        _ensure_region_snapshot_guards(conn)
    for sql in _triggers():
        conn.execute(sql)
    for (name,) in conn.execute("SELECT name FROM sqlite_schema WHERE type='view'").fetchall():
        conn.execute('SELECT * FROM "' + name.replace('"', '""') + '" LIMIT 0')


def sqlite_metadata(source_metadata):
    """Return the declarative SQLite schema used for a new database."""
    from sqlalchemy import CheckConstraint, MetaData

    metadata = MetaData()
    for table in source_metadata.sorted_tables:
        new_table = table.to_metadata(metadata)
        existing_names = {c.name for c in new_table.constraints if c.name}
        for name, predicate in CHECKS.get(table.name, {}).items():
            ck_name = f"ck_{table.name}_{name}"
            if ck_name not in existing_names:
                new_table.append_constraint(CheckConstraint(predicate, name=ck_name))
        for constraint in new_table.constraints:
            if constraint.name:
                constraint.name = _canonical_sql(constraint.name)
        for index in new_table.indexes:
            index.name = _canonical_sql(index.name)
    return metadata


def create_schema(connection, source_metadata):
    """Install the canonical schema on an empty database inside the startup lock."""
    source_metadata.create_all(bind=connection)
    conn = connection.connection.driver_connection
    _install_guards(conn)


def apply(conn, *, expected_fingerprint=None):
    """Install validated constraints and views, leaving all failure cases unchanged."""
    from backend.db.schema_normalization import _ten_triggers_hien_tai

    canonical = conn.execute("SELECT 1 FROM sqlite_schema WHERE type='table' AND name='ca_kham'").fetchone()

    def already_installed():
        if not canonical:
            return applied(conn)
        installed = {row[0] for row in conn.execute("SELECT name FROM sqlite_schema WHERE type='trigger'")}
        return _ten_triggers_hien_tai() <= installed

    if already_installed():
        return False
    changed = False

    def upgrade():
        nonlocal changed
        if already_installed():
            return
        before = _fingerprint(conn)
        if expected_fingerprint is not None and before != expected_fingerprint:
            raise LoiChuanHoa("Database changed after the backup.")
        if canonical:
            _install_guards(conn)
            changed = True
            return
        failures = preflight(conn)
        if failures:
            raise LoiChuanHoa(f"Clinical integrity preflight failed: {json.dumps(failures, sort_keys=True)}")
        objects = _doi_tuong(conn)
        for kind, name, _, _ in objects:
            if kind == "view" and (
                name in VIEW_MOI
                or name in {
                    "studies",
                    "benh_nhan",
                    "ca_khao_sat",
                    "hinh_anh",
                    "ket_qua_ai",
                    "ban_danh_gia",
                    "nhat_ky_kiem_toan",
                }
            ):
                conn.execute(f'DROP VIEW "{name}"')
        for trg in ("trg_studies_view_insert", "trg_studies_view_update", "trg_studies_view_delete"):
            conn.execute(f'DROP TRIGGER IF EXISTS "{trg}"')
        for kind, table, _, ddl in objects:
            if kind != "table" or table not in CHECKS:
                continue
            canonical_ddl = _canonical_sql(ddl)
            missing_checks = [
                f"CONSTRAINT ck_{table}_{name} CHECK ({predicate})"
                for name, predicate in CHECKS[table].items()
                if not re.search(rf"\bck_{table}_{name}\b", canonical_ddl)
            ]
            if not missing_checks and table != "visits":
                continue
            temp = f"{table}__clinical"
            amended = re.sub(r'^CREATE TABLE\s+(?:"[^"]+"|\w+)', f'CREATE TABLE "{temp}"', canonical_ddl, count=1)
            overrides = None
            if table == "visits":
                amended = re.sub(r'(?i)\bpatient_age\s+VARCHAR\(20\)', "patient_age INTEGER", amended)
                overrides = {"patient_age": _age_storage}
            if missing_checks:
                amended = amended[:amended.rindex(")")] + ",\n" + ",\n".join(missing_checks) + "\n)"
            associated = list(
                dict.fromkeys(
                    _canonical_sql(sql)
                    for kind, _, owner, sql in objects
                    if owner == table and kind in ("index", "trigger")
                )
            )
            _tai_tao_bang(conn, table, amended, [], associated, temp, ghi_de=overrides, compare_values=True)
        for kind, name, owner, sql in objects:
            if kind in ("index", "trigger") and owner not in CHECKS and owner != "studies" and sql != _canonical_sql(sql):
                conn.execute(f'DROP {kind} "{name}"')
                conn.execute(_canonical_sql(sql))
        _install_guards(conn)
        after = _fingerprint(conn)
        conn.execute(
            "INSERT INTO audit_logs (entity_name, entity_id, action_type, actor_id, details, created_at) "
            "VALUES ('schema', ?, 'SCHEMA_MIGRATION_UP', ?, ?, ?)",
            (MIGRATION, ACTOR_MIGRATION, json.dumps({"before_fingerprint": before, "after_fingerprint": after}),
             datetime.now(UTC).isoformat(sep=" ")),
        )
        changed = True

    _chay_trong_giao_dich(conn, upgrade)
    return changed
