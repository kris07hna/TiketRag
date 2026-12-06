"""Authorization guardrails for caller ACLContext."""

from tiketrag.schemas import ACLContext


class AuthorizationError(Exception):
    """Raised when caller identity or group context is invalid or missing."""


def validate_acl_context(acl: ACLContext) -> ACLContext:
    """Ensure the caller has a valid tenant and at least one group scope."""
    if not acl.tenant_id.strip():
        raise AuthorizationError("Caller tenant_id is required.")
    if not acl.groups:
        raise AuthorizationError("Caller must belong to at least one authorized group.")
    return acl
