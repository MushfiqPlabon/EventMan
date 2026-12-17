"""Early-loaded pytest plugin isolating test env vars before pytest-django loads .env."""

from __future__ import annotations

import os
import secrets

os.environ["SECRET_KEY"] = secrets.token_urlsafe(32)
os.environ["DEBUG"] = "True"
os.environ["DATABASE_URL"] = "sqlite:///:memory:"
os.environ["CACHE_URL"] = "locmemcache://"
os.environ["EMAIL_URL"] = "consolemail://"
os.environ["CLOUDINARY_URL"] = ""
