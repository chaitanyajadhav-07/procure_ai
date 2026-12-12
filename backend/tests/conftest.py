"""Test isolation: every pytest session uses a throw-away database, upload dir and reports dir.

This must run before any `app.*` import so `get_settings()` picks the temp paths up. Without it the
suite would read/write the developer's real `data/procureai.db`.
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="procureai-test-"))
os.environ["DATABASE_URL"] = f"sqlite:///{(_TMP / 'test.db').as_posix()}"
os.environ["UPLOAD_DIR"] = str(_TMP / "quotations")
os.environ["REPORTS_DIR"] = str(_TMP / "reports")
os.environ["APP_ENV"] = "development"
os.environ["ALLOW_DEMO_USERS"] = "true"
os.environ["ENFORCE_SEPARATION_OF_DUTIES"] = "false"
os.environ["MCP_AUTH_TOKEN"] = ""
for _k in ("DEMO_ADMIN_PASSWORD", "DEMO_OFFICER_PASSWORD", "DEMO_VIEWER_PASSWORD"):
    os.environ.pop(_k, None)

import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def _reset_login_throttle():
    from app.core import rate_limit

    rate_limit.reset_all()
    yield
    rate_limit.reset_all()
