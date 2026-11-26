"""Server-side verification of Google Identity Services ID tokens."""

import importlib
import json
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest


def _google_identity_module():
    try:
        return importlib.import_module("backend.services.google_identity")
    except ImportError as exc:
        pytest.fail(f"Google identity verifier is not implemented: {exc}")


@pytest.mark.parametrize(
    "invalid_claim",
    ["signature", "audience", "issuer", "expiry", "email_unverified"],
)
def test_verify_google_id_token_rejects_invalid_claims(monkeypatch, invalid_claim):
    google_identity = _google_identity_module()

    def google_verifier(_credential, _request, audience, **_kwargs):
        assert audience == "vinmec-test-client-id"
        if invalid_claim == "email_unverified":
            return {
                "iss": "https://accounts.google.com",
                "sub": "google-subject-1",
                "aud": audience,
                "email": "doctor@example.com",
                "email_verified": False,
            }
        raise ValueError(f"Google rejected token {invalid_claim}")

    monkeypatch.setattr(google_identity.id_token, "verify_oauth2_token", google_verifier)

    with pytest.raises(google_identity.GoogleIdentityError):
        google_identity.xac_minh_token_ma_google("provider-credential", "vinmec-test-client-id")


@pytest.mark.parametrize(
    "issued_offset,expiry_offset,audience,issuer,corrupt_signature,accepted",
    [
        (0, 3600, "test-client", "https://accounts.google.com", False, True),
        (5, 3600, "test-client", "https://accounts.google.com", False, True),
        (11, 3600, "test-client", "https://accounts.google.com", False, True),
        (30, 3600, "test-client", "https://accounts.google.com", False, True),
        (31, 3600, "test-client", "https://accounts.google.com", False, False),
        (-3600, -31, "test-client", "https://accounts.google.com", False, False),
        (0, 3600, "wrong-client", "https://accounts.google.com", False, False),
        (0, 3600, "test-client", "https://invalid.example", False, False),
        (0, 3600, "test-client", "https://accounts.google.com", True, False),
    ],
)
def test_signed_google_token_clock_drift_and_trust_checks(
    monkeypatch,
    issued_offset,
    expiry_offset,
    audience,
    issuer,
    corrupt_signature,
    accepted,
):
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from google.auth import _helpers, crypt, jwt

    google_identity = _google_identity_module()
    now = datetime(2026, 11, 13, 4, 0, 0)
    seconds = int(now.replace(tzinfo=UTC).timestamp())
    monkeypatch.setattr(_helpers, "utcnow", lambda: now)
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public_key = (
        private_key.public_key()
        .public_bytes(
            serialization.Encoding.PEM,
            serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        .decode()
    )
    signer = crypt.RSASigner(private_key, key_id="test-key")
    credential = jwt.encode(
        signer,
        {
            "iat": seconds + issued_offset,
            "exp": seconds + expiry_offset,
            "aud": audience,
            "iss": issuer,
            "sub": "test-google-subject",
            "email": "doctor@example.test",
            "email_verified": True,
        },
    ).decode()
    if corrupt_signature:
        parts = credential.split(".")
        parts[2] = ("A" if parts[2][0] != "A" else "B") + parts[2][1:]
        credential = ".".join(parts)

    def fetch_test_certificates(_url, **_kwargs):
        return SimpleNamespace(status=200, data=json.dumps({"test-key": public_key}).encode())

    monkeypatch.setattr(google_identity.google_requests, "Request", lambda: fetch_test_certificates)
    if accepted:
        assert google_identity.xac_minh_token_ma_google(credential, "test-client").email == "doctor@example.test"
    else:
        with pytest.raises(google_identity.GoogleIdentityError):
            google_identity.xac_minh_token_ma_google(credential, "test-client")
