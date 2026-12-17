"""Environment-driven Django 6.1 settings for EventMan."""

from __future__ import annotations

from decimal import Decimal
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

IS_VERCEL: bool = env.bool("VERCEL", default=False)


def _register_vercel_hosts(allowed_hosts: list[str], csrf_origins: list[str]) -> None:
    """Register Vercel deployment and production domains without wildcards."""
    for var_name in ("VERCEL_URL", "VERCEL_PROJECT_PRODUCTION_URL"):
        raw = env.str(var_name, default="").strip().rstrip("/")
        host = raw.removeprefix("https://").removeprefix("http://").split("/")[0]
        if not host:
            continue
        if host not in allowed_hosts:
            allowed_hosts.append(host)
        origin = f"https://{host}"
        if origin not in csrf_origins:
            csrf_origins.append(origin)


ALLOWED_HOSTS: list[str] = env.list("ALLOWED_HOSTS", default=["127.0.0.1", "localhost"])
CSRF_TRUSTED_ORIGINS: list[str] = env.list("CSRF_TRUSTED_ORIGINS", default=[])
if IS_VERCEL:
    _register_vercel_hosts(ALLOWED_HOSTS, CSRF_TRUSTED_ORIGINS)
SITE_BASE_URL: str = env.str("SITE_BASE_URL", default="http://127.0.0.1:8000").rstrip("/")
SITE_NAME: str = env.str("SITE_NAME", default="EventMan")
LEGAL_EFFECTIVE_DATE: str = env.str("LEGAL_EFFECTIVE_DATE", default="2026-12-01")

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
    "django_filters",
    "django_tables2",
    "django_cotton",
    "health_check",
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
    "django_ratelimit.middleware.RatelimitMiddleware",
    *(["debug_toolbar.middleware.DebugToolbarMiddleware"] if DEBUG else []),
]

ROOT_URLCONF = "eventMan.urls"
WSGI_APPLICATION = "eventMan.wsgi.application"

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
    DATABASES["default"]["CONN_MAX_AGE"] = env.int(
        "DB_CONN_MAX_AGE", default=0 if IS_VERCEL else 600
    )
    if env.bool("DB_SSL_REQUIRE", default=False):
        DATABASES["default"].setdefault("OPTIONS", {})["sslmode"] = "require"

CACHE_URL: str = (
    env.str("CACHE_URL", default="").strip() or env.str("REDIS_URL", default="").strip()
)
CACHE_SOCKET_TIMEOUT_SECONDS: int = env.int("CACHE_SOCKET_TIMEOUT_SECONDS", default=2)
CACHES: dict[str, dict[str, Any]] = {
    "default": environ.Env.cache_url_config(CACHE_URL or "locmemcache://"),
}
if CACHES["default"].get("BACKEND") == "django_redis.cache.RedisCache":
    redis_options = CACHES["default"].setdefault("OPTIONS", {})
    redis_options.setdefault("SOCKET_CONNECT_TIMEOUT", CACHE_SOCKET_TIMEOUT_SECONDS)
    redis_options.setdefault("SOCKET_TIMEOUT", CACHE_SOCKET_TIMEOUT_SECONDS)

