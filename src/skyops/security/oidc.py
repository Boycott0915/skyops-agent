from __future__ import annotations

from typing import Any

import jwt
from jwt import PyJWKClient
from jwt.exceptions import PyJWTError

from skyops.core.config import Settings, get_settings
from skyops.core.errors import AppError, ErrorCode
from skyops.security.rbac import Principal


class OIDCVerifier:
    """Verify RS256 JWTs using a configured public key or remote JWKS.

    Production deployments should set ``OIDC_JWKS_URL`` to the Keycloak realm's
    JWKS endpoint. ``OIDC_PUBLIC_KEY_PEM`` exists for deterministic local tests.
    """

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    def _signing_key(self, token: str) -> Any:
        if self.settings.oidc_public_key_pem:
            return self.settings.oidc_public_key_pem
        if not self.settings.oidc_jwks_url:
            raise AppError(ErrorCode.UNAUTHORIZED, "身份服务未配置。", 401)
        try:
            return PyJWKClient(self.settings.oidc_jwks_url).get_signing_key_from_jwt(token).key
        except Exception as exc:  # JWKS/network/parser failures must not bypass auth
            raise AppError(ErrorCode.UNAUTHORIZED, "身份验证失败。", 401) from exc

    def verify_claims(self, token: str) -> dict[str, Any]:
        try:
            claims = jwt.decode(
                token,
                self._signing_key(token),
                algorithms=["RS256"],
                audience=self.settings.oidc_audience,
                issuer=self.settings.oidc_issuer,
                options={"require": ["sub", "exp", "iat"]},
            )
        except (PyJWTError, ValueError, TypeError) as exc:
            raise AppError(ErrorCode.UNAUTHORIZED, "身份验证失败或令牌已过期。", 401) from exc
        return dict(claims)

    def verify(self, token: str) -> Principal:
        return Principal.from_claims(self.verify_claims(token))
