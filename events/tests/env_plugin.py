"""Early-loaded pytest plugin setting ephemeral test env vars before pytest-django."""

from __future__ import annotations

import os
import secrets

os.environ.setdefault("SECRET_KEY", secrets.token_urlsafe(32))
os.environ.setdefault("DEBUG", "True")
