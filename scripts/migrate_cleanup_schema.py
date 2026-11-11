"""
Migration script for Schema Cleanup (28 -> 27 tables, drop technician_id from correction_requests).
Provides idempotent upgrade() and downgrade() for SQLite databases.
"""

import os
import shutil
import sqlite3
from datetime import datetime


def upgrade(db_path: str = "ovarian_ai.db") -> bool:
    print(f"[Migration UP] Checking {db_path}...")
    if not os.path.exists(db_path):
        print(f"[Migration UP] Database file {db_path} not found.")
        return False

    # Backup before running
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    os.makedirs("backups", exist_ok=True)
    backup_file = f"backups/db_before_migration_{timestamp}.db"
    shutil.copy2(db_path, backup_file)
    print(f"[Migration UP] Backed up to {backup_file}")

    conn = sqlite3.connect(db_path)
    cur = conn.cursor()

    try:
        # Check if correction_requests has technician_id
        cur.execute("PRAGMA table_info(correction_requests);")
        cols = {r[1] for r in cur.fetchall()}

        if "technician_id" in cols:
            # Check for non-null values
            cur.execute("SELECT COUNT(*) FROM correction_requests WHERE technician_id IS NOT NULL;")
            non_null = cur.fetchone()[0]
            if non_null > 0:
                print(
                    f"[Migration UP] Found {non_null} non-null rows in technician_id. Dropping column per operator decision (preserving all records)."
                )

            print("[Migration UP] Recreating correction_requests without technician_id...")
            cur.execute("PRAGMA foreign_keys=OFF;")
            cur.execute("BEGIN TRANSACTION;")

            cur.execute("""
                CREATE TABLE correction_requests_new (
                    id VARCHAR(36) NOT NULL PRIMARY KEY,
                    study_id VARCHAR(36) NOT NULL,
                    doctor_id VARCHAR(36) NOT NULL,
                    status VARCHAR(32) NOT NULL,
                    review_revision INTEGER NOT NULL,
                    reason TEXT,
                    draft_payload JSON,
                    created_at DATETIME,
                    updated_at DATETIME,
                    FOREIGN KEY(study_id) REFERENCES studies (id),
                    FOREIGN KEY(doctor_id) REFERENCES users (id)
                );
            """)

            cur.execute("""
                INSERT INTO correction_requests_new (id, study_id, doctor_id, status, review_revision, reason, draft_payload, created_at, updated_at)
                SELECT id, study_id, doctor_id, status, review_revision, reason, draft_payload, created_at, updated_at
                FROM correction_requests;
            """)

            cur.execute("DROP TABLE correction_requests;")
            cur.execute("ALTER TABLE correction_requests_new RENAME TO correction_requests;")
            cur.execute("CREATE INDEX IF NOT EXISTS ix_correction_requests_status ON correction_requests (status);")
            cur.execute("CREATE INDEX IF NOT EXISTS ix_correction_requests_study_id ON correction_requests (study_id);")

            cur.execute("COMMIT;")
            cur.execute("PRAGMA foreign_keys=ON;")
            print("[Migration UP] Successfully recreated correction_requests without technician_id.")
        else:
            print("[Migration UP] Column technician_id already absent from correction_requests.")

        # Drop consumed_password_reset_tokens
        cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='consumed_password_reset_tokens';")
        if cur.fetchone():
            cur.execute("DROP TABLE consumed_password_reset_tokens;")
            print("[Migration UP] Successfully dropped table consumed_password_reset_tokens.")
        else:
            print("[Migration UP] Table consumed_password_reset_tokens already absent.")

        conn.commit()
    except Exception as e:
        conn.rollback()
        print(f"[Migration UP ERROR] {e}")
        conn.close()
        return False
    finally:
        conn.close()

    print(f"[Migration UP] Completed for {db_path}.")
    return True


def downgrade(db_path: str = "ovarian_ai.db") -> bool:
    print(f"[Migration DOWN] Downgrading {db_path}...")
    if not os.path.exists(db_path):
        print(f"[Migration DOWN] Database file {db_path} not found.")
        return False

    conn = sqlite3.connect(db_path)
    cur = conn.cursor()

    try:
        cur.execute("PRAGMA foreign_keys=OFF;")
        cur.execute("BEGIN TRANSACTION;")

        # Re-add technician_id to correction_requests if missing
        cur.execute("PRAGMA table_info(correction_requests);")
        cols = {r[1] for r in cur.fetchall()}
        if "technician_id" not in cols:
            cur.execute("""
                CREATE TABLE correction_requests_old (
                    id VARCHAR(36) NOT NULL PRIMARY KEY,
                    study_id VARCHAR(36) NOT NULL,
                    doctor_id VARCHAR(36) NOT NULL,
                    technician_id VARCHAR(36),
                    status VARCHAR(32) NOT NULL,
                    review_revision INTEGER NOT NULL,
                    reason TEXT,
                    draft_payload JSON,
                    created_at DATETIME,
                    updated_at DATETIME,
                    FOREIGN KEY(study_id) REFERENCES studies (id),
                    FOREIGN KEY(doctor_id) REFERENCES users (id),
                    FOREIGN KEY(technician_id) REFERENCES users (id)
                );
            """)

            cur.execute("""
                INSERT INTO correction_requests_old (id, study_id, doctor_id, technician_id, status, review_revision, reason, draft_payload, created_at, updated_at)
                SELECT id, study_id, doctor_id, NULL, status, review_revision, reason, draft_payload, created_at, updated_at
                FROM correction_requests;
            """)

            cur.execute("DROP TABLE correction_requests;")
            cur.execute("ALTER TABLE correction_requests_old RENAME TO correction_requests;")
            cur.execute("CREATE INDEX IF NOT EXISTS ix_correction_requests_status ON correction_requests (status);")
            cur.execute("CREATE INDEX IF NOT EXISTS ix_correction_requests_study_id ON correction_requests (study_id);")
            print("[Migration DOWN] Restored technician_id column to correction_requests.")

        # Re-create consumed_password_reset_tokens if missing
        cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='consumed_password_reset_tokens';")
        if not cur.fetchone():
            cur.execute("""
                CREATE TABLE consumed_password_reset_tokens (
                    token_id VARCHAR(64) NOT NULL PRIMARY KEY,
                    username VARCHAR(50) NOT NULL,
                    consumed_at DATETIME NOT NULL
                );
            """)
            print("[Migration DOWN] Restored table consumed_password_reset_tokens.")

        cur.execute("COMMIT;")
        cur.execute("PRAGMA foreign_keys=ON;")
        conn.commit()
    except Exception as e:
        conn.rollback()
        print(f"[Migration DOWN ERROR] {e}")
        conn.close()
        return False
    finally:
        conn.close()

    print(f"[Migration DOWN] Completed for {db_path}.")
    return True


if __name__ == "__main__":
    import sys

    action = sys.argv[1] if len(sys.argv) > 1 else "up"
    target_db = sys.argv[2] if len(sys.argv) > 2 else "ovarian_ai.db"
    if action == "down":
        downgrade(target_db)
    else:
        upgrade(target_db)
