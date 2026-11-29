"""ASGI config for EventMan project."""

import os

from django.core.asgi import get_asgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "eventMan.settings")

application = get_asgi_application()
