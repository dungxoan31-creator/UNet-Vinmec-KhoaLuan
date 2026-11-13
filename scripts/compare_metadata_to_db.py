import os
import sqlite3
import sys

# Ensure backend can be imported
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("APP_ADMIN_EMAIL", "admin@vinmec.com")
os.environ.setdefault("APP_JWT_SECRET", "production-ready-jwt-secret-key-32-chars-minimum")
os.environ.setdefault("APP_PATIENT_PID_HMAC_SECRET", "production-ready-hmac-secret-key-32-chars-min")

from backend.db.database import Base


def so_sanh_db_voi_du_lieu_mo_ta(duong_dan_db: str):
    print(f"Comparing Base.metadata to SQLite DB: {duong_dan_db}")
    conn = sqlite3.connect(duong_dan_db)
    cur = conn.cursor()

    # Get DB tables (excluding sqlite internal tables)
    cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%';")
    db_tables = {r[0] for r in cur.fetchall()}
    meta_tables = set(Base.metadata.tables.keys())

    print(f"\nMetadata table count: {len(meta_tables)}")
    print(f"Database table count: {len(db_tables)}")

    table_diff_missing_in_db = meta_tables - db_tables
    table_diff_extra_in_db = db_tables - meta_tables

    print(f"Tables missing in DB: {table_diff_missing_in_db}")
    print(f"Extra tables in DB: {table_diff_extra_in_db}")

    column_discrepancies = []

    print("\n| STT | Bảng (Table) | Cột Metadata | Cột DB Thật | Khớp số cột? | Trạng thái |")
    print("| :---: | :--- | :---: | :---: | :---: | :---: |")

    for idx, table_name in enumerate(sorted(meta_tables), 1):
        meta_table = Base.metadata.tables[table_name]
        meta_cols = {c.name for c in meta_table.columns}

        if table_name in db_tables:
            cur.execute(f"PRAGMA table_info({table_name});")
            db_cols = {r[1] for r in cur.fetchall()}

            missing = meta_cols - db_cols
            extra = db_cols - meta_cols

            status = "KHỚP 100%"
            if missing or extra:
                status = f"LỆCH: thiếu {missing}, thừa {extra}"
                column_discrepancies.append((table_name, missing, extra))

            is_match = "ĐÚNG" if len(meta_cols) == len(db_cols) and not missing and not extra else "SAI"
            print(f"| {idx} | `{table_name}` | {len(meta_cols)} | {len(db_cols)} | {is_match} | {status} |")
        else:
            print(f"| {idx} | `{table_name}` | {len(meta_cols)} | 0 | SAI | THIẾU BẢNG |")
            column_discrepancies.append((table_name, "Table missing in DB", None))

    conn.close()
    print(f"\nTổng số bảng kiểm tra: {len(meta_tables)}")
    print(f"Số bảng khớp hoàn toàn: {len(meta_tables) - len(column_discrepancies)} / {len(meta_tables)}")
    print(f"Số chênh lệch: {len(column_discrepancies)}")
    return len(column_discrepancies) == 0 and len(meta_tables) == len(db_tables)


if __name__ == "__main__":
    target = sys.argv[1] if len(sys.argv) > 1 else "data/demo_workspace/ovarian_ai.db"
    success = so_sanh_db_voi_du_lieu_mo_ta(target)
    sys.exit(0 if success else 1)
