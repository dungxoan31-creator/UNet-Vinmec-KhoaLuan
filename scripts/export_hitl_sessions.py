"""
Read-Only SQLite HITL Session Exporter (Task 14).
Safely extracts authenticated sessions, timelines, and before/after paired mask representations
into research JSON/CSV bundles without PHI or user credentials.
"""

import argparse
import csv
import hashlib
import hmac
import json
import os
import sqlite3
import sys
from pathlib import Path
from typing import Any

GOC_DU_AN = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if GOC_DU_AN not in sys.path:
    sys.path.insert(0, GOC_DU_AN)

from backend.core.patient_identity import bi_mat_pid_benh_nhan
from backend.services.inference_engine import InferenceEngine


def _pseudonym(key: bytes, namespace: str, value: str | None) -> str | None:
    if value is None:
        return None
    return hmac.new(key, f"hitl-export:{namespace}:v1:{value}".encode(), hashlib.sha256).hexdigest()


def export_hitl_sessions(
    duong_dan_db: str,
    thu_muc_dau_ra: str,
    session_ids: list[str] | None = None,
    so_dang_ky_nguoi_tham_gia: list[dict[str, Any]] | None = None,
    overwrite: bool = False,
):
    if os.path.exists(thu_muc_dau_ra) and not overwrite:
        raise FileExistsError(f"Output directory exists: {thu_muc_dau_ra}. Use --overwrite to replace.")
    os.makedirs(thu_muc_dau_ra, exist_ok=True)

    abs_db = os.path.abspath(duong_dan_db)
    if not os.path.isfile(abs_db):
        raise FileNotFoundError(f"Database not found at {abs_db}")
    key = bi_mat_pid_benh_nhan(create_if_missing=False)

    # Build registry lookup if provided or fallback to repo default
    reg_lookup = {}
    if so_dang_ky_nguoi_tham_gia is None:
        default_provenance = os.path.join(GOC_DU_AN, "docs", "evaluation", "hitl_session_provenance.csv")
        if os.path.isfile(default_provenance):
            with open(default_provenance, encoding="utf-8") as f:
                so_dang_ky_nguoi_tham_gia = list(csv.DictReader(f))

    if so_dang_ky_nguoi_tham_gia:
        for r in so_dang_ky_nguoi_tham_gia:
            code = r.get("participant_code")
            if code:
                reg_lookup[str(code).strip()] = r

    # Read-only SQLite URI connection (mode=ro)
    uri = Path(abs_db).as_uri() + "?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()

    try:
        # 1. Fetch sessions from the current physical schema, with a compatibility
        # mapping for pre-normalization databases.
        canonical = cursor.execute(
            "SELECT 1 FROM sqlite_schema WHERE type='table' AND name='phien_tuong_tac'"
        ).fetchone() is not None
        if canonical:
            s_table, s_pk, s_case_fk = "phien_tuong_tac", "phien_tuong_tac_id", "ca_kham_id"
            v_table, v_pk, v_patient_fk = "ca_kham", "ca_kham_id", "benh_nhan_id"
            b_table, b_pk, b_case_fk, b_response = "dot_danh_gia", "dot_danh_gia_id", "ca_kham_id", "du_lieu_phan_hoi_json"
            s_actor, s_role, s_origin = "nguoi_thao_tac_id", "vai_tro_nguoi_tham_gia", "nguon_goc_du_lieu"
            s_status, s_batch, s_created, s_completed = "trang_thai", "dot_danh_gia_id", "tao_luc", "hoan_thanh_luc"
            e_table, e_pk, e_session = "su_kien_tuong_tac", "su_kien_tuong_tac_id", "phien_tuong_tac_id"
            e_task, e_image, e_prediction = "nhiem_vu_id", "hinh_anh_id", "ket_qua_ai_id"
            e_seq, e_type, e_client_utc = "so_thu_tu", "loai_su_kien", "thoi_gian_client_utc"
            e_elapsed, e_session_elapsed = "thoi_gian_troi_qua_ms", "thoi_gian_phien_ms"
            p_table, p_pk, p_image, p_mask = "ket_qua_ai", "ket_qua_ai_id", "hinh_anh_id", "mat_na_rle_goc"
            r_table, r_pk, r_image, r_action, r_mask, r_prediction = "danh_gia", "danh_gia_id", "hinh_anh_id", "hanh_dong_bac_si", "mat_na_rle_xac_nhan", "ket_qua_ai_id"
            i_table, i_pk, i_case = "hinh_anh", "hinh_anh_id", "ca_kham_id"
        else:
            session_columns = {row[1] for row in cursor.execute("PRAGMA table_info(hitl_sessions)")}
            named_keys = "hitl_session_id" in session_columns
            s_table, s_pk, s_case_fk = "hitl_sessions", ("hitl_session_id" if named_keys else "id"), "visit_id"
            v_table, v_pk, v_patient_fk = "visits", ("visit_id" if named_keys else "id"), "patient_id"
            b_table, b_pk, b_case_fk, b_response = "review_batches", ("review_batch_id" if named_keys else "id"), "visit_id", "response_json"
            s_actor, s_role, s_origin = "actor_id", "participant_role", "data_origin"
            s_status, s_batch, s_created, s_completed = "status", "review_batch_id", "created_at", "completed_at"
            e_table, e_pk, e_session = "hitl_events", ("hitl_event_id" if named_keys else "id"), ("hitl_session_id" if named_keys else "session_id")
            e_task, e_image, e_prediction = "task_id", "image_id", "prediction_id"
            e_seq, e_type, e_client_utc = "seq", "event_type", "client_utc"
            e_elapsed, e_session_elapsed = "elapsed_ms", "session_elapsed_ms"
            p_table, p_pk, p_image, p_mask = "predictions", ("prediction_id" if named_keys else "id"), "image_id", "raw_mask_rle"
            r_table, r_pk, r_image, r_action, r_mask, r_prediction = "reviews", ("review_id" if named_keys else "id"), "image_id", "doctor_action", "verified_mask_rle", "prediction_id"
            i_table, i_pk, i_case = "images", ("image_id" if named_keys else "id"), "visit_id"

        query = f"""
            SELECT s.{s_pk} AS id, s.{s_case_fk} AS visit_id, v.{v_patient_fk} AS patient_id,
                   s.{s_actor} AS actor_id, s.{s_role} AS participant_role, s.{s_origin} AS data_origin,
                   s.{s_status} AS status, s.{s_batch} AS review_batch_id,
                   s.{s_created} AS created_at, s.{s_completed} AS completed_at,
                   b.{b_response} AS response_json
            FROM {s_table} s
            JOIN {v_table} v ON v.{v_pk} = s.{s_case_fk}
            LEFT JOIN {b_table} b ON b.{b_pk} = s.{s_batch} AND b.{b_case_fk} = v.{v_pk}
        """
        params = []
        if session_ids:
            placeholders = ",".join("?" for _ in session_ids)
            query += f" WHERE s.{s_pk} IN ({placeholders})"
            params = session_ids

        cursor.execute(query, params)
        session_rows = cursor.fetchall()

        sessions_data = []
        all_events_for_jsonl = []
        sessions_csv_rows = []

        for s in session_rows:
            sess_id = s["id"]
            visit_id = s["visit_id"]
            p_code = s["actor_id"]
            participant = _pseudonym(key, "participant", p_code)
            patient_group = _pseudonym(key, "patient", s["patient_id"])
            p_role = s["participant_role"]
            origin = s["data_origin"]
            status = s["status"]
            batch_id = s["review_batch_id"]
            created_at = s["created_at"]
            completed_at = s["completed_at"]

            # Provenance classification
            reg_entry = reg_lookup.get(str(p_code).strip()) if reg_lookup else None
            if reg_entry:
                sess_class = reg_entry.get("role_verified", "unverified")
                disposition = reg_entry.get("disposition", "quarantine")
            elif origin == "demo":
                sess_class = "technical_fixture"
                disposition = "quarantine_demo"
            elif str(p_role).lower() == "clinician":
                sess_class = "unverified"
                disposition = "quarantine"
            else:
                sess_class = "verified_technical"
                disposition = "included_technical"

            try:
                response = json.loads(s["response_json"]) if s["response_json"] else {}
            except (TypeError, ValueError):
                response = {}
            reviews = response.get("reviews") if isinstance(response, dict) else None
            review_ids = {
                item["image_id"]: item["review_id"] for item in reviews
                if isinstance(item, dict) and isinstance(item.get("image_id"), str)
                and isinstance(item.get("review_id"), str)
            } if isinstance(reviews, list) else {}
            sessions_csv_rows.append({
                "session_id": sess_id,
                "study_id": visit_id,
                "patient_group_id": patient_group,
                "participant_code": participant,
                "participant_role": p_role,
                "session_classification": sess_class,
                "provenance_disposition": disposition,
                "data_origin": origin,
                "status": status,
                "review_batch_id": batch_id,
                "created_at": created_at,
                "completed_at": completed_at,
            })

            # Fetch events for this session
            cursor.execute(
                f"SELECT {e_pk} AS event_id, {e_task} AS task_id, {e_image} AS image_id, "
                f"{e_prediction} AS prediction_id, {e_seq} AS seq, {e_type} AS event_type, "
                f"{e_client_utc} AS client_utc, {e_elapsed} AS elapsed_ms, "
                f"{e_session_elapsed} AS session_elapsed_ms FROM {e_table} "
                f"WHERE {e_session} = ? ORDER BY {e_task}, {e_seq} ASC",
                (sess_id,),
            )
            event_rows = cursor.fetchall()

            # An existing task can contain events from multiple images.
            tasks_map = {}
            for ev in event_rows:
                task_id = ev["task_id"]
                task_events = tasks_map.setdefault((task_id, ev["image_id"]), [])

                event_dict = {
                    "event_id": ev["event_id"],
                    "session_id": sess_id,
                    "task_id": task_id,
                    "image_id": ev["image_id"],
                    "prediction_id": ev["prediction_id"],
                    "seq": ev["seq"],
                    "event_type": ev["event_type"],
                    "client_utc": ev["client_utc"],
                    "elapsed_ms": ev["elapsed_ms"],
                    "session_elapsed_ms": ev["session_elapsed_ms"],
                    # Free-form client payloads are not part of the research export.
                    "payload": None,
                }
                task_events.append(event_dict)
                all_events_for_jsonl.append(event_dict)

            # Reconstruct tasks with pre/post masks
            tasks_list = []
            for (t_id, img_id), task_events in tasks_map.items():
                prediction_ids = {event["prediction_id"] for event in task_events if event["prediction_id"]}
                pred_id = next(iter(prediction_ids)) if len(prediction_ids) == 1 else None

                pre_mask_np = None
                post_mask_np = None
                doctor_action = "UNREVIEWED"

                # Fetch AI prediction
                if pred_id:
                    cursor.execute(
                        f"SELECT {p_mask} AS raw_mask_rle FROM {p_table} WHERE {p_pk} = ? AND {p_image} = ?",
                        (pred_id, img_id),
                    )
                    p_row = cursor.fetchone()
                    if p_row and p_row["raw_mask_rle"]:
                        try:
                            rle_dict = json.loads(p_row["raw_mask_rle"]) if isinstance(p_row["raw_mask_rle"], str) else p_row["raw_mask_rle"]
                            pre_mask_np = InferenceEngine.rle_to_mask(rle_dict)
                        except Exception:
                            pass

                # Fetch Doctor Review
                cursor.execute(
                    f"SELECT r.{r_action} AS doctor_action, r.{r_mask} AS verified_mask_rle, "
                    f"r.{r_prediction} AS prediction_id FROM {r_table} r "
                    f"JOIN {i_table} i ON i.{i_pk} = r.{r_image} "
                    f"WHERE r.{r_pk} = ? AND r.{r_image} = ? AND i.{i_case} = ?",
                    (review_ids.get(img_id), img_id, visit_id),
                )
                r_row = cursor.fetchone()
                if r_row and r_row["prediction_id"] == pred_id and len(prediction_ids) <= 1:
                    doctor_action = r_row["doctor_action"]
                    if r_row["verified_mask_rle"]:
                        try:
                            rle_dict = json.loads(r_row["verified_mask_rle"]) if isinstance(r_row["verified_mask_rle"], str) else r_row["verified_mask_rle"]
                            post_mask_np = InferenceEngine.rle_to_mask(rle_dict)
                        except Exception:
                            pass

                tasks_list.append({
                    "task_id": t_id,
                    "image_id": img_id,
                    "prediction_id": pred_id,
                    "doctor_action": doctor_action,
                    "pre_mask": pre_mask_np.tolist() if pre_mask_np is not None else None,
                    "post_mask": post_mask_np.tolist() if post_mask_np is not None else None,
                    "events": task_events,
                })

            sessions_data.append({
                "id": sess_id,
                "study_id": visit_id,
                "patient_group_id": patient_group,
                "participant_code": participant,
                "participant_role": p_role,
                "session_classification": sess_class,
                "provenance_disposition": disposition,
                "data_origin": origin,
                "status": status,
                "review_batch_id": batch_id,
                "created_at": created_at,
                "completed_at": completed_at,
                "tasks": tasks_list,
            })

        # Save sessions.csv
        csv_path = os.path.join(thu_muc_dau_ra, "sessions.csv")
        if sessions_csv_rows:
            with open(csv_path, "w", newline="", encoding="utf-8") as f:
                writer = csv.DictWriter(f, fieldnames=list(sessions_csv_rows[0].keys()))
                writer.writeheader()
                writer.writerows(sessions_csv_rows)

        # Save events.jsonl
        jsonl_path = os.path.join(thu_muc_dau_ra, "events.jsonl")
        with open(jsonl_path, "w", encoding="utf-8") as f:
            for ev in all_events_for_jsonl:
                f.write(json.dumps(ev) + "\n")

        # Save sessions.json
        sessions_json_path = os.path.join(thu_muc_dau_ra, "sessions.json")
        with open(sessions_json_path, "w", encoding="utf-8") as f:
            json.dump(sessions_data, f)

        print(f"[Export HITL] Exported {len(sessions_data)} sessions and {len(all_events_for_jsonl)} events to {thu_muc_dau_ra}")

    finally:
        conn.close()


def main():
    parser = argparse.ArgumentParser(description="Export HITL sessions and events from read-only SQLite database.")
    parser.add_argument("--db", required=True, help="Path to SQLite database file")
    parser.add_argument("--session-ids", default=None, help="Comma-separated session IDs to export")
    parser.add_argument("--participant-registry", default=None, help="Optional participant provenance registry CSV")
    parser.add_argument("--output", required=True, help="Output directory for raw export files")
    parser.add_argument("--overwrite", action="store_true", help="Allow overwriting output directory")
    args = parser.parse_args()

    registry = None
    if args.participant_registry and os.path.isfile(args.participant_registry):
        with open(args.participant_registry, encoding="utf-8") as f:
            registry = list(csv.DictReader(f))

    s_ids = [s.strip() for s in args.session_ids.split(",") if s.strip()] if args.session_ids else None
    export_hitl_sessions(args.db, args.output, session_ids=s_ids, so_dang_ky_nguoi_tham_gia=registry, overwrite=args.overwrite)


if __name__ == "__main__":
    main()

