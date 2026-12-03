"""Session CSRF token helper for Forge HTTP tests."""

from __future__ import annotations

import re

from starlette.testclient import TestClient

_CSRF_FIELD = re.compile(r'name="csrf_token" value="([^"]+)"')


def login_csrf_token(client: TestClient) -> str:
    """GET /login/ on ``client`` (binding its session) and return the form's CSRF token."""
    page = client.get("/login/")
    assert page.status_code == 200
    match = _CSRF_FIELD.search(page.text)
    assert match is not None
    assert client.cookies.get("csrftoken") == match.group(1)
    return match.group(1)
