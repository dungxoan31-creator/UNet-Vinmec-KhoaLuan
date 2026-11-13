import pytest
from fastapi.testclient import TestClient

from backend.app.main import app

LEGACY_AUTH_PATHS = [
    ("/api/auth/login", {}),
    ("/api/auth/register", {}),
    ("/api/auth/verify-email", {}),
    ("/api/auth/resend-verification", {}),
    ("/api/auth/forgot-password", {}),
    ("/api/auth/reset-password", {}),
    ("/api/auth/change-password", {}),
    ("/api/admin/users/legacy-user/reset-password", {}),
]


@pytest.mark.parametrize(("path", "payload"), LEGACY_AUTH_PATHS)
def test_local_password_and_registration_routes_are_not_available(path, payload):
    with TestClient(app, raise_server_exceptions=False) as client:
        phan_hoi = client.post(path, json=payload)

    assert phan_hoi.status_code in {404, 405}
    assert "ova_access_token" not in phan_hoi.cookies
    assert "access_token" not in phan_hoi.text


def test_google_only_session_endpoints_remain_available():
    paths = set(app.openapi()["paths"])
    assert "/api/auth/google/config" in paths
    assert "/api/auth/google/callback" in paths
    assert "/api/auth/current-user" in paths
    assert "/api/auth/logout" in paths
    assert "/api/auth/refresh" in paths
