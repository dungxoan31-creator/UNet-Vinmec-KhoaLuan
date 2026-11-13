from types import SimpleNamespace

from fastapi import Request
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import Session

from backend.app.main import app
from backend.db.database import AuthRateLimitModel, Base, lay_db
from backend.services.google_identity import DinhDanhGoogleDaXacMinh


def test_auth_rate_limit_upsert_compiles_for_postgresql(monkeypatch):
    monkeypatch.setenv("APP_JWT_SECRET", "test-only-secret-for-postgres-rate-limit-123456")
    from backend.app.routers import auth

    class CompileOnlyQuery:
        def filter(self, *_criteria):
            return self

        def delete(self, **_kwargs):
            return 0

    class CompileOnlySession:
        def __init__(self):
            self.dialect = postgresql.dialect()
            self.reads = 0
            self.compiled_sql = None

        def get(self, _model, _key):
            self.reads += 1
            return None if self.reads == 1 else SimpleNamespace()

        def get_bind(self):
            return SimpleNamespace(dialect=self.dialect)

        def query(self, _model):
            return CompileOnlyQuery()

        def execute(self, statement):
            self.compiled_sql = str(statement.compile(dialect=self.dialect))
            return SimpleNamespace(rowcount=1)

        def commit(self):
            pass

    db = CompileOnlySession()
    subject_key = auth._reserve_auth_attempt("clinician@example.org", db)

    assert len(subject_key) == 64
    assert db.compiled_sql is not None
    assert "ON CONFLICT (subject_key) DO UPDATE" in db.compiled_sql


def test_google_callback_rate_limit_is_keyed_by_verified_email(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_JWT_SECRET", "test-only-secret-for-google-auth-rate-limit-123456")
    monkeypatch.setattr("backend.app.config.GOOGLE_CLIENT_ID", "test-google-client")
    from backend.app.routers import auth

    monkeypatch.setattr(
        auth,
        "xac_minh_token_ma_google",
        lambda *_: DinhDanhGoogleDaXacMinh(
            subject="google-subject-unknown",
            email="unknown@example.test",
            email_verified=True,
            hosted_domain=None,
        ),
    )
    engine = create_engine(
        f"sqlite:///{tmp_path / 'google-subject-rate-limit.db'}",
        connect_args={"check_same_thread": False, "timeout": 30},
    )
    Base.metadata.create_all(engine)

    def temporary_db():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[lay_db] = temporary_db
    try:
        with TestClient(app, follow_redirects=False) as client:
            client.cookies.set("g_csrf_token", "same-csrf-token")
            for _ in range(5):
                phan_hoi = client.post(
                    "/api/auth/google/callback",
                    data={"credential": "fixture-credential", "g_csrf_token": "same-csrf-token"},
                )
                assert phan_hoi.status_code == 303
                assert "ova_access_token" not in phan_hoi.cookies

            throttled = client.post(
                "/api/auth/google/callback",
                data={"credential": "fixture-credential", "g_csrf_token": "same-csrf-token"},
            )
            assert throttled.status_code == 429

        with Session(engine) as db:
            danh_sach_ban_ghi = db.query(AuthRateLimitModel).all()
            assert sorted(record.attempt_count for record in danh_sach_ban_ghi) == [5, 6]
            assert all(len(record.subject_key) == 64 for record in danh_sach_ban_ghi)
            assert all("unknown@example.test" not in record.subject_key for record in danh_sach_ban_ghi)
    finally:
        app.dependency_overrides.pop(lay_db, None)
        engine.dispose()


def test_google_callback_public_limit_uses_socket_peer_not_forwarded_headers(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_JWT_SECRET", "test-only-secret-for-auth-ip-limit-123456")
    engine = create_engine(
        f"sqlite:///{tmp_path / 'google-ip-rate-limit.db'}",
        connect_args={"check_same_thread": False, "timeout": 30},
    )
    Base.metadata.create_all(engine)

    def temporary_db():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[lay_db] = temporary_db
    try:
        with TestClient(app, client=("192.0.2.10", 55100), follow_redirects=False) as client:
            for index in range(30):
                phan_hoi = client.post(
                    "/api/auth/google/callback",
                    headers={"X-Forwarded-For": f"198.51.100.{index + 1}"},
                    data={},
                )
                assert phan_hoi.status_code == 303
            throttled = client.post(
                "/api/auth/google/callback",
                headers={"X-Forwarded-For": "203.0.113.44"},
                data={},
            )
            assert throttled.status_code == 429

        with TestClient(app, client=("192.0.2.11", 55101), follow_redirects=False) as other_client:
            assert other_client.post("/api/auth/google/callback", data={}).status_code == 303

        with Session(engine) as db:
            danh_sach_ban_ghi = db.query(AuthRateLimitModel).all()
            assert sorted(record.attempt_count for record in danh_sach_ban_ghi) == [1, 30]
            assert all(len(record.subject_key) == 64 for record in danh_sach_ban_ghi)
            assert all("192.0.2." not in record.subject_key for record in danh_sach_ban_ghi)
    finally:
        app.dependency_overrides.pop(lay_db, None)
        engine.dispose()


def test_public_google_callback_rate_limit_can_be_disabled_when_edge_proxy_enforces_it(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("APP_AUTH_IP_RATE_LIMIT_ENABLED", "false")
    monkeypatch.setenv("APP_JWT_SECRET", "test-only-secret-for-auth-ip-limit-toggle-123456")
    from backend.app.routers import auth

    engine = create_engine(f"sqlite:///{tmp_path / 'auth-ip-rate-limit-disabled.db'}")
    Base.metadata.create_all(engine)
    request = Request(
        {
            "type": "http",
            "method": "POST",
            "path": "/api/auth/google/callback",
            "headers": [],
            "client": ("192.0.2.12", 55102),
            "server": ("testserver", 443),
            "scheme": "https",
            "query_string": b"",
        }
    )
    try:
        with Session(engine) as db:
            auth._reserve_public_auth_attempt(request, db)
        with Session(engine) as db:
            assert db.query(AuthRateLimitModel).count() == 0
    finally:
        engine.dispose()


def test_google_callback_rate_limit_storage_failure_returns_503(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_AUTH_IP_RATE_LIMIT_ENABLED", "true")
    monkeypatch.setenv("APP_JWT_SECRET", "test-only-secret-for-auth-ip-limit-storage-123456")
    engine = create_engine(f"sqlite:///{tmp_path / 'auth-ip-rate-limit-storage-error.db'}")
    app_tables = [table for table in Base.metadata.sorted_tables if table.name != "auth_rate_limits"]
    Base.metadata.create_all(engine, tables=app_tables)

    def temporary_db():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[lay_db] = temporary_db
    try:
        with TestClient(app, raise_server_exceptions=False, follow_redirects=False) as client:
            phan_hoi = client.post("/api/auth/google/callback", data={})
        assert phan_hoi.status_code == 503
        assert phan_hoi.json() == {"detail": "Authentication is temporarily unavailable."}
    finally:
        app.dependency_overrides.pop(lay_db, None)
        engine.dispose()
