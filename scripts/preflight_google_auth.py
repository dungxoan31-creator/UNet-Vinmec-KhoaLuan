"""Read-only inventory before switching an installation to Google-only login."""

from __future__ import annotations

import argparse
import json
import os
import sys

from google_auth_cutover import (
    EMAIL_QUAN_TRI_VIEN_MAC_DINH,
    configured_admin_email,
    tao_engine_co_so_du_lieu,
    bao_cao_preflight,
)
from sqlalchemy.exc import SQLAlchemyError


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", help="Database path or SQLAlchemy URL; defaults to DATABASE_URL/APP_DB_PATH")
    parser.add_argument(
        "--admin-email",
        default=os.environ.get("APP_ADMIN_EMAIL", EMAIL_QUAN_TRI_VIEN_MAC_DINH),
        help="The single configured global admin email",
    )
    args = parser.parse_args()

    engine = None
    try:
        admin_email = configured_admin_email(args.admin_email)
        engine = tao_engine_co_so_du_lieu(args.db, read_only=True)
        with engine.connect() as connection:
            if connection.dialect.name == "sqlite":
                connection.exec_driver_sql("PRAGMA query_only=ON")
            report = bao_cao_preflight(connection, admin_email)
            connection.rollback()
    except (ValueError, SQLAlchemyError, OSError):
        print(
            json.dumps(
                {
                    "status": "BLOCKED",
                    "admin_email_masked": "(invalid)",
                    "users_checked": 0,
                    "active_users_checked": 0,
                    "issues": [
                        {
                            "code": "preflight_unavailable",
                            "severity": "error",
                            "message": "Could not read the configured database or admin setting.",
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
    return 0 if report["status"] == "READY" else 1


if __name__ == "__main__":
    sys.exit(main())
