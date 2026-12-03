from collections.abc import Awaitable, Callable
from typing import Annotated

from fastapi import Depends, Header

from skyops.core.config import get_settings
from skyops.core.errors import AppError, ErrorCode
from skyops.security.oidc import OIDCVerifier
from skyops.security.rbac import Principal


async def get_current_principal(
    authorization: Annotated[str | None, Header()] = None,
) -> Principal:
    settings = get_settings()
    if not settings.oidc_required:
        return Principal.local_development()
    if not authorization or not authorization.startswith("Bearer "):
        raise AppError(ErrorCode.UNAUTHORIZED, "需要有效的 Bearer 身份令牌。", 401)
    token = authorization.removeprefix("Bearer ").strip()
    if not token:
        raise AppError(ErrorCode.UNAUTHORIZED, "需要有效的 Bearer 身份令牌。", 401)
    return OIDCVerifier(settings).verify(token)


def require_scope(scope: str) -> Callable[..., Awaitable[Principal]]:
    async def dependency(
        principal: Annotated[Principal, Depends(get_current_principal)],
    ) -> Principal:
        principal.require_scope(scope)
        return principal

    return dependency
