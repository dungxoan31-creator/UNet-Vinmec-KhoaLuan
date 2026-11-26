"""Google Identity Services ID token verification."""

from dataclasses import dataclass

from google.auth.transport import requests as google_requests
from google.oauth2 import id_token


class GoogleIdentityError(ValueError):
    """Raised when a Google credential cannot establish a verified identity."""


@dataclass(frozen=True)
class DinhDanhGoogleDaXacMinh:
    subject: str
    email: str
    email_verified: bool
    hosted_domain: str | None


def xac_minh_token_ma_google(credential: str, client_id: str) -> DinhDanhGoogleDaXacMinh:
    """Verify a Google ID token signature, audience, issuer, and lifetime."""
    if not isinstance(credential, str) or not credential.strip() or not client_id.strip():
        raise GoogleIdentityError("Invalid Google credential.")

    try:
        claims = id_token.verify_oauth2_token(
            credential,
            google_requests.Request(),
            audience=client_id,
            # Workstation clocks can lag Google's clock by more than ten seconds.
            clock_skew_in_seconds=30,
        )
    except Exception as exc:
        # The Google verifier checks signature, audience, issuer, and expiry.
        # Keep provider details and the credential out of application logs/errors.
        raise GoogleIdentityError("Invalid Google credential.") from exc

    issuer = claims.get("iss")
    subject = claims.get("sub")
    email = claims.get("email")
    email_verified = claims.get("email_verified")
    hosted_domain = claims.get("hd")
    if (
        issuer not in {"accounts.google.com", "https://accounts.google.com"}
        or not isinstance(subject, str)
        or not subject.strip()
        or not isinstance(email, str)
        or not email.strip()
        or email_verified is not True
    ):
        raise GoogleIdentityError("Invalid Google credential.")

    normalized_hosted_domain = hosted_domain.strip().lower() if isinstance(hosted_domain, str) and hosted_domain.strip() else None
    return DinhDanhGoogleDaXacMinh(
        subject=subject.strip(),
        email=email.strip().lower(),
        email_verified=True,
        hosted_domain=normalized_hosted_domain,
    )
