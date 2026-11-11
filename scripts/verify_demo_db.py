import sqlite3
import sys

db_path = sys.argv[1] if len(sys.argv) > 1 else "data/demo_workspace/ovarian_ai.db"
conn = sqlite3.connect(db_path)
cursor = conn.cursor()

print("=== PRAGMA table_info(correction_requests) ===")
for col in cursor.execute("PRAGMA table_info(correction_requests);").fetchall():
    print(col)

print("\n=== COUNT correction_requests ===")
print("Total correction_requests:", cursor.execute("SELECT COUNT(*) FROM correction_requests;").fetchone()[0])

print("\n=== MAIN TABLES ROW COUNTS ===")
for tbl in ["studies", "images", "predictions", "reviews", "users", "audit_logs"]:
    cnt = cursor.execute(f"SELECT COUNT(*) FROM {tbl};").fetchone()[0]
    print(f"{tbl}: {cnt}")

print("\n=== PRAGMA foreign_key_check ===")
fk_issues = cursor.execute("PRAGMA foreign_key_check;").fetchall()
print("Foreign key check (empty is good):", fk_issues)

print("\n=== PRAGMA integrity_check ===")
print("Integrity check:", cursor.execute("PRAGMA integrity_check;").fetchall())

print("\n=== Check consumed_password_reset_tokens ===")
consumed_exists = bool(
    cursor.execute("SELECT 1 FROM sqlite_master WHERE name='consumed_password_reset_tokens'").fetchone()
)
print("consumed_password_reset_tokens exists:", consumed_exists)

conn.close()