TASKS_BACKEND: str = env.str(
    "TASKS_BACKEND", default="django.tasks.backends.immediate.ImmediateBackend"
)
TASKS: dict[str, dict[str, Any]] = {
    "default": {"BACKEND": TASKS_BACKEND},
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
STATICFILES_DIRS = [BASE_DIR / "static" / "dist"]
MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"

CLOUDINARY_URL: str = env.str("CLOUDINARY_URL", default="")
CLOUDINARY_TIMEOUT_SECONDS: int = env.int("CLOUDINARY_TIMEOUT_SECONDS", default=15)
MAX_UPLOAD_IMAGE_BYTES: int = env.int("MAX_UPLOAD_IMAGE_BYTES", default=5242880)
MAX_REMOTE_DOWNLOAD_BYTES: int = env.int("MAX_REMOTE_DOWNLOAD_BYTES", default=10485760)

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
WHITENOISE_MAX_AGE: int = 0 if DEBUG else env.int("WHITENOISE_MAX_AGE", default=31536000)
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

RATELIMIT_ENABLE: bool = env.bool("RATELIMIT_ENABLE", default=True)
RATELIMIT_USE_CACHE: str = env.str("RATELIMIT_USE_CACHE", default="default")
RATELIMIT_VIEW = "events.views.errors.ratelimited_handler"
RATELIMIT_CONTACT: str = env.str("RATELIMIT_CONTACT", default="5/m")
RATELIMIT_RSVP: str = env.str("RATELIMIT_RSVP", default="20/m")
RATELIMIT_PAYMENT: str = env.str("RATELIMIT_PAYMENT", default="10/m")
RATELIMIT_MUTATION: str = env.str("RATELIMIT_MUTATION", default="30/m")
RATELIMIT_PROFILE: str = env.str("RATELIMIT_PROFILE", default="15/m")

ACCOUNT_RATE_LIMITS: dict[str, str] | bool = (
    {
        "login": env.str("ACCOUNT_RATELIMIT_LOGIN", default="30/m/ip"),
        "signup": env.str("ACCOUNT_RATELIMIT_SIGNUP", default="20/m/ip"),
        "reset_password": env.str("ACCOUNT_RATELIMIT_RESET_PASSWORD", default="20/m/ip,5/m/key"),
        "change_password": env.str("ACCOUNT_RATELIMIT_CHANGE_PASSWORD", default="5/m/user"),
    }
    if RATELIMIT_ENABLE
    else False
)
if DEBUG and not CACHE_URL:
    SILENCED_SYSTEM_CHECKS = ["django_ratelimit.E003", "django_ratelimit.W001"]

_MAILER_OPTION_MAP: tuple[tuple[str, str], ...] = (
    ("EMAIL_HOST", "host"),
    ("EMAIL_PORT", "port"),
    ("EMAIL_HOST_USER", "username"),
    ("EMAIL_HOST_PASSWORD", "password"),
    ("EMAIL_USE_TLS", "use_tls"),
    ("EMAIL_USE_SSL", "use_ssl"),
    ("EMAIL_TIMEOUT", "timeout"),
    ("EMAIL_FILE_PATH", "file_path"),
)


def _build_mailer_config(raw: dict[str, Any]) -> dict[str, Any]:
    """Translate django-environ email dict into a Django 6.1 MAILERS entry."""
    options: dict[str, Any] = {
        dest: raw[src] for src, dest in _MAILER_OPTION_MAP if raw.get(src) not in (None, "")
    }
    extra: dict[str, Any] = raw.get("OPTIONS") or {}
    for query_key, option_key in (("TLS", "use_tls"), ("SSL", "use_ssl")):
        if query_key in extra:
            options.setdefault(option_key, str(extra[query_key]).lower() in {"1", "true", "yes"})
    return {"BACKEND": raw["EMAIL_BACKEND"], "OPTIONS": options}


MAILERS: dict[str, dict[str, Any]] = {
    "default": _build_mailer_config(env.email("EMAIL_URL", default="consolemail://")),
}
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
FEATURED_EVENTS_LIMIT: int = env.int("FEATURED_EVENTS_LIMIT", default=6)
RECENT_PARTICIPANTS_LIMIT: int = env.int("RECENT_PARTICIPANTS_LIMIT", default=5)
TOAST_DURATION_MS: int = env.int("TOAST_DURATION_MS", default=4000)
PHONE_PLACEHOLDER: str = env.str("PHONE_PLACEHOLDER", default="+1 555-0100")

SSLCOMMERZ_STORE_ID: str = env.str("SSLCOMMERZ_STORE_ID", default="")
SSLCOMMERZ_STORE_PASS: str = env.str("SSLCOMMERZ_STORE_PASS", default="")
SSLCOMMERZ_IS_SANDBOX: bool = env.bool("SSLCOMMERZ_IS_SANDBOX", default=True)
SSLCOMMERZ_TIMEOUT_SECONDS: int = env.int("SSLCOMMERZ_TIMEOUT_SECONDS", default=15)
SSLCOMMERZ_DEFAULT_COUNTRY: str = env.str("SSLCOMMERZ_DEFAULT_COUNTRY", default="Bangladesh")
SSLCOMMERZ_DEFAULT_CITY: str = env.str("SSLCOMMERZ_DEFAULT_CITY", default="Dhaka")
SSLCOMMERZ_DEFAULT_ADDRESS: str = env.str("SSLCOMMERZ_DEFAULT_ADDRESS", default="Dhaka")
SSLCOMMERZ_DEFAULT_POSTCODE: str = env.str("SSLCOMMERZ_DEFAULT_POSTCODE", default="1000")
SSLCOMMERZ_DEFAULT_PHONE: str = env.str("SSLCOMMERZ_DEFAULT_PHONE", default="01700000000")
SSLCOMMERZ_PRODUCT_PROFILE: str = env.str("SSLCOMMERZ_PRODUCT_PROFILE", default="general")
SSLCOMMERZ_DEFAULT_CATEGORY: str = env.str("SSLCOMMERZ_DEFAULT_CATEGORY", default="Event")
SSLCOMMERZ_PRODUCT_NAME_MAX_LEN: int = env.int("SSLCOMMERZ_PRODUCT_NAME_MAX_LEN", default=250)

DEMO_ADMIN_PASSWORD: str = env.str("DEMO_ADMIN_PASSWORD", default="")
DEMO_ORGANIZER_PASSWORD: str = env.str("DEMO_ORGANIZER_PASSWORD", default="")
DEMO_PARTICIPANT_PASSWORD: str = env.str("DEMO_PARTICIPANT_PASSWORD", default="")
DEMO_IMAGE_BASE_URL: str = env.str("DEMO_IMAGE_BASE_URL", default="https://picsum.photos/seed")
DEMO_IMAGE_TIMEOUT_SECONDS: int = env.int("DEMO_IMAGE_TIMEOUT_SECONDS", default=10)
DEMO_EVENT_LOCATION: str = env.str("DEMO_EVENT_LOCATION", default="Dhaka Convention Hall")
DEMO_PAID_EVENT_PRICE: Decimal = Decimal(env.str("DEMO_PAID_EVENT_PRICE", default="99.99"))
DEMO_EMAIL_DOMAIN: str = env.str("DEMO_EMAIL_DOMAIN", default="example.com")

DJANGO_TABLES2_TEMPLATE = "partials/_table.html"

if DEBUG:
    INTERNAL_IPS = env.list("INTERNAL_IPS", default=["127.0.0.1"])

CSP_IMG_ORIGINS: list[str] = env.list("CSP_IMG_ORIGINS", default=["https://res.cloudinary.com"])
CSP_FORM_ACTION_ORIGINS: list[str] = env.list(
    "CSP_FORM_ACTION_ORIGINS",
    default=["https://sandbox.sslcommerz.com", "https://securepay.sslcommerz.com"],
)
SECURE_CSP: dict[str, list[Any]] = {
    "default-src": [CSP.SELF],
    "script-src": [CSP.SELF, CSP.NONCE],
    "style-src": [CSP.SELF, CSP.UNSAFE_INLINE] if DEBUG else [CSP.SELF],
    "img-src": [CSP.SELF, "data:", *CSP_IMG_ORIGINS],
    "connect-src": [CSP.SELF],
    "form-action": [CSP.SELF, *CSP_FORM_ACTION_ORIGINS],
    "frame-ancestors": [CSP.NONE],
}

if not DEBUG:
    SECURE_CONTENT_TYPE_NOSNIFF = True
    X_FRAME_OPTIONS = "DENY"
    SECURE_HSTS_SECONDS = env.int("SECURE_HSTS_SECONDS", default=31536000)
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_HSTS_PRELOAD = True
    SECURE_SSL_REDIRECT = env.bool("SECURE_SSL_REDIRECT", default=True)
    if env.bool("USE_PROXY_SSL_HEADER", default=IS_VERCEL):
        SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    CSRF_COOKIE_SECURE = True
    SESSION_COOKIE_SECURE = True
    SESSION_COOKIE_HTTPONLY = True
    CSRF_COOKIE_HTTPONLY = True

LOG_LEVEL: str = env.str("LOG_LEVEL", default="INFO")
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"verbose": {"format": "{levelname} {asctime} {name} {message}", "style": "{"}},
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "verbose"}},
    "root": {"handlers": ["console"], "level": LOG_LEVEL},
    "loggers": {
        "django": {"handlers": ["console"], "level": LOG_LEVEL, "propagate": False},
        "events": {"handlers": ["console"], "level": LOG_LEVEL, "propagate": False},
    },
}
