"""Google API scope definitions for all services."""

# Service-specific scopes
SERVICE_SCOPES = {
    "calendar": [
        "https://www.googleapis.com/auth/calendar",
        "https://www.googleapis.com/auth/calendar.events",
        "https://www.googleapis.com/auth/calendar.acls",
    ],
    "sheets": [
        "https://www.googleapis.com/auth/spreadsheets",
        "https://www.googleapis.com/auth/drive",
    ],
    "mail": [
        "https://www.googleapis.com/auth/gmail.readonly",
        "https://www.googleapis.com/auth/gmail.send",
        "https://www.googleapis.com/auth/gmail.modify",
        "https://www.googleapis.com/auth/gmail.labels",
        "https://www.googleapis.com/auth/gmail.settings.basic",
        "https://www.googleapis.com/auth/gmail.settings.sharing",
    ],
    "slides": [
        "https://www.googleapis.com/auth/presentations",
        "https://www.googleapis.com/auth/drive.file",
    ],
    "drive": [
        "https://www.googleapis.com/auth/drive",
        "https://www.googleapis.com/auth/drive.file",
        "https://www.googleapis.com/auth/drive.metadata.readonly",
    ],
    "docs": [
        "https://www.googleapis.com/auth/documents",
        "https://www.googleapis.com/auth/drive",  # For sharing, comments, revisions
    ],
}


def get_all_scopes() -> list[str]:
    """Get union of all service scopes."""
    all_scopes = set()
    for scopes in SERVICE_SCOPES.values():
        all_scopes.update(scopes)
    # Add userinfo for email retrieval and openid (Google adds this automatically)
    all_scopes.add("https://www.googleapis.com/auth/userinfo.email")
    all_scopes.add("openid")
    return sorted(all_scopes)


def get_service_scopes(service: str) -> list[str]:
    """Get scopes for a specific service."""
    return SERVICE_SCOPES.get(service, [])
