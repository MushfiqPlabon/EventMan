"""Tests for Vercel WSGI entrypoint, serverless host/SSL defaults, and JSON validity."""

from __future__ import annotations

import importlib.util
import json
import tomllib
from pathlib import Path
from typing import TYPE_CHECKING, Any

from eventMan.wsgi import app, application

if TYPE_CHECKING:
    from pytest import MonkeyPatch


def _load_isolated_settings() -> dict[str, Any]:
    """Evaluate eventMan/settings.py in an isolated namespace without mutating live settings."""
    settings_path = Path(__file__).resolve().parents[2] / "eventMan" / "settings.py"
    spec = importlib.util.spec_from_file_location("_test_vercel_settings", settings_path)
    if spec is None or spec.loader is None:
        raise RuntimeError("Unable to load settings spec")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return vars(module)


def test_wsgi_exports_vercel_app_callable() -> None:
    assert callable(app)
    assert app is application


def test_vercel_json_is_valid_without_deprecated_keys() -> None:
    vercel_config = json.loads(
        (Path(__file__).resolve().parents[2] / "vercel.json").read_text(encoding="utf-8")
    )
    assert "builds" not in vercel_config
    assert "routes" not in vercel_config
    assert "installCommand" not in vercel_config
    assert vercel_config["framework"] == "django"


def test_vercelignore_keeps_frontend_sources() -> None:
    ignored = {
        line.strip().rstrip("/")
        for line in (Path(__file__).resolve().parents[2] / ".vercelignore")
        .read_text(encoding="utf-8")
        .splitlines()
        if line.strip() and not line.strip().startswith("#")
    }
    assert "static/src" not in ignored


def test_vercel_build_pins_bun_version_matching_lockfile() -> None:
    root = Path(__file__).resolve().parents[2]
    pyproject = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    pkg = json.loads((root / "package.json").read_text(encoding="utf-8"))

    vercel_cfg = pyproject["tool"]["vercel"]
    assert vercel_cfg["entrypoint"] == "eventMan.wsgi:application"
    build_cmd = vercel_cfg["scripts"]["build"]
    assert "bunx bun@1.4.5 install --frozen-lockfile" in build_cmd
    assert "rm -rf node_modules" in build_cmd
    assert pkg["packageManager"] == "bun@1.4.5"


def test_vercel_env_hardens_hosts_proxy_headers_pooling_and_mailers(
    monkeypatch: MonkeyPatch,
) -> None:
    monkeypatch.setenv("SECRET_KEY", "test-vercel-secret-key-with-sufficient-entropy-12345")
    monkeypatch.setenv("DEBUG", "False")
    monkeypatch.setenv("VERCEL", "1")
    monkeypatch.setenv("VERCEL_URL", "https://preview.vercel.app/")
    monkeypatch.setenv("VERCEL_PROJECT_PRODUCTION_URL", "prod.vercel.app")
    monkeypatch.setenv("DATABASE_URL", "postgres://user:pass@localhost:5432/eventman")
    monkeypatch.setenv("CACHE_URL", "redis://127.0.0.1:6379/1")
    monkeypatch.setenv("EMAIL_URL", "smtp+tls://user:pass@mail.example.com:587")

    loaded = _load_isolated_settings()

    assert loaded["IS_VERCEL"] is True
    assert "preview.vercel.app" in loaded["ALLOWED_HOSTS"]
    assert "prod.vercel.app" in loaded["ALLOWED_HOSTS"]
    assert "*" not in loaded["ALLOWED_HOSTS"]
    assert "https://preview.vercel.app" in loaded["CSRF_TRUSTED_ORIGINS"]
    assert "https://prod.vercel.app" in loaded["CSRF_TRUSTED_ORIGINS"]
    assert loaded["SECURE_PROXY_SSL_HEADER"] == ("HTTP_X_FORWARDED_PROTO", "https")
    assert loaded["DATABASES"]["default"]["CONN_MAX_AGE"] == 0
    assert loaded["MAILERS"]["default"]["OPTIONS"]["use_tls"] is True
    assert "ASGI_APPLICATION" not in loaded
    assert not (Path(__file__).resolve().parents[2] / "eventMan" / "asgi.py").exists()
    assert loaded["CACHES"]["default"]["OPTIONS"]["SOCKET_CONNECT_TIMEOUT"] == 2
    assert loaded["CACHES"]["default"]["OPTIONS"]["SOCKET_TIMEOUT"] == 2


def test_vercel_redis_url_fallback_configures_django_redis(monkeypatch: MonkeyPatch) -> None:
    monkeypatch.setenv("SECRET_KEY", "test-vercel-secret-key-with-sufficient-entropy-12345")
    monkeypatch.setenv("DEBUG", "False")
    monkeypatch.setenv("DATABASE_URL", "postgres://user:pass@localhost:5432/eventman")
    monkeypatch.setenv("CACHE_URL", "")
    monkeypatch.setenv("REDIS_URL", "rediss://default:token@example.upstash.io:6379")

    loaded = _load_isolated_settings()

    assert loaded["CACHE_URL"] == "rediss://default:token@example.upstash.io:6379"
    cache_cfg = loaded["CACHES"]["default"]
    assert cache_cfg["BACKEND"] == "django_redis.cache.RedisCache"
    assert cache_cfg["LOCATION"] == "rediss://default:token@example.upstash.io:6379"
    assert cache_cfg["OPTIONS"]["SOCKET_CONNECT_TIMEOUT"] == 2
    assert cache_cfg["OPTIONS"]["SOCKET_TIMEOUT"] == 2
