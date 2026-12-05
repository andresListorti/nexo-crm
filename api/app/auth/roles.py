ROLE_PERMISSIONS: dict[str, frozenset[str]] = {
    "admin": frozenset(
        {
            "companies:read",
            "companies:write",
            "contacts:read",
            "contacts:write",
            "users:admin",
            "audit:read",
            "ai:use",
            "deals:read",
            "deals:write",
        }
    ),
    "agent": frozenset(
        {
            "companies:read",
            "companies:write",
            "contacts:read",
            "contacts:write",
            "ai:use",
            "deals:read",
            "deals:write",
        }
    ),
    "viewer": frozenset({"companies:read", "contacts:read", "deals:read"}),
}
