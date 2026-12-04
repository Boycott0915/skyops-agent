"""把应用自己的 OIDC 校验器适配成 MCP 官方 TokenVerifier。"""

from __future__ import annotations

from mcp.server.auth.provider import AccessToken

from skyops.core.errors import AppError
from skyops.security.oidc import OIDCVerifier


class OIDCTokenVerifier:
    """将 RS256 JWT 的 claims 转成 FastMCP 鉴权中间件需要的 AccessToken。"""

    def __init__(self, verifier: OIDCVerifier) -> None:
        self.verifier = verifier

    async def verify_token(self, token: str) -> AccessToken | None:
        try:
            claims = self.verifier.verify_claims(token)
        except AppError:
            # 官方中间件把 None 当成无效 Token，最终在 HTTP 层返回 401。
            return None
        subject = str(claims["sub"])
        from skyops.security.rbac import Principal

        # Principal 统一处理 realm_access.roles 与 scope/scp，避免 MCP
        # 和 FastAPI 各自实现一套角色到权限的映射。
        principal = Principal.from_claims(claims)
        return AccessToken(
            token=token,
            client_id=str(claims.get("client_id") or claims.get("azp") or subject),
            scopes=sorted(principal.scopes),
            expires_at=int(claims["exp"]),
            subject=subject,
            claims=claims,
        )
