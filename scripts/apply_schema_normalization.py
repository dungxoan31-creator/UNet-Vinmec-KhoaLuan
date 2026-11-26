"""Apply an offline SQLite schema migration with a consistent, verified rollback copy.

Usage (stop scripts/serve.py and every other writer first):

    .venv/Scripts/python.exe scripts/apply_schema_normalization.py --db data/demo_workspace/ovarian_ai.db
    .venv/Scripts/python.exe scripts/apply_schema_normalization.py --db <path> --rollback --restore-from <backup path>

Before changing anything the script takes a consistent copy with the SQLite Backup API into
``<db dir>/backups/schema_normalization_<UTC timestamp>/`` and verifies it. The migration runs
in one transaction; any failed precondition or check leaves the database untouched.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import sqlite3
import subprocess
import sys
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _summary(conn: sqlite3.Connection) -> dict:
    count = lambda kind: conn.execute(  # noqa: E731
        "SELECT COUNT(*) FROM sqlite_master WHERE type = ? AND name NOT LIKE 'sqlite_%'", (kind,)
    ).fetchone()[0]
    tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
    return {
        "tables": len(tables),
        "columns": sum(len(conn.execute(f'PRAGMA table_info("{t}")').fetchall()) for t in tables),
        "views": count("view"),
        "indexes_explicit": conn.execute(
            "SELECT COUNT(*) FROM sqlite_master WHERE type='index' AND sql IS NOT NULL"
        ).fetchone()[0],
        "indexes_total": conn.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='index'").fetchone()[0],
        "triggers": count("trigger"),
        "rows": {t: conn.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0] for t in sorted(tables)},
        "integrity_check": conn.execute("PRAGMA integrity_check").fetchone()[0],
        "foreign_key_violations": len(conn.execute("PRAGMA foreign_key_check").fetchall()),
    }


def _backup(db_path: Path) -> Path:
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S.%fZ")
    target_dir = db_path.parent / "backups" / f"schema_normalization_{stamp}"
    target_dir.mkdir(mode=0o700, parents=True, exist_ok=False)
    if os.name == "nt":
        # Python 3.12 ignores the directory mode on Windows. Set the ACL before writing patient data.
        identity = subprocess.check_output(["whoami", "/user", "/fo", "csv", "/nh"], text=True)
        sid = next(csv.reader(identity.splitlines()))[1]
        subprocess.run(
            ["icacls", str(target_dir), "/inheritance:r", "/grant:r", f"*{sid}:(OI)(CI)F"],
            check=True,
            stdout=subprocess.DEVNULL,
        )
    target = target_dir / db_path.name
    source = sqlite3.connect(f"{db_path.resolve().as_uri()}?mode=ro", uri=True)
    destination = sqlite3.connect(target)
    try:
        source.backup(destination)
    finally:
        destination.close()
        source.close()
    check = sqlite3.connect(target)
    try:
        if check.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise SystemExit(f"Backup at {target} failed integrity_check; nothing was changed.")
    finally:
        check.close()
    with target.open("rb") as file:
        digest = hashlib.file_digest(file, "sha256").hexdigest()
    (target_dir / "MANIFEST.json").write_text(
        json.dumps({"source": str(db_path.resolve()), "sha256": digest, "created_utc": stamp}, indent=2),
        encoding="utf-8",
    )
    return target


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--db", required=True, type=Path)
    parser.add_argument("--rollback", action="store_true", help="restore the pre-normalization snapshot")
    parser.add_argument("--restore-from", type=Path, help="verified pre-migration SQLite backup")
    parser.add_argument("--clinical-hardening", action="store_true", help="select the canonical SQLite integrity migration")
    parser.add_argument("--prune", action="store_true", help="apply the 2026-11-25 schema pruning migration")
    parser.add_argument(
        "--canonical-naming",
        action="store_true",
        help="apply the 2026-11-26 canonical primary/foreign key and naming migration",
    )
    parser.add_argument(
        "--viet-hoa",
        action="store_true",
        help="apply the 2026-11-26 direct physical Vietnamese schema migration",
    )
    parser.add_argument("--preflight", action="store_true", help="report blockers with a read-only connection")
    args = parser.parse_args()
    if args.rollback != (args.restore_from is not None):
        parser.error("--rollback requires --restore-from and vice versa")
    if args.preflight and (not args.clinical_hardening or args.rollback):
        parser.error("--preflight requires --clinical-hardening and cannot be combined with --rollback")
    selected_modes = sum(bool(flag) for flag in (args.prune, args.canonical_naming, args.viet_hoa, args.clinical_hardening or args.preflight))
    if selected_modes > 1:
        parser.error("Choose at most one migration mode: --prune, --canonical-naming, --viet-hoa, or --clinical-hardening/--preflight")
    db_path = args.db if args.db.is_absolute() else (ROOT / args.db)
    if not db_path.is_file():
        raise SystemExit(f"Database not found: {db_path}")

    os.environ.pop("DATABASE_URL", None)
    os.environ["APP_DB_PATH"] = str(db_path)  # the ORM module must never point at another database
    sys.path.insert(0, str(ROOT))
    from backend.db import clinical_hardening as hardening
    from backend.db import schema_normalization as migration

    if args.preflight:
        with closing(sqlite3.connect(db_path.resolve().as_uri() + "?mode=ro", uri=True)) as source:
            source.execute("PRAGMA query_only = ON")
            source.execute("BEGIN")
            before = _summary(source)
            failures = hardening.preflight(source)
        print(json.dumps({"schema": before, "blockers": failures}, indent=2, sort_keys=True))
        return 1 if failures or before["integrity_check"] != "ok" or before["foreign_key_violations"] else 0

    if args.prune:
        needs_upgrade, upgrade, migration_id = migration.can_pruning, migration.ap_dung_pruning, migration.MA_PRUNING
    elif args.canonical_naming:
        needs_upgrade, upgrade, migration_id = (
            migration.can_chuan_hoa_ten_khoa_chinh,
            migration.ap_dung_chuan_hoa_ten_khoa_chinh,
            migration.MA_CHUAN_HOA_KHOA_CHINH_20261126,
        )
    elif args.viet_hoa:
        needs_upgrade, upgrade, migration_id = (
            migration.can_viet_hoa_toan_dien,
            migration.ap_dung_viet_hoa_toan_dien,
            migration.MA_VIET_HOA_20261126,
        )
    elif args.clinical_hardening:
        needs_upgrade, upgrade, migration_id = lambda conn: not hardening.applied(conn), hardening.apply, hardening.MIGRATION
    else:
        needs_upgrade, upgrade, migration_id = migration.can_chuan_hoa, migration.ap_dung_chuan_hoa, migration.MA_MIGRATION

    conn = sqlite3.connect(db_path, isolation_level=None, timeout=1)
    try:
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("ROLLBACK")
        except sqlite3.OperationalError as exc:
            raise SystemExit(f"Another process holds a write lock ({exc}); stop the server first.") from exc
        before = _summary(conn)
        if before["integrity_check"] != "ok" or before["foreign_key_violations"]:
            raise SystemExit("The database fails integrity or foreign-key checks; refusing to migrate.")
        if not args.rollback and not needs_upgrade(conn):
            print("Already normalized; nothing to do.")
            return 0
        backup = _backup(db_path)
        print(f"Backup: {backup}")
        if args.rollback:
            restore_from = args.restore_from.resolve()
            if not restore_from.is_file() or restore_from == db_path.resolve():
                parser.error("--restore-from must point to a separate pre-migration backup file")
            original = sqlite3.connect(restore_from.as_uri() + "?mode=ro", uri=True)
            try:
                if original.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                    raise SystemExit("The rollback snapshot fails integrity_check; refusing to restore it.")
                if original.execute("PRAGMA foreign_key_check").fetchall():
                    raise SystemExit("The rollback snapshot fails foreign_key_check; refusing to restore it.")
                expected = _summary(original)
                original.backup(conn)
                restored = _summary(conn)
                if restored != expected:
                    raise SystemExit("The restored database does not match the rollback snapshot.")
            finally:
                original.close()
        else:
            with closing(sqlite3.connect(backup.resolve().as_uri() + "?mode=ro", uri=True)) as original:
                expected = migration._fingerprint(original)
            upgrade(conn, expected_fingerprint=expected)
        after = _summary(conn)
        dangling = sorted(migration.dangling_foreign_keys(conn))
    finally:
        conn.close()
    for key in ("tables", "columns", "views", "indexes_explicit", "indexes_total", "triggers"):
        print(f"{key:18} {before[key]:>6} -> {after[key]:>6}")
    changed = {t: (before["rows"].get(t), after["rows"].get(t)) for t in before["rows"] | after["rows"]
               if before["rows"].get(t) != after["rows"].get(t)}
    print("row-count changes:", changed or "none")
    print("integrity_check:", after["integrity_check"], "| foreign key violations:", after["foreign_key_violations"])
    print("dangling foreign key targets:", dangling or "none")
    if args.canonical_naming and not args.rollback:
        unexpected_changes = {
            table: counts for table, counts in changed.items()
            if table not in migration.RATE_LIMIT_TABLES_RETIRED or counts[1] is not None
        }
        if unexpected_changes:
            raise SystemExit(f"Canonical naming migration changed row counts: {unexpected_changes}")
        with closing(sqlite3.connect(db_path.resolve().as_uri() + "?mode=ro", uri=True)) as check:
            if migration.can_chuan_hoa_ten_khoa_chinh(check):
                raise SystemExit("Canonical naming migration left old physical names or objects in the schema")
        from backend.db.database import engine

        with engine.connect() as operational_connection:
            if operational_connection.exec_driver_sql("PRAGMA foreign_keys").scalar_one() != 1:
                raise SystemExit("The application SQLite connection did not enable PRAGMA foreign_keys")
    return 0 if after["integrity_check"] == "ok" and not after["foreign_key_violations"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
