"""Environment-driven Django 6.0 settings for EventMan."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import environ
from django.utils.csp import CSP

BASE_DIR = Path(__file__).resolve().parent.parent

env = environ.Env(DEBUG=(bool, False))
if (BASE_DIR / ".env").is_file():
    environ.Env.read_env(BASE_DIR / ".env")

SECRET_KEY: str = env.str("SECRET_KEY")
DEBUG: bool = env.bool("DEBUG")

ALLOWED_HOSTS: list[str] = env.list("ALLOWED_HOSTS", default=["127.0.0.1", "localhost"])
CSRF_TRUSTED_ORIGINS: list[str] = env.list("CSRF_TRUSTED_ORIGINS", default=[])
SITE_BASE_URL: str = env.str("SITE_BASE_URL", default="http://127.0.0.1:8000").rstrip("/")
SITE_NAME: str = env.str("SITE_NAME", default="EventMan")

INSTALLED_APPS: list[str] = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.sites",
    "allauth",
    "allauth.account",
    "django_htmx",
    "neapolitan",
    "django_tables2",
    "django_cotton",
    "events",
]
if DEBUG:
    INSTALLED_APPS.append("debug_toolbar")

MIDDLEWARE: list[str] = [
    "django.middleware.security.SecurityMiddleware",
    *(["whitenoise.middleware.WhiteNoiseMiddleware"] if not DEBUG else []),
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "allauth.account.middleware.AccountMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "django.middleware.csp.ContentSecurityPolicyMiddleware",
    "django_htmx.middleware.HtmxMiddleware",
    *(["debug_toolbar.middleware.DebugToolbarMiddleware"] if DEBUG else []),
]

ROOT_URLCONF = "eventMan.urls"
WSGI_APPLICATION = "eventMan.wsgi.application"
ASGI_APPLICATION = "eventMan.asgi.application"

TEMPLATES: list[dict[str, Any]] = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.template.context_processors.csp",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "events.context_processors.site_settings",
            ],
        },
    },
]

DATABASES: dict[str, dict[str, Any]] = {
    "default": env.db("DATABASE_URL", default=f"sqlite:///{BASE_DIR / 'db.sqlite3'}"),
}
if DATABASES["default"].get("ENGINE") == "django.db.backends.postgresql":
    DATABASES["default"]["CONN_MAX_AGE"] = env.int("DB_CONN_MAX_AGE", default=600)
    if env.bool("DB_SSL_REQUIRE", default=False):
        DATABASES["default"].setdefault("OPTIONS", {})["sslmode"] = "require"

CACHES: dict[str, dict[str, Any]] = {
    "default": env.cache("CACHE_URL", default="locmemcache://"),
}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": f"django.contrib.auth.password_validation.{name}"}
    for name in (
        "UserAttributeSimilarityValidator",
        "MinimumLengthValidator",
        "CommonPasswordValidator",
        "NumericPasswordValidator",
    )
]

LANGUAGE_CODE: str = env.str("LANGUAGE_CODE", default="en-us")
TIME_ZONE: str = env.str("TIME_ZONE", default="UTC")
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "static"]
MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"

CLOUDINARY_URL: str = env.str("CLOUDINARY_URL", default="")
STORAGES: dict[str, dict[str, str]] = {
    "default": {
        "BACKEND": (
            "events.storage.CloudinaryMediaStorage"
            if CLOUDINARY_URL
            else "django.core.files.storage.FileSystemStorage"
        ),
    },
    "staticfiles": {
        "BACKEND": (
            "django.contrib.staticfiles.storage.StaticFilesStorage"
            if DEBUG
            else "whitenoise.storage.CompressedManifestStaticFilesStorage"
        ),
    },
}
WHITENOISE_MAX_AGE = 0 if DEBUG else 31536000
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
SITE_ID = 1

AUTHENTICATION_BACKENDS = [
    "django.contrib.auth.backends.ModelBackend",
    "allauth.account.auth_backends.AuthenticationBackend",
]
LOGIN_URL = "/accounts/login/"
LOGIN_REDIRECT_URL = "/dashboard/"
LOGOUT_REDIRECT_URL = "/"
ACCOUNT_EMAIL_VERIFICATION: str = env.str("ACCOUNT_EMAIL_VERIFICATION", default="optional")
ACCOUNT_LOGIN_METHODS = {"username", "email"}
ACCOUNT_SIGNUP_FIELDS = ["email*", "username*", "password1*", "password2*"]
ACCOUNT_FORMS = {"signup": "events.forms.RoleSignupForm"}

vars().update(env.email("EMAIL_URL", default="consolemail://"))
DEFAULT_FROM_EMAIL: str = env.str("DEFAULT_FROM_EMAIL", default="noreply@eventman.local")
CONTACT_EMAIL: str = env.str("CONTACT_EMAIL", default="admin@eventman.local")

CURRENCY_CODE: str = env.str("CURRENCY_CODE", default="BDT")
CURRENCY_SYMBOL: str = env.str("CURRENCY_SYMBOL", default="BDT ")
CACHE_TTL_STATS: int = env.int("CACHE_TTL_STATS", default=60)
CACHE_TTL_EVENT_VIEWS: int = env.int("CACHE_TTL_EVENT_VIEWS", default=86400)
HTMX_POLL_INTERVAL_SECONDS: int = env.int("HTMX_POLL_INTERVAL_SECONDS", default=30)
EVENTS_PER_PAGE: int = env.int("EVENTS_PER_PAGE", default=12)
PAYMENTS_PER_PAGE: int = env.int("PAYMENTS_PER_PAGE", default=20)
PARTICIPANTS_PER_PAGE: int = env.int("PARTICIPANTS_PER_PAGE", default=25)

SSLCOMMERZ_STORE_ID: str = env.str("SSLCOMMERZ_STORE_ID", default="")
SSLCOMMERZ_STORE_PASS: str = env.str("SSLCOMMERZ_STORE_PASS", default="")
SSLCOMMERZ_IS_SANDBOX: bool = env.bool("SSLCOMMERZ_IS_SANDBOX", default=True)
SSLCOMMERZ_TIMEOUT_SECONDS: int = env.int("SSLCOMMERZ_TIMEOUT_SECONDS", default=15)
SSLCOMMERZ_DEFAULT_COUNTRY: str = env.str("SSLCOMMERZ_DEFAULT_COUNTRY", default="Bangladesh")
SSLCOMMERZ_DEFAULT_CITY: str = env.str("SSLCOMMERZ_DEFAULT_CITY", default="Dhaka")
SSLCOMMERZ_DEFAULT_ADDRESS: str = env.str("SSLCOMMERZ_DEFAULT_ADDRESS", default="Dhaka")
SSLCOMMERZ_DEFAULT_POSTCODE: str = env.str("SSLCOMMERZ_DEFAULT_POSTCODE", default="1000")
SSLCOMMERZ_DEFAULT_PHONE: str = env.str("SSLCOMMERZ_DEFAULT_PHONE", default="01700000000")

DEMO_ADMIN_PASSWORD: str = env.str("DEMO_ADMIN_PASSWORD", default="")
DEMO_ORGANIZER_PASSWORD: str = env.str("DEMO_ORGANIZER_PASSWORD", default="")
DEMO_PARTICIPANT_PASSWORD: str = env.str("DEMO_PARTICIPANT_PASSWORD", default="")

DJANGO_TABLES2_TEMPLATE = "partials/_table.html"
DJANGO_TABLES2_TABLE_ATTRS: dict[str, Any] = {
    "class": "min-w-full divide-y divide-border/60 text-sm",
    "thead": {
        "class": "bg-muted/50 text-left text-xs font-semibold uppercase "
        "tracking-wider text-muted-foreground",
    },
    "th": {"class": "px-5 py-3"},
    "td": {"class": "px-5 py-3"},
    "tbody": {"class": "divide-y divide-border/40"},
}

if DEBUG:
    INTERNAL_IPS = env.list("INTERNAL_IPS", default=["127.0.0.1"])

SECURE_CSP: dict[str, list[Any]] = {
    "default-src": [CSP.SELF],
    "script-src": [CSP.SELF, CSP.NONCE],
    "style-src": [CSP.SELF, CSP.UNSAFE_INLINE],
    "img-src": [CSP.SELF, "data:", "https://res.cloudinary.com"],
    "connect-src": [CSP.SELF],
    "form-action": [
        CSP.SELF,
        "https://sandbox.sslcommerz.com",
        "https://securepay.sslcommerz.com",
    ],
    "frame-ancestors": [CSP.NONE],
}

if not DEBUG:
    SECURE_CONTENT_TYPE_NOSNIFF = True
    X_FRAME_OPTIONS = "DENY"
    SECURE_HSTS_SECONDS = 31536000
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_HSTS_PRELOAD = True
    SECURE_SSL_REDIRECT = env.bool("SECURE_SSL_REDIRECT", default=True)
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    CSRF_COOKIE_SECURE = True
    SESSION_COOKIE_SECURE = True
    SESSION_COOKIE_HTTPONLY = True
    CSRF_COOKIE_HTTPONLY = True

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"verbose": {"format": "{levelname} {asctime} {name} {message}", "style": "{"}},
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "verbose"}},
    "root": {"handlers": ["console"], "level": "INFO"},
    "loggers": {
        "django": {"handlers": ["console"], "level": "INFO", "propagate": False},
        "events": {"handlers": ["console"], "level": "INFO", "propagate": False},
    },
}
