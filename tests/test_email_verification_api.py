import pytest
from fastapi.testclient import TestClient

from backend.app.main import app


@pytest.mark.parametrize(
    ("path", "payload"),
    [
        ("/api/auth/verify-email", {"email": "doctor@example.test", "code": "123456"}),
        ("/api/auth/resend-verification", {"email": "doctor@example.test"}),
    ],
)
def test_email_otp_verification_routes_are_removed(path, payload):
    with TestClient(app, raise_server_exceptions=False) as client:
        phan_hoi = client.post(path, json=payload)

    assert phan_hoi.status_code in {404, 405}
    assert "ova_access_token" not in phan_hoi.cookies
