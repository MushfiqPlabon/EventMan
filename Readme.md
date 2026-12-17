# EventMan

EventMan is a Django 6.1 web application for event publishing, role-scoped category and event governance, free attendance registration, and SSLCommerz-verified ticket settlement.

## Technology Stack

- **Backend:** Python 3.14, Django 6.1 (`MAILERS`, `django.tasks`), `django-allauth`, `django-htmx`, `neapolitan`, `django-filter`, `django-tables2`, `django-cotton`, `django-ratelimit`, `django-health-check`, `django-environ`
- **Database & Cache:** SQLite (local development) / PostgreSQL (production with `SearchVector` indexing) and `LocMemCache` (local) / Redis (`django-redis`) in production
- **Media & Static Delivery:** WhiteNoise (`CompressedManifestStaticFilesStorage` from compiled `static/dist/`) and optional Cloudinary storage (`events/storage.py`)
- **Frontend:** Tailwind CSS v4 (`@tailwindcss/forms`), strict TypeScript 7.0 OOP controllers (`static/src/ts/app.ts`), HTMX 2.x, and the native HTML Popover API
- **Tooling:** `uv` / `uvx` (Python dependency, lint, type-check, and test execution) and `bun` / `bunx` (TypeScript compilation, unit tests via `happy-dom`, and CSS bundling)

## Architecture Overview

- `eventMan/`: Environment-driven Django settings (`settings.py` with Django 6.1 `MAILERS` and Vercel serverless defaults), custom error handlers and root URL routing (`urls.py`), WSGI (`application` + Vercel `app`) entrypoint, and `django-stubs` monkeypatching (`__init__.py`).
- `events/models.py`: `Category` (with `owner`), `Event`, `Payment`, and `Profile` models with SQL `CheckConstraint`s, partial `UniqueConstraint` on valid tickets, query-set full-text search, `MaxFileSizeValidator`, and class-based `ProfileProvisioner`.
- `events/services/`:
  - `attendance.py`: Atomic row-locked free RSVP toggling for upcoming published events.
  - `payments.py`: Concurrent-safe checkout session initiation, off-lock SSLCommerz verification, atomic ticket finalization, and authorized failure marking.
  - `notifications.py` & `events/tasks.py`: Header-sanitized HTML/plain-text email generation dispatched through Django 6.1 `django.tasks`.
  - `analytics.py`: Read-through cached statistics and view-counter tracking with mutation-time invalidation.
- `events/views/`: Domain-sliced class-based views (`mixins.py`, `catalog.py`, `dashboards.py` using `SingleTableMixin`/`SingleTableView`, `commerce.py`, `account.py`, `public.py`, unified `errors.py`) enforcing RBAC, ownership isolation, lazy partial loading, and `django-ratelimit`. `/health/` delegates to `django-health-check`.

## Security Controls

- **Authorization:** Fail-closed HTTP 403 mixins and `RoleService.can_manage_object` isolation on both events and categories; self-signup allows only `Participant` or `Organizer`.
- **Rate Limiting:** Configured via `RATELIMIT_*` and `ACCOUNT_RATELIMIT_*` environment variables with unified HTTP 429 handling (`events.views.errors.ratelimited_handler`).
- **Content Security Policy:** Production enforces `style-src 'self'` without `unsafe-inline` (`<meta name="htmx-config" content='{"includeIndicatorStyles": false}'>`), nonce-scoped theme initialization script, and environment-configured media/form origins.

## Local Development Setup

```bash
cp .env.example .env
# Populate SECRET_KEY, DEBUG=True, and optional service credentials in .env

bun install --frozen-lockfile
bun run build

uv sync --frozen
uv run python manage.py migrate
uv run python manage.py runserver
```

To seed non-production demo records after setting `DEMO_ADMIN_PASSWORD`, `DEMO_ORGANIZER_PASSWORD`, and `DEMO_PARTICIPANT_PASSWORD` in `.env`:

```bash
uv run python manage.py populate_demo_data
```

