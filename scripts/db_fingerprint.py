"""Database fingerprint utility for verifying SQLite schema and data integrity."""

import argparse
import hashlib
import json
import os
import sqlite3
import sys


def compute_table_hash(conn: sqlite3.Connection, table_name: str, pk_cols: list[str]) -> str:
    order_clause = ", ".join(f'"{col}"' for col in pk_cols) if pk_cols else "rowid"
    hasher = hashlib.sha256()
    cursor = conn.cursor()
    cursor.execute(f'SELECT * FROM "{table_name}" ORDER BY {order_clause}')
    for row in cursor:
        row_str = "|".join("" if v is None else str(v) for v in row) + "\n"
        hasher.update(row_str.encode("utf-8"))
    return hasher.hexdigest()


def get_fingerprint(db_path: str) -> dict:
    abs_path = os.path.abspath(db_path).replace("\\", "/")
    uri = f"file:{abs_path}?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()

    # Integrity and FK checks
    cur.execute("PRAGMA integrity_check")
    integrity = [r[0] for r in cur.fetchall()]

    cur.execute("PRAGMA foreign_key_check")
    fk_violations = [dict(r) for r in cur.fetchall()]

    # Master entities
    cur.execute(
        "SELECT type, name, tbl_name, sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%' ORDER BY type, name"
    )
    master_rows = cur.fetchall()

    tables = {}
    views = {}
    triggers = {}
    indexes = {}

    for row in master_rows:
        entity_type = row["type"]
        entity_name = row["name"]
        sql = row["sql"]

        if entity_type == "table":
            # Inspect table info
            cur.execute(f'PRAGMA table_info("{entity_name}")')
            col_info = cur.fetchall()
            cols = [c["name"] for c in col_info]
            pk_cols = [c["name"] for c in sorted([c for c in col_info if c["pk"] > 0], key=lambda x: x["pk"])]

            cur.execute(f'SELECT COUNT(*) FROM "{entity_name}"')
            row_count = cur.fetchone()[0]

            tbl_hash = compute_table_hash(conn, entity_name, pk_cols)

            tables[entity_name] = {
                "columns": cols,
                "primary_key": pk_cols,
                "row_count": row_count,
                "sha256": tbl_hash,
                "sql": sql,
            }
        elif entity_type == "view":
            views[entity_name] = {"sql": sql}
        elif entity_type == "trigger":
            triggers[entity_name] = {"table": row["tbl_name"], "sql": sql}
        elif entity_type == "index":
            indexes[entity_name] = {"table": row["tbl_name"], "sql": sql}

    conn.close()

    return {
        "db_path": abs_path,
        "integrity_check": integrity,
        "foreign_key_check": fk_violations,
        "summary": {
            "table_count": len(tables),
            "view_count": len(views),
            "trigger_count": len(triggers),
            "index_count": len(indexes),
            "total_rows": sum(t["row_count"] for t in tables.values()),
        },
        "tables": tables,
        "views": views,
        "triggers": triggers,
        "indexes": indexes,
    }


def main():
    parser = argparse.ArgumentParser(description="Generate SQLite database fingerprint")
    parser.add_argument("--db", required=True, help="Path to SQLite database")
    parser.add_argument("--output", help="Optional output JSON path")
    args = parser.parse_args()

    fp = get_fingerprint(args.db)
    fp_json = json.dumps(fp, indent=2, ensure_ascii=False)

    if args.output:
        os.makedirs(os.path.dirname(os.path.abspath(args.output)), exist_ok=True)
        with open(args.output, "w", encoding="utf-8") as f:
            f.write(fp_json)
        print(f"Fingerprint written to {args.output}")
    else:
        print(fp_json)


if __name__ == "__main__":
    main()
