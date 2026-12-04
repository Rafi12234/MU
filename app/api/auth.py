"""Signed, expiring demo bearer tokens and server-side role checks."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import time
from dataclasses import dataclass
from typing import Annotated

from fastapi import APIRouter, Depends, Header
from pydantic import BaseModel, ConfigDict

from app.core.domain.enums import ErrorCode, Role
from app.core.domain.errors import DependencyUnavailableError, DomainError, ForbiddenError

router = APIRouter(prefix="/auth")
ACTORS = {
    Role.SRE: "sre-demo", Role.PLATFORM_ENGINEER: "platform-demo",
    Role.SERVICE_OWNER: "service-owner-demo", Role.ENGINEERING_MANAGER: "manager-demo",
    Role.VIEWER: "viewer-demo", Role.SECURITY_REVIEWER: "security-demo",
}
PERMISSIONS = {
    Role.SRE: ("read", "incident:patch", "attribution:write", "plan:write", "verify", "close"),
    Role.PLATFORM_ENGINEER: (
        "read", "incident:patch", "slo:write", "attribution:write", "plan:write",
        "approve", "execute", "verify", "close", "agent:control",
    ),
    Role.SERVICE_OWNER: ("read", "attribution:write", "service:review"),
    Role.ENGINEERING_MANAGER: ("read", "escalate", "review"),
    Role.VIEWER: ("read",),
    Role.SECURITY_REVIEWER: ("read", "security:review"),
}


@dataclass(frozen=True, slots=True)
class Principal:
    actor_id: str
    role: Role

    def require(self, permission: str) -> None:
        if permission not in PERMISSIONS[self.role]:
            holders = ", ".join(role.value for role, values in PERMISSIONS.items()
                                if permission in values)
            raise ForbiddenError("Permission denied", f"Requires {permission}; held by {holders}")


def _secret() -> bytes:
    secret = os.getenv("AUTH_SIGNING_SECRET", "").encode()
    if len(secret) < 32:
        raise DependencyUnavailableError("Authentication unavailable", "Configure signing secret")
    return secret


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _decode(raw: str) -> bytes:
    return base64.b64decode(raw + "=" * (-len(raw) % 4), altchars=b"-_", validate=True)


def issue(role: Role) -> str:
    header = _b64(b'{"alg":"HS256","typ":"JWT"}')
    payload = _b64(json.dumps({
        "sub": ACTORS[role], "role": role.value, "exp": int(time.time()) + 3600,
        "iss": "cha-bagan-demo",
    }, separators=(",", ":")).encode())
    content = f"{header}.{payload}"
    return f"{content}.{_b64(hmac.digest(_secret(), content.encode(), hashlib.sha256))}"


def unauthenticated() -> DomainError:
    return DomainError(ErrorCode.FORBIDDEN, "Authentication required", "Valid bearer token", 401)


def authenticate(authorization: Annotated[str | None, Header()] = None) -> Principal:
    if not authorization or not authorization.startswith("Bearer ") or len(authorization) > 4096:
        raise unauthenticated()
    token = authorization[7:]
    secret = _secret()
    try:
        header, payload, signature = token.split(".")
        expected = hmac.digest(secret, f"{header}.{payload}".encode(), hashlib.sha256)
        if not hmac.compare_digest(_decode(signature), expected):
            raise ValueError("signature")
        if json.loads(_decode(header)) != {"alg": "HS256", "typ": "JWT"}:
            raise ValueError("header")
        claims = json.loads(_decode(payload))
        role = Role(claims["role"])
        if (
            claims["sub"] != ACTORS[role] or claims["iss"] != "cha-bagan-demo"
            or type(claims["exp"]) is not int or claims["exp"] <= time.time()
        ):
            raise ValueError("claims")
        return Principal(ACTORS[role], role)
    except (ValueError, KeyError, TypeError, UnicodeError) as exc:
        raise unauthenticated() from exc


CurrentPrincipal = Annotated[Principal, Depends(authenticate)]


class RoleRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: Role


@router.post("/switch-role")
def switch_role(payload: RoleRequest) -> dict[str, object]:
    # Explicit opt-in demo only. Never enable on a publicly accessible deployment.
    if os.getenv("AUTH_DEMO_ENABLED", "false").lower() != "true":
        raise ForbiddenError("Demo role switch disabled", "Enable only in isolated demo mode")
    return {
        "actor_id": ACTORS[payload.role], "role": payload.role.value,
        "permissions": list(PERMISSIONS[payload.role]), "token": issue(payload.role),
    }


@router.get("/me")
def me(principal: CurrentPrincipal) -> dict[str, object]:
    return {
        "actor_id": principal.actor_id, "role": principal.role.value,
        "permissions": list(PERMISSIONS[principal.role]),
    }
