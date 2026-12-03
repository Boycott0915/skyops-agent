from typing import Annotated, Any

from fastapi import APIRouter, Depends

from skyops.api.deps import get_current_principal
from skyops.security.rbac import Principal

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.get("/whoami")
async def whoami(principal: Annotated[Principal, Depends(get_current_principal)]) -> dict[str, Any]:
    return {
        "subject": principal.subject,
        "roles": sorted(principal.roles),
        "scopes": sorted(principal.scopes),
        "authenticated": principal.authenticated,
    }
