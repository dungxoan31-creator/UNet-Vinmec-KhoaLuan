import sqlite3
from datetime import UTC, datetime

import pytest
from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.db import database


def _create_legacy_users_table(path):
    with sqlite3.connect(path) as connection:
        connection.execute(
            """CREATE TABLE users (
                id VARCHAR(36) PRIMARY KEY,
                username VARCHAR(50) UNIQUE NOT NULL,
                password_hash VARCHAR(255),
                full_name VARCHAR(100) NOT NULL,
                role VARCHAR(20),
                department VARCHAR(100),
                title VARCHAR(50),
                hospital VARCHAR(100),
                avatar VARCHAR(255),
                is_active BOOLEAN,
                must_change_password BOOLEAN NOT NULL DEFAULT 0,
                token_version INTEGER,
                tokens_revoked_at DATETIME,
                created_at DATETIME
            )"""
        )
        connection.execute(
            "INSERT INTO users (id, username, full_name, role, is_active) VALUES (?, ?, ?, ?, ?)",
            ("legacy-id", "legacy-doctor", "Legacy Doctor", "DOCTOR", 1),
        )


def test_legacy_users_survive_email_migration(tmp_path):
    duong_dan = tmp_path / "legacy.db"
    _create_legacy_users_table(duong_dan)

    migrate = getattr(database, "migrate_auth_email_schema", None)
    assert callable(migrate), "database must expose the auth-email SQLite migration"
    migrate(str(duong_dan))

    with sqlite3.connect(duong_dan) as connection:
        row = connection.execute(
            "SELECT id, username, email, email_verified, is_active FROM users WHERE id = ?",
            ("legacy-id",),
        ).fetchone()
    assert row == ("legacy-id", "legacy-doctor", None, 0, 1)


