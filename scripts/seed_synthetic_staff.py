"""
CLI Command for Seeding Synthetic Vietnamese Hospital Staff Accounts.

Usage:
    python scripts/seed_synthetic_staff.py --count 5000 --seed 42
    python scripts/seed_synthetic_staff.py --clean
    python scripts/seed_synthetic_staff.py --verify

Supported counts:
    100 (smoke), 500 (basic UI), 1000 (functional), 5000 (default), 10000 (large), 50000 (stress)
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

# Add project root to sys.path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

# Load .env.local if present
env_local = ROOT / ".env.local"
if env_local.is_file():
    for line in env_local.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip())

# Determine database path from args or environment BEFORE database engine is initialized
target_db = None
for i, arg in enumerate(sys.argv):
    if arg in ("--db", "--db-path") and i + 1 < len(sys.argv):
        target_db = sys.argv[i + 1]
    elif arg.startswith("--db=") or arg.startswith("--db-path="):
        target_db = arg.split("=", 1)[1]

if not target_db:
    env_db = os.environ.get("APP_DB_PATH")
    if env_db and os.path.isfile(env_db):
        target_db = env_db
    else:
        target_db = str(ROOT / "data" / "demo_workspace" / "ovarian_ai.db")
        if not Path(target_db).is_file():
            raise SystemExit(f"Operational database is missing at {target_db}; refusing to fall back to another DB.")

target_db_path = Path(target_db).resolve()
os.environ["APP_DB_PATH"] = str(target_db_path)
os.environ["DATABASE_URL"] = f"sqlite:///{target_db_path.as_posix()}"
if "demo_workspace" in str(target_db_path):
    os.environ["APP_DATA_DIR"] = str(target_db_path.parent)

# Identify admin email from target database
try:
    import sqlite3

    if target_db_path.exists():
        with sqlite3.connect(str(target_db_path)) as conn:
            u_cols = {r[1] for r in conn.execute("PRAGMA table_info(users)")}
            u_pk = "user_id" if "user_id" in u_cols else "id"
            row = conn.execute(
                f"SELECT u.email FROM users u JOIN user_role_grants g ON g.user_id = u.{u_pk} "
                "WHERE g.role = 'ADMIN' LIMIT 1"
            ).fetchone()
            if row and row[0]:
                os.environ["APP_ADMIN_EMAIL"] = str(row[0]).strip().lower()
except Exception:
    pass

if not os.environ.get("APP_ADMIN_EMAIL"):
    os.environ["APP_ADMIN_EMAIL"] = "admin@vinmec.com"

from backend.db.database import SessionLocal, init_db
from backend.services.synthetic_staff import SyntheticStaffSeeder


def main():
    parser = argparse.ArgumentParser(description="Seed or clean synthetic Vietnamese hospital staff accounts.")
    parser.add_argument(
        "--count",
        type=int,
        default=5000,
        help="Number of synthetic staff records to generate (default: 5000)",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=42,
        help="Random seed for deterministic generation (default: 42)",
    )
    parser.add_argument(
        "--db-path",
        "--db",
        type=str,
        default=None,
        help="Path to target database (default: active workspace db or ovarian_ai.db)",
    )
    parser.add_argument(
        "--per-facility",
        type=int,
        default=None,
        help="Generate exact number of records per active facility (e.g. 10 per site)",
    )
    parser.add_argument(
        "--clean",
        action="store_true",
        help="Purge ONLY synthetic records without modifying authentic clinical accounts",
    )
    parser.add_argument(
        "--verify",
        action="store_true",
        help="Verify database integrity and summary counts without modifying data",
    )
    args = parser.parse_args()

    print(f"[Database Target] Using database: {target_db_path}")

    # Safety check: fail-safe if in production without explicit override
    env = os.environ.get("APP_ENV", "development").lower()
    if env in ("prod", "production") and not os.environ.get("ALLOW_SYNTHETIC_IN_PROD"):
        print("[FATAL] Refusing to seed synthetic data in production environment.", file=sys.stderr)
        sys.exit(1)

    # Initialize DB schema and admin if needed
    try:
        init_db()
    except Exception as exc:
        print(f"[Warning] init_db note: {exc}")

    with SessionLocal() as db:
        seeder = SyntheticStaffSeeder(db, seed=args.seed)

        if args.clean:
            print("[Seeder] Purging synthetic staff records...")
            deleted = seeder.purge_synthetic_records()
            print(f"[Seeder] Successfully removed {deleted} synthetic records. Authentic data untouched.")
            return

        if args.verify:
            existing_count = seeder.get_existing_synthetic_count()
            authentic = seeder.get_existing_authentic_accounts()
            print(f"[Seeder Verify] Synthetic staff count in DB: {existing_count}")
            print(f"[Seeder Verify] Authentic accounts preserved: {len(authentic)}")
            for acc in authentic:
                print(f"  - {acc['id']} ({acc['email']}) [role: {acc['role']}]")
            return

        if args.per_facility is not None:
            print(f"[Seeder] Seeding {args.per_facility} synthetic staff per active facility (seed={args.seed})...")
            summary = seeder.seed(per_facility=args.per_facility)
        else:
            print(f"[Seeder] Seeding {args.count} synthetic Vietnamese hospital staff accounts (seed={args.seed})...")
            summary = seeder.seed(count=args.count)

        print("\n" + "=" * 60)
        print("SYNTHETIC STAFF SEEDING COMPLETED")
        print("=" * 60)
        print(f"Total synthetic staff generated: {summary.total_generated:,}")
        print(f"Existing authentic accounts preserved: {summary.existing_preserved}")
        print(f"Email uniqueness verified: {summary.email_uniqueness_verified}")
        print(f"Execution duration: {summary.execution_duration_sec:.2f} seconds")
        print("\nStaff Roles Distribution (Canonical RBAC):")
        for role, cnt in summary.role_distribution.items():
            print(f"  - {role}: {cnt:,} ({cnt / summary.total_generated * 100:.1f}%)")
        print("\nAccount Status Distribution:")
        for status, cnt in summary.status_distribution.items():
            print(f"  - {status}: {cnt:,} ({cnt / summary.total_generated * 100:.1f}%)")
        print("\nDepartment Distribution (Top 5):")
        sorted_depts = sorted(summary.department_distribution.items(), key=lambda x: x[1], reverse=True)
        for dept, cnt in sorted_depts[:5]:
            print(f"  - {dept}: {cnt:,} ({cnt / summary.total_generated * 100:.1f}%)")
        print("\nFacility Distribution (Top 3):")
        sorted_facs = sorted(summary.facility_distribution.items(), key=lambda x: x[1], reverse=True)
        for fac_id, cnt in sorted_facs[:3]:
            print(f"  - {fac_id}: {cnt:,} ({cnt / summary.total_generated * 100:.1f}%)")
        print("=" * 60)


if __name__ == "__main__":
    main()
