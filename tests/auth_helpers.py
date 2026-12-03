"""Deterministic RS256 identities for local OIDC tests."""

import time

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from skyops.core.config import get_settings

_PRIVATE = rsa.generate_private_key(public_exponent=65537, key_size=2048)
PRIVATE_PEM = _PRIVATE.private_bytes(
    serialization.Encoding.PEM,
    serialization.PrivateFormat.PKCS8,
    serialization.NoEncryption(),
).decode()
PUBLIC_PEM = (
    _PRIVATE.public_key()
    .public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
    .decode()
)


def configure_oidc(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setenv("OIDC_REQUIRED", "true")
    monkeypatch.setenv("OIDC_ISSUER", "https://issuer.test")
    monkeypatch.setenv("OIDC_AUDIENCE", "skyops-api")
    monkeypatch.setenv("OIDC_PUBLIC_KEY_PEM", PUBLIC_PEM)
    get_settings.cache_clear()


def auth_headers(role: str, subject: str) -> dict[str, str]:
    now = int(time.time())
    token = jwt.encode(
        {
            "sub": subject,
            "iat": now,
            "exp": now + 600,
            "iss": "https://issuer.test",
            "aud": "skyops-api",
            "realm_access": {"roles": [role]},
        },
        PRIVATE_PEM,
        algorithm="RS256",
        headers={"kid": "skyops-test"},
    )
    return {"Authorization": f"Bearer {token}"}
