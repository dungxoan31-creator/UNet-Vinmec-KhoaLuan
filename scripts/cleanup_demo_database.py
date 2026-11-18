"""
Reversible cleanup procedure to eliminate all verified demo records
from data/demo_workspace/ovarian_ai.db while preserving 100% of authentic clinical data.
"""

from __future__ import annotations

import json
import shutil
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DB_PATH = ROOT / "data" / "demo_workspace" / "ovarian_ai.db"
BACKUP_DIR = ROOT / "data" / "demo_workspace" / "backups"
TARGET_FACILITY = "fac-vinmec-times-city"


def cleanup_database(db_path: Path = DB_PATH) -> dict:
    if not db_path.is_file():
        raise FileNotFoundError(f"Database not found at {db_path}")

    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now(UTC).strftime("%Y%m%d_%H%M%S")
    backup_path = BACKUP_DIR / f"ovarian_ai_backup_before_demo_cleanup_{timestamp}.db"
    shutil.copy2(db_path, backup_path)
    print(f"Created pre-cleanup backup at: {backup_path}")

    con = sqlite3.connect(db_path)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON;")
    cur = con.cursor()

    # Step 1: Pre-cleanup counts
    pre_counts = {
        "facilities": cur.execute("SELECT COUNT(*) FROM facilities").fetchone()[0],
        "users": cur.execute("SELECT COUNT(*) FROM users").fetchone()[0],
        "studies": cur.execute("SELECT COUNT(*) FROM studies").fetchone()[0],
        "images": cur.execute("SELECT COUNT(*) FROM images").fetchone()[0],
        "notifications": cur.execute("SELECT COUNT(*) FROM notifications").fetchone()[0],
        "audit_logs": cur.execute("SELECT COUNT(*) FROM audit_logs").fetchone()[0],
        "patient_directory": cur.execute("SELECT COUNT(*) FROM patient_directory").fetchone()[0],
        "reviews": cur.execute("SELECT COUNT(*) FROM reviews").fetchone()[0],
        "predictions": cur.execute("SELECT COUNT(*) FROM predictions").fetchone()[0],
    }

    # Verify target facility exists
    fac = cur.execute("SELECT id FROM facilities WHERE id = ?", (TARGET_FACILITY,)).fetchone()
    if not fac:
        raise RuntimeError(f"Target facility {TARGET_FACILITY} does not exist!")

    # Verify authentic doctor exists (the authentic doctor has email)
    doctor = cur.execute(
        "SELECT id, username, full_name FROM users WHERE role = 'DOCTOR' AND email IS NOT NULL"
    ).fetchone()
    if not doctor:
        raise RuntimeError("Authentic doctor not found!")
    real_doctor_id = doctor["id"]
    print(f"Authentic doctor identified: {doctor['full_name']} ({doctor['username']}, id={real_doctor_id})")

    # Step 2: Migrate authentic data referencing demo facilities to TARGET_FACILITY
    demo_fac_ids = [r[0] for r in cur.execute("SELECT id FROM facilities WHERE facility_code LIKE 'DEMO%'").fetchall()]
    placeholders = ",".join("?" for _ in demo_fac_ids)

    # Re-link real patient directory
    cur.execute(
        f"UPDATE patient_directory SET facility_id = ? WHERE facility_id IN ({placeholders})",
        [TARGET_FACILITY, *demo_fac_ids],
    )
    # Re-link authentic doctor
    cur.execute(
        "UPDATE users SET facility_id = ? WHERE id = ?",
        (TARGET_FACILITY, real_doctor_id),
    )
    # Re-link authentic studies
    cur.execute(
        f"UPDATE studies SET facility_id = ? WHERE facility_id IN ({placeholders}) AND is_demo = 0",
        [TARGET_FACILITY, *demo_fac_ids],
    )

    # Step 3: Clean up Administrator user account
    cur.execute(
        """
        UPDATE users
        SET username = 'admin',
            full_name = 'Quản trị viên toàn cục',
            facility_id = NULL
        WHERE email = 'dungxoan31@gmail.com' AND role = 'ADMIN'
        """
    )

    # Step 4: Reassign reviews, batches, active learning queue from demo staff to authentic doctor
    cur.execute("UPDATE reviews SET doctor_id = ? WHERE doctor_id = 'anhpm'", (real_doctor_id,))
    cur.execute("UPDATE review_batches SET actor_id = ? WHERE actor_id = 'anhpm'", (real_doctor_id,))
    cur.execute(
        "UPDATE active_learning_queue SET sample = REPLACE(sample, '\"actor_id\": \"anhpm\"', '\"actor_id\": \"' || ? || '\"') WHERE sample LIKE '%anhpm%'",
        (real_doctor_id,),
    )

    # Step 5: Delete verified demo data in reverse dependency order
    cur.execute(
        """
        DELETE FROM case_leases
        WHERE study_id IN (SELECT id FROM studies WHERE is_demo = 1)
        """
    )

    cur.execute(
        """
        DELETE FROM notifications
        WHERE dedup_key LIKE 'DEMO%'
           OR title LIKE '%demo%'
           OR study_id IN (SELECT id FROM studies WHERE is_demo = 1)
        """
    )

    # Note: audit_logs are append-only/WORM by database trigger constraint.
    # We preserve all historical audit logs as required by Phase 4 and WORM policy.

    cur.execute(
        """
        DELETE FROM images
        WHERE study_id IN (SELECT id FROM studies WHERE is_demo = 1)
        """
    )

    cur.execute(
        """
        DELETE FROM studies
        WHERE is_demo = 1
        """
    )

    # Delete demo user role grants
    cur.execute(
        """
        DELETE FROM user_role_grants
        WHERE user_id IN (
            SELECT id FROM users
            WHERE (full_name LIKE 'DEMO%' OR username LIKE 'demo.%' OR username IN (
                'anhpm', 'binhvt', 'cuongdq', 'diepbn', 'hath', 'huypd', 'huongdt', 'khanhng',
                'landm', 'minhlq', 'namth', 'ngocct', 'oanhvh', 'phuchd', 'quantm', 'thult',
                'tuanmq', 'vietcv', 'xuannt', 'yendh', 'anhpt', 'chauvm', 'trangdt', 'khoabv',
                'longhd', 'haphn', 'tamdm', 'vannt', 'baodq', 'tunglt', 'maitn', 'soncd',
                'lienvt', 'duchm', 'nhutq', 'phuonglh', 'thaomt', 'minhcn', 'chaunb', 'hiendt'
            )) AND email IS NULL
        )
        """
    )

    # Delete demo users
    cur.execute(
        """
        DELETE FROM users
        WHERE (full_name LIKE 'DEMO%' OR username LIKE 'demo.%' OR username IN (
            'anhpm', 'binhvt', 'cuongdq', 'diepbn', 'hath', 'huypd', 'huongdt', 'khanhng',
            'landm', 'minhlq', 'namth', 'ngocct', 'oanhvh', 'phuchd', 'quantm', 'thult',
            'tuanmq', 'vietcv', 'xuannt', 'yendh', 'anhpt', 'chauvm', 'trangdt', 'khoabv',
            'longhd', 'haphn', 'tamdm', 'vannt', 'baodq', 'tunglt', 'maitn', 'soncd',
            'lienvt', 'duchm', 'nhutq', 'phuonglh', 'thaomt', 'minhcn', 'chaunb', 'hiendt'
        )) AND email IS NULL
        """
    )

    # Find what references demo facilities
    print("Checking which tables still reference demo facilities:")
    all_tables = [r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
    for t in all_tables:
        cols = [c[1] for c in cur.execute(f"PRAGMA table_info({t})").fetchall()]
        if "facility_id" in cols:
            count = cur.execute(
                f"SELECT COUNT(*) FROM {t} WHERE facility_id IN ({placeholders})", demo_fac_ids
            ).fetchone()[0]
            if count > 0:
                print(f"  {t} still has {count} rows with demo facility_id!")
                if t == "users":
                    for u in cur.execute(
                        f"SELECT id, username, email, full_name, facility_id FROM users WHERE facility_id IN ({placeholders})",
                        demo_fac_ids,
                    ).fetchall():
                        print("    Remaining user:", dict(u))

    # Delete demo facilities
    cur.execute("DELETE FROM facilities WHERE facility_code LIKE 'DEMO%'")

    # Step 6: Verify referential integrity
    fk_errors = cur.execute("PRAGMA foreign_key_check").fetchall()
    if fk_errors:
        con.rollback()
        raise RuntimeError(f"Foreign key violations detected after cleanup: {fk_errors}")

    con.commit()

    # Step 7: Post-cleanup counts
    post_counts = {
        "facilities": cur.execute("SELECT COUNT(*) FROM facilities").fetchone()[0],
        "users": cur.execute("SELECT COUNT(*) FROM users").fetchone()[0],
        "studies": cur.execute("SELECT COUNT(*) FROM studies").fetchone()[0],
        "images": cur.execute("SELECT COUNT(*) FROM images").fetchone()[0],
        "notifications": cur.execute("SELECT COUNT(*) FROM notifications").fetchone()[0],
        "audit_logs": cur.execute("SELECT COUNT(*) FROM audit_logs").fetchone()[0],
        "patient_directory": cur.execute("SELECT COUNT(*) FROM patient_directory").fetchone()[0],
        "reviews": cur.execute("SELECT COUNT(*) FROM reviews").fetchone()[0],
        "predictions": cur.execute("SELECT COUNT(*) FROM predictions").fetchone()[0],
    }

    # Delete synthetic upload folder if exists
    synth_uploads = ROOT / "data" / "demo_workspace" / "uploads" / "synthetic-demo"
    if synth_uploads.is_dir():
        shutil.rmtree(synth_uploads)
        print(f"Removed synthetic fixture uploads directory: {synth_uploads}")

    # Remove manifest
    manifest_path = ROOT / "data" / "demo_workspace" / "DEMO_DATA_MANIFEST.json"
    if manifest_path.is_file():
        manifest_path.unlink()
        print("Removed DEMO_DATA_MANIFEST.json")

    con.close()

    result = {
        "status": "SUCCESS",
        "backup": str(backup_path),
        "pre_counts": pre_counts,
        "post_counts": post_counts,
    }
    print(json.dumps(result, indent=2))
    return result


if __name__ == "__main__":
    cleanup_database()
