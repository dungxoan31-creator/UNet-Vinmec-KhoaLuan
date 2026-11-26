"""Generate and verify the canonical direct Vietnamese SQLite schema."""

from __future__ import annotations

import re
import sqlite3
import sys
from pathlib import Path

from sqlalchemy.dialects.sqlite import dialect
from sqlalchemy.schema import CreateIndex, CreateTable

ROOT = Path(__file__).resolve().parents[1]
SQL_FILE = ROOT / "backend" / "db" / "schema_tieng_viet.sql"


def tao_sql() -> str:
    sys.path.insert(0, str(ROOT))
    from backend.db import clinical_hardening
    from backend.db.database import Base
    from backend.db.schema_normalization import TEN_INDEX_GIOI_HAN_XAC_THUC, TRIGGER_TIENG_VIET

    metadata = clinical_hardening.sqlite_metadata(Base.metadata)
    parts = [
        "PRAGMA foreign_keys = ON;",
        "",
        "-- Lược đồ SQLite vật lý chuẩn; không dùng VIEW hoặc bí danh để thay tên cột.",
    ]
    for table in metadata.sorted_tables:
        parts.append(str(CreateTable(table).compile(dialect=dialect())).strip() + ";")
        parts.append("")
    parts.extend(
        [
            "CREATE TABLE gioi_han_xac_thuc (",
            "    khoa_dinh_danh VARCHAR(64) NOT NULL,",
            "    thoi_gian_bat_dau_so DATETIME NOT NULL,",
            "    so_lan_thu INTEGER NOT NULL,",
            "    CONSTRAINT pk_gioi_han_xac_thuc PRIMARY KEY (khoa_dinh_danh)",
            ");",
            f"CREATE INDEX {TEN_INDEX_GIOI_HAN_XAC_THUC} "
            "ON gioi_han_xac_thuc (thoi_gian_bat_dau_so);",
            "",
        ]
    )
    for table in metadata.sorted_tables:
        for index in sorted(table.indexes, key=lambda item: item.name):
            parts.append(str(CreateIndex(index).compile(dialect=dialect())).strip() + ";")
    parts.append("")
    for statement in TRIGGER_TIENG_VIET:
        parts.append(statement.strip().replace("CREATE TRIGGER ", "CREATE TRIGGER IF NOT EXISTS ", 1))
        parts.append("")
    return "\n".join(parts).rstrip() + "\n"


def xac_minh_sql(noi_dung_sql: str) -> None:
    conn = sqlite3.connect(":memory:")
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(noi_dung_sql)
    tables = {
        row[0]
        for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
        )
    }
    expected_tables = {
        row[0]
        for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")
    }
    assert len(tables) == 20, f"Expected 20 physical tables, got {len(tables)}"
    for table in sorted(tables):
        columns = conn.execute(f'PRAGMA table_info("{table}")').fetchall()
        pk = tuple(row[1] for row in sorted((row for row in columns if row[5]), key=lambda row: row[5]))
        wanted = "khoa_dinh_danh" if table == "gioi_han_xac_thuc" else (
            "ca_kham_id" if table == "khoa_ca_kham" else f"{table}_id"
        )
        assert pk == (wanted,), (table, pk, wanted)
        column_names = {row[1] for row in columns}
        assert "id" not in column_names or table == "gioi_han_xac_thuc", (table, column_names)

    for table in tables:
        for row in conn.execute(f'PRAGMA foreign_key_list("{table}")'):
            target_columns = {item[1] for item in conn.execute(f'PRAGMA table_info("{row[2]}")')}
            assert row[4] in target_columns, (table, row[2], row[3], row[4])

    objects = conn.execute(
        "SELECT type, name, sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'"
    ).fetchall()
    assert not [item for item in objects if item[0] == "view"]
    for kind, name, sql in objects:
        assert re.fullmatch(r"[a-z][a-z0-9_]*", name), (kind, name)
        if kind == "table":
            constraints = re.findall(r"\bCONSTRAINT\s+[\"`]?([a-z][a-z0-9_]*)", sql or "", re.I)
            assert all(re.fullmatch(r"(?:pk|fk|uq|ck)_[a-z0-9_]+", name) for name in constraints), (name, constraints)
    assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    trigger_names = {name for kind, name, _sql in objects if kind == "trigger"}
    from backend.db.schema_normalization import TRIGGER_TIENG_VIET

    expected_triggers = {
        re.search(r"CREATE TRIGGER\s+(\w+)", statement, re.I).group(1)
        for statement in TRIGGER_TIENG_VIET
    }
    assert trigger_names == expected_triggers, (trigger_names, expected_triggers)

    signatures = []
    for table in tables:
        for _seq, name, unique, _origin, partial in conn.execute(f'PRAGMA index_list("{table}")'):
            columns = tuple(
                (row[2], row[3], (row[4] or "BINARY").upper())
                for row in conn.execute(f'PRAGMA index_xinfo("{name}")')
                if row[5]
            )
            sql = conn.execute("SELECT sql FROM sqlite_master WHERE type='index' AND name=?", (name,)).fetchone()[0]
            match = re.search(r"\bWHERE\b(.*)$", sql or "", re.I | re.S)
            where = re.sub(r"\s+", " ", match.group(1).strip()).lower() if match else ""
            signatures.append((table, bool(unique), bool(partial), columns, where, name))
    exact = [(t, u, p, c, w) for t, u, p, c, w, _ in signatures]
    assert len(exact) == len(set(exact)), "Duplicate index definitions found"
    for i, shorter in enumerate(signatures):
        table, unique, partial, columns, where, name = shorter
        if unique or partial or where or not columns:
            continue
        for other_table, other_unique, other_partial, other_columns, other_where, other_name in signatures:
            assert not (
                name != other_name
                and table == other_table
                and not other_unique
                and not other_partial
                and not other_where
                and len(columns) < len(other_columns)
                and columns == other_columns[: len(columns)]
            ), f"Redundant prefix indexes: {name}, {other_name}"
    conn.close()


def main() -> None:
    schema = tao_sql()
    xac_minh_sql(schema)
    SQL_FILE.write_text("\n".join(line.rstrip() for line in schema.splitlines()) + "\n", encoding="utf-8")
    print(f"Generated and verified canonical schema: {SQL_FILE}")


if __name__ == "__main__":
    main()