## Production Build

`build.sh` installs frozen JavaScript and Python runtime dependencies, compiles `static/dist/`, runs `collectstatic`, and applies database migrations:

```bash
./build.sh
```

Configure `DEBUG=False`, a high-entropy `SECRET_KEY`, `DATABASE_URL`, `CACHE_URL` (`redis://...` required for multi-worker rate limiting), `EMAIL_URL`, `SITE_BASE_URL`, and SSLCommerz credentials in the runtime environment.

## Vercel Deployment

EventMan uses Vercel's native Django WSGI integration without deprecated `builds`/`routes` blocks:

- **Runtime & Entrypoint:** `.python-version` (`3.14`), `[tool.vercel]` (`entrypoint = "eventMan.wsgi:application"`) and `[tool.vercel.scripts]` build hook in `pyproject.toml`, `eventMan/wsgi.py` (`app = application`), `vercel.json` (`"framework": "django"`), and `.vercelignore`.
- **Required External Services (Read-Only Filesystem):** Provision managed PostgreSQL (`DATABASE_URL`), Redis (`CACHE_URL`), Cloudinary (`CLOUDINARY_URL`), SMTP (`EMAIL_URL`, e.g., `smtp+tls://...`), `SITE_BASE_URL`, and `DEBUG=False`. Leave `TASKS_BACKEND` at the default `ImmediateBackend` unless an external queue worker is deployed. When `VERCEL=1`, `settings.py` automatically registers `VERCEL_URL` / `VERCEL_PROJECT_PRODUCTION_URL` in `ALLOWED_HOSTS` and `CSRF_TRUSTED_ORIGINS`, enables `SECURE_PROXY_SSL_HEADER`, and defaults `DB_CONN_MAX_AGE` to `0`.
- **Dashboard Env-Var Migration (`main` → current schema):**
  - Replace `REDIS_URL` → `CACHE_URL`
  - Replace `CLOUDINARY_CLOUD_NAME`, `CLOUDINARY_API_KEY`, `CLOUDINARY_API_SECRET` → `CLOUDINARY_URL`
  - Replace `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `EMAIL_USE_TLS` → `EMAIL_URL`
  - Remove obsolete keys: `REDIS_TOKEN`, `CLOUDINARY_ENABLED`, `FORCE_WHITENOISE`, `JWT_ACCESS_TOKEN_LIFETIME_MINUTES`, `JWT_REFRESH_TOKEN_LIFETIME_DAYS`

## Docker Deployment

The repository provides a multi-stage, non-root `Dockerfile`, `.dockerignore`, and `docker-compose.yml` with two deployment modes:

- **Default (External `DATABASE_URL` & `CACHE_URL`):** Runs one-shot `migrate` and `web` (`gunicorn` on port `8000`) against the database and cache configured in `.env`, automatically appending `localhost` and `127.0.0.1` to `ALLOWED_HOSTS` and `CSRF_TRUSTED_ORIGINS` for local access at `http://localhost:8000`:

  ```bash
  docker compose up --build -d
  docker compose ps
  ```

- **Local Bundled Services (`local` profile):** Also starts `db` (`postgres:18-alpine`) and `redis` (`redis:8-alpine`). Requires `POSTGRES_PASSWORD` in `.env`, with `DATABASE_URL` and `CACHE_URL` left blank and `DB_SSL_REQUIRE=False`:

  ```bash
  cp .env.example .env
  # Set strong unique values for SECRET_KEY and POSTGRES_PASSWORD in .env

  docker compose --profile local up --build -d
  docker compose ps
  ```

Run administrative or demo management commands inside the running `web` container:

```bash
docker compose exec web python manage.py createsuperuser
```

## Verification Gates

```bash
bun run build
bun test
uv run ruff check .
uv run mypy eventMan events conftest.py
uv run python manage.py check
uv run python manage.py check --deploy
uv run python manage.py makemigrations --check --dry-run
uv run pytest --cov=events --cov-report=term-missing
```
