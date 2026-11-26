"""Dry-run by default; explicitly clear legacy password hashes after cutover checks."""

from __future__ import annotations

import argparse
import json
import os
import sys

from google_auth_cutover import (
    EMAIL_QUAN_TRI_VIEN_MAC_DINH,
    bao_cao_preflight,
    configured_admin_email,
    retire_hashes,
    tao_engine_co_so_du_lieu,
)
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", help="Database path or SQLAlchemy URL; defaults to DATABASE_URL/APP_DB_PATH")
    parser.add_argument(
        "--admin-email",
        default=os.environ.get("APP_ADMIN_EMAIL", EMAIL_QUAN_TRI_VIEN_MAC_DINH),
        help="The single configured global admin email",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Clear password hashes for active accounts only after all blocking checks pass",
    )
    args = parser.parse_args()
    mode = "apply" if args.apply else "dry_run"

    engine = None
    try:
        admin_email = configured_admin_email(args.admin_email)
        engine = tao_engine_co_so_du_lieu(args.db, read_only=not args.apply)
        with engine.connect() as connection:
            if connection.dialect.name == "sqlite":
                if args.apply:
                    connection.exec_driver_sql("BEGIN IMMEDIATE")
                else:
                    connection.exec_driver_sql("PRAGMA query_only=ON")
            elif args.apply:
                connection.begin()
                connection.execute(text("SELECT pg_advisory_xact_lock(731904261)"))

            report = bao_cao_preflight(connection, admin_email)
            errors = [issue for issue in report["issues"] if issue["severity"] == "error"]
            candidates = 0
            if not errors:
                candidates = connection.execute(
                    text(
                        "SELECT COUNT(*) FROM nguoi_dung WHERE kich_hoat = :active "
                        "AND password_hash IS NOT NULL AND email_da_xac_thuc = :verified "
                        "AND dinh_danh_google_subject IS NOT NULL AND email IS NOT NULL"
                    ),
                    {"active": True, "verified": True},
                ).scalar_one()
            report.update(
                {
                    "mode": mode,
                    "hashes_to_retire": int(candidates) if not errors else 0,
                    "hashes_cleared": 0,
                }
            )

            if errors:
                connection.rollback()
                report["status"] = "BLOCKED"
            elif args.apply:
                report["hashes_cleared"] = retire_hashes(connection)
                connection.commit()
                report["status"] = "COMPLETE"
            else:
                connection.rollback()
    except (ValueError, SQLAlchemyError, OSError):
        print(
            json.dumps(
                {
                    "status": "BLOCKED",
                    "mode": mode,
                    "hashes_to_retire": 0,
                    "hashes_cleared": 0,
                    "issues": [
                        {
                            "code": "retirement_unavailable",
                            "severity": "error",
                            "message": "Could not safely read or update the configured database.",
                        }
                    ],
                },
                ensure_ascii=False,
            )
        )
        return 1
    finally:
        if engine is not None:
            engine.dispose()

    print(json.dumps(report, ensure_ascii=False, sort_keys=True))
    return 1 if report["status"] == "BLOCKED" else 0


if __name__ == "__main__":
    sys.exit(main())