def test_email_unique_index_is_case_insensitive(tmp_path):
    assert hasattr(database.UserModel, "email"), "UserModel must persist registration email"
    engine = create_engine(f"sqlite:///{tmp_path / 'email-index.db'}")
    database.Base.metadata.create_all(engine)
    with Session(engine) as session:
        session.add(
            database.UserModel(
                id="first", username="first-doctor", full_name="First", email="Doctor@Example.org"
            )
        )
        session.commit()
        session.add(
            database.UserModel(
                id="second", username="second-doctor", full_name="Second", email="second@example.org"
            )
        )
        session.commit()
        session.add(
            database.UserModel(
                id="third", username="third-doctor", full_name="Third", email="doctor@example.org"
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()
    engine.dispose()


def test_email_migration_repairs_malformed_lower_email_index_without_deleting_users(
    tmp_path,
):
    duong_dan = tmp_path / "malformed-email-index.db"
    _create_legacy_users_table(duong_dan)
    with sqlite3.connect(duong_dan) as connection:
        connection.execute("ALTER TABLE users ADD COLUMN email VARCHAR(254)")
        connection.execute(
            "UPDATE users SET email = ? WHERE id = ?",
            ("legacy@example.org", "legacy-id"),
        )
        connection.execute(
            "CREATE UNIQUE INDEX uq_users_email_lower "
            "ON users(lower('email')) WHERE email IS NOT NULL"
        )

    database.migrate_auth_email_schema(str(duong_dan))

    with sqlite3.connect(duong_dan) as connection:
        index_sql = connection.execute(
            "SELECT sql FROM sqlite_master WHERE type = 'index' AND name = ?",
            ("uq_users_email_lower",),
        ).fetchone()[0]
        danh_sach_nguoi_dung = connection.execute(
            "SELECT id, username, email FROM users ORDER BY id"
        ).fetchall()
        connection.execute(
            "INSERT INTO users (id, username, full_name, email) VALUES (?, ?, ?, ?)",
            ("second", "second-doctor", "Second", "second@example.org"),
        )
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute(
                "INSERT INTO users (id, username, full_name, email) VALUES (?, ?, ?, ?)",
                ("third", "third-doctor", "Third", "LEGACY@example.org"),
            )

    assert "lower(email)" in index_sql.lower()
    assert "lower('email')" not in index_sql.lower()
    assert danh_sach_nguoi_dung == [("legacy-id", "legacy-doctor", "legacy@example.org")]


def test_challenge_schema_stores_expiry_and_resend_state(tmp_path):
    challenge_model = getattr(database, "EmailVerificationChallengeModel", None)
    assert challenge_model is not None, "database must define persistent registration challenges"
    engine = create_engine(f"sqlite:///{tmp_path / 'challenge.db'}")
    database.Base.metadata.create_all(engine)
    now = datetime.now(UTC).replace(tzinfo=None)
    with Session(engine) as session:
        session.add(
            challenge_model(
                id="challenge-id",
                email="doctor@example.org",
                code_digest="digest",
                expires_at=now,
                attempts=2,
                resend_count=1,
                last_sent_at=now,
                created_at=now,
            )
        )
        session.commit()
        saved = session.get(challenge_model, "challenge-id")
        assert saved.email == "doctor@example.org"
        assert saved.code_digest == "digest"
        assert saved.expires_at == now
        assert (saved.attempts, saved.resend_count) == (2, 1)
        assert saved.last_sent_at == now
    engine.dispose()


def test_email_migration_rolls_back_all_changes_on_unique_index_failure(tmp_path):
    duong_dan = tmp_path / "duplicate-email.db"
    with sqlite3.connect(duong_dan) as connection:
        connection.execute(
            "CREATE TABLE users (id TEXT PRIMARY KEY, username TEXT, email VARCHAR(254))"
        )
        connection.executemany(
            "INSERT INTO users (id, username, email) VALUES (?, ?, ?)",
            [
                ("one", "doctor-one", "doctor@example.org"),
                ("two", "doctor-two", "Doctor@example.org"),
            ],
        )

    with pytest.raises(
        RuntimeError, match="Duplicate case-insensitive user emails"
    ):
        database.migrate_auth_email_schema(str(duong_dan))

    with sqlite3.connect(duong_dan) as connection:
        columns = {row[1] for row in connection.execute("PRAGMA table_info(users)")}
        indexes = {row[1] for row in connection.execute("PRAGMA index_list(users)")}
        danh_sach_nguoi_dung = connection.execute(
            "SELECT id, username, email FROM users ORDER BY id"
        ).fetchall()
    assert "email_verified" not in columns
    assert "uq_users_email_lower" not in indexes
    assert danh_sach_nguoi_dung == [
        ("one", "doctor-one", "doctor@example.org"),
        ("two", "doctor-two", "Doctor@example.org"),
    ]


class _KetQuaGia:
    def __init__(self, value=None):
        self.value = value

    def first(self):
        return (self.value,) if self.value is not None else None

    def scalar_one_or_none(self):
        return self.value


class _RecordingPostgresConnection:
    def __init__(self, sql_chi_muc=None, duplicate_email=None):
        self.index_sql = sql_chi_muc
        self.duplicate_email = duplicate_email
        self.statements = []

    def execute(self, statement, parameters=None):
        sql = str(statement)
        self.statements.append((sql, parameters))
        if "pg_get_indexdef" in sql:
            return _KetQuaGia(self.index_sql)
        if "GROUP BY lower(email)" in sql:
            return _KetQuaGia(self.duplicate_email)
        return _KetQuaGia()


def test_postgresql_auth_email_migration_adds_legacy_columns_and_unique_index():
    connection = _RecordingPostgresConnection()

    database._migrate_auth_email_schema_postgres(connection)

    statements = [sql.lower() for sql, _ in connection.statements]
    assert any("alter table users add column if not exists email varchar(254)" in sql for sql in statements)
    assert any("alter table users add column if not exists email_verified boolean" in sql for sql in statements)
    assert any("create unique index if not exists uq_users_email_lower" in sql for sql in statements)
    assert any("onusers(lower(email))whereemailisnotnull" in sql.replace(" ", "") for sql in statements)


def test_postgresql_auth_email_migration_repairs_malformed_index():
    connection = _RecordingPostgresConnection(
        sql_chi_muc=(
            "CREATE UNIQUE INDEX uq_users_email_lower ON public.users "
            "USING btree (lower('email')) WHERE (email IS NOT NULL)"
        )
    )

    database._migrate_auth_email_schema_postgres(connection)

    statements = [sql.lower() for sql, _ in connection.statements]
    assert any("drop index if exists uq_users_email_lower" in sql for sql in statements)
    assert any("create unique index if not exists uq_users_email_lower" in sql for sql in statements)


def test_postgresql_auth_email_migration_keeps_correct_index():
    connection = _RecordingPostgresConnection(
        sql_chi_muc=(
            "CREATE UNIQUE INDEX uq_users_email_lower ON public.users "
            "USING btree (lower((email)::text)) WHERE (email IS NOT NULL)"
        )
    )

    database._migrate_auth_email_schema_postgres(connection)

    statements = [sql.lower() for sql, _ in connection.statements]
    assert not any("drop index" in sql for sql in statements)
    assert not any("create unique index if not exists" in sql for sql in statements)


def test_postgresql_auth_email_migration_refuses_case_insensitive_duplicates():
    connection = _RecordingPostgresConnection(duplicate_email="doctor@example.org")

    with pytest.raises(RuntimeError, match="Duplicate case-insensitive user emails"):
        database._migrate_auth_email_schema_postgres(connection)

    statements = [sql.lower() for sql, _ in connection.statements]
    assert not any("create unique index" in sql or "drop index" in sql for sql in statements)


def test_project_sqlite_connection_enables_foreign_keys(tmp_path):
    connect = getattr(database, "connect_sqlite", None)
    assert callable(connect), "raw SQLite connections must use the project connection factory"
    connection = connect(str(tmp_path / "pragma.db"))
    try:
        assert connection.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    finally:
        connection.close()
