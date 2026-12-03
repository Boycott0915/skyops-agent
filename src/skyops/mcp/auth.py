"""MCP Resource Server token verification using the official SDK protocol."""

from __future__ import annotations

from mcp.server.auth.provider import AccessToken

from skyops.core.errors import AppError
from skyops.security.oidc import OIDCVerifier


class OIDCTokenVerifier:
    """Adapt the application's RS256 OIDC verifier to MCP ``TokenVerifier``."""

    def __init__(self, verifier: OIDCVerifier) -> None:
        self.verifier = verifier

    async def verify_token(self, token: str) -> AccessToken | None:
        try:
            claims = self.verifier.verify_claims(token)
        except AppError:
            return None
        subject = str(claims["sub"])
        from skyops.security.rbac import Principal

        principal = Principal.from_claims(claims)
        return AccessToken(
            token=token,
            client_id=str(claims.get("client_id") or claims.get("azp") or subject),
            scopes=sorted(principal.scopes),
            expires_at=int(claims["exp"]),
            subject=subject,
            claims=claims,
        )
