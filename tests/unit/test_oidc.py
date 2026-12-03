import time

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from skyops.core.config import Settings
from skyops.core.errors import AppError
from skyops.security.oidc import OIDCVerifier
from skyops.security.rbac import Principal

pytestmark = pytest.mark.unit


def _keys() -> tuple[str, str]:
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    private_pem = private.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode()
    public_pem = (
        private.public_key()
        .public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
        .decode()
    )
    return private_pem, public_pem


def _settings(public_pem: str) -> Settings:
    return Settings(
        _env_file=None,
        oidc_required=True,
        oidc_issuer="https://issuer.test",
        oidc_audience="skyops-api",
        oidc_public_key_pem=public_pem,
    )


def _token(private_pem: str, **claims) -> str:
    now = int(time.time())
    payload = {
        "sub": "user-1",
        "iat": now,
        "exp": now + 300,
        "iss": "https://issuer.test",
        "aud": "skyops-api",
        "realm_access": {"roles": ["inspector"]},
        "scope": "custom:read",
        **claims,
    }
    return jwt.encode(payload, private_pem, algorithm="RS256", headers={"kid": "test-key"})


def test_rs256_token_is_verified_and_mapped_to_principal() -> None:
    private_pem, public_pem = _keys()
    principal = OIDCVerifier(_settings(public_pem)).verify(_token(private_pem))
    assert principal.subject == "user-1"
    assert principal.has_scope("task:create")
    assert principal.has_scope("custom:read")
    assert not principal.has_scope("mission:execute")


def test_wrong_signature_is_rejected() -> None:
    private_pem, _ = _keys()
    _, other_public = _keys()
    with pytest.raises(AppError) as exc:
        OIDCVerifier(_settings(other_public)).verify(_token(private_pem))
    assert exc.value.status_code == 401


def test_expired_token_is_rejected() -> None:
    private_pem, public_pem = _keys()
    now = int(time.time())
    token = _token(private_pem, iat=now - 600, exp=now - 10)
    with pytest.raises(AppError):
        OIDCVerifier(_settings(public_pem)).verify(token)


def test_wrong_issuer_and_audience_are_rejected() -> None:
    private_pem, public_pem = _keys()
    with pytest.raises(AppError):
        OIDCVerifier(_settings(public_pem)).verify(_token(private_pem, iss="https://evil.test"))
    with pytest.raises(AppError):
        OIDCVerifier(_settings(public_pem)).verify(_token(private_pem, aud="other-api"))


def test_missing_required_claims_are_rejected() -> None:
    private_pem, public_pem = _keys()
    token = jwt.encode(
        {"sub": "user-1", "iss": "https://issuer.test", "aud": "skyops-api"},
        private_pem,
        algorithm="RS256",
    )
    with pytest.raises(AppError):
        OIDCVerifier(_settings(public_pem)).verify(token)


def test_reviewer_cannot_self_approve_permission_model() -> None:
    reviewer = Principal.from_claims({"sub": "reviewer-1", "roles": ["reviewer"]})
    inspector = Principal.from_claims({"sub": "inspector-1", "roles": ["inspector"]})
    assert reviewer.has_scope("approval:write")
    assert reviewer.has_scope("task:read:any")
    assert not reviewer.has_scope("task:create")
    assert inspector.has_scope("task:create")
    assert inspector.can_access_task("inspector-1")
    assert not inspector.can_access_task("someone-else")
