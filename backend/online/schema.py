"""Two OpenAPI schemas, so the public page's client contains no staff endpoints (ADR 016)."""

from typing import Any

PUBLIC_PREFIX = "/api/public/"

# drf-spectacular's (path, path regex, method, view).
Endpoint = tuple[str, str, str, Any]


def staff_endpoints(endpoints: list[Endpoint]) -> list[Endpoint]:
    return [endpoint for endpoint in endpoints if not endpoint[0].startswith(PUBLIC_PREFIX)]


def public_endpoints(endpoints: list[Endpoint]) -> list[Endpoint]:
    return [endpoint for endpoint in endpoints if endpoint[0].startswith(PUBLIC_PREFIX)]


# For ``manage.py spectacular --custom-settings online.schema.PUBLIC_SCHEMA``.
PUBLIC_SCHEMA = {
    "TITLE": "Zapisani public booking API",
    "SCHEMA_PATH_PREFIX": "/api/public",
    "PREPROCESSING_HOOKS": ["online.schema.public_endpoints"],
    "ENUM_NAME_OVERRIDES": {},
}
