"""Proof of access for stored logins on the otherwise unauthenticated demo API."""

import hmac
import os
import re
import secrets
from urllib.parse import quote


_PASSWORD_LABEL = re.compile(r"\b(?:password|passwd|passcode|pwd)\b", re.IGNORECASE)


def has_password_label(text: str) -> bool:
    # Treat any mention of a password field as sensitive before parsing or recording chat.
    return bool(_PASSWORD_LABEL.search(text))


def _signature(secret: str, purpose: str, value: str) -> str:
    return hmac.digest(secret.encode(), f"subzero:{purpose}:{value}".encode(), "sha256").hex()


def photon_proof(user_id: str) -> str:
    secret = os.getenv("PHOTON_API_KEY")
    return _signature(secret, "photon-user", user_id) if secret else ""


def matches(proof: str, expected: str) -> bool:
    return bool(expected) and hmac.compare_digest(proof.encode(), expected.encode())


def bearer(authorization: str) -> str:
    scheme, _, token = authorization.partition(" ")
    return token if scheme.lower() == "bearer" else ""


class LoginLinks:
    def __init__(self):
        self.key = os.getenv("SUPABASE_SERVICE_ROLE_KEY") or secrets.token_hex(32)

    def token(self, subscription) -> str:
        return _signature(self.key, "subscription-login", str(subscription["id"]))

    def url(self, subscription=None, *, grant=False) -> str:
        base = os.getenv("DASHBOARD_URL", "http://localhost:3000").rstrip("/")
        if subscription is None:
            return base
        path = f"{base}/subscriptions/{quote(str(subscription['id']), safe='')}"
        return f"{path}#login_token={self.token(subscription)}" if grant else path
