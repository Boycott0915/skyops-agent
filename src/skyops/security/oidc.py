from __future__ import annotations

from typing import Any

import jwt
from jwt import PyJWKClient
from jwt.exceptions import PyJWTError

from skyops.core.config import Settings, get_settings
from skyops.core.errors import AppError, ErrorCode
from skyops.security.rbac import Principal


class OIDCVerifier:
    """使用本地公钥或远程 JWKS 校验 RS256 JWT。

    生产环境配置 Keycloak 的 JWKS 地址；测试可以注入临时公钥，
    这样不需要真实账号系统，也能验证签名、issuer、audience 和有效期。
    """

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    def _signing_key(self, token: str) -> Any:
        if self.settings.oidc_public_key_pem:
            return self.settings.oidc_public_key_pem
        if not self.settings.oidc_jwks_url:
            raise AppError(ErrorCode.UNAUTHORIZED, "身份服务未配置。", 401)
        try:
            # 根据 Token 的 kid 从 JWKS 选择公钥；网络或解析失败不能放行。
            return PyJWKClient(self.settings.oidc_jwks_url).get_signing_key_from_jwt(token).key
        except Exception as exc:  # JWKS/network/parser failures must not bypass auth
            raise AppError(ErrorCode.UNAUTHORIZED, "身份验证失败。", 401) from exc

    def verify_claims(self, token: str) -> dict[str, Any]:
        try:
            claims = jwt.decode(
                token,
                self._signing_key(token),
                algorithms=["RS256"],
                # 不只验签：audience 防止“别的系统签的 Token”被本服务接受，
                # issuer 限定可信身份提供方，sub/exp/iat 是必需声明。
                audience=self.settings.oidc_audience,
                issuer=self.settings.oidc_issuer,
                options={"require": ["sub", "exp", "iat"]},
            )
        except (PyJWTError, ValueError, TypeError) as exc:
            raise AppError(ErrorCode.UNAUTHORIZED, "身份验证失败或令牌已过期。", 401) from exc
        return dict(claims)

    def verify(self, token: str) -> Principal:
        return Principal.from_claims(self.verify_claims(token))
