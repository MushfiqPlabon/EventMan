# EventMan

EventMan is a Django 6.0 web application for event publishing, role-scoped category and event governance, free attendance registration, and SSLCommerz-verified ticket settlement.

## Technology Stack

- **Backend:** Python 3.12+, Django 6.0, `django-allauth`, `django-htmx`, `neapolitan`, `django-filter`, `django-tables2`, `django-cotton`, `django-ratelimit`, `django-health-check`, `django-environ`, `django.tasks`
- **Database & Cache:** SQLite (local development) / PostgreSQL (production with `SearchVector` indexing) and `LocMemCache` (local) / Redis (`django-redis`) in production
- **Media & Static Delivery:** WhiteNoise (compiled static assets in `static/dist/`) and optional Cloudinary storage (`events/storage.py`)
- **Frontend:** Tailwind CSS v4 (`@tailwindcss/forms`), strict TypeScript OOP controllers (`static/src/ts/app.ts`), HTMX 2.x, and the native HTML Popover API
- **Tooling:** `uv` / `uvx` (Python dependency, lint, type-check, and test execution) and `bun` / `bunx` (TypeScript compilation, unit tests via `happy-dom`, and CSS bundling)

## Architecture Overview

- `eventMan/`: Environment-driven Django settings (`settings.py`), custom error handlers and root URL routing (`urls.py`), WSGI/ASGI entrypoints, and `django-stubs` monkeypatching (`__init__.py`).
- `events/models.py`: `Category` (with `owner`), `Event`, `Payment`, and `Profile` models with SQL `CheckConstraint`s, partial `UniqueConstraint` on valid tickets, query-set full-text search, `MaxFileSizeValidator`, and class-based `ProfileProvisioner`.
- `events/services/`:
  - `attendance.py`: Atomic row-locked free RSVP toggling for upcoming published events.
  - `payments.py`: Concurrent-safe checkout session initiation, off-lock SSLCommerz verification, atomic ticket finalization, and authorized failure marking.
  - `notifications.py` & `events/tasks.py`: Header-sanitized HTML/plain-text email generation dispatched through Django 6.0 `django.tasks`.
  - `analytics.py`: Read-through cached statistics and view-counter tracking with mutation-time invalidation.
- `events/views/`: Domain-sliced class-based views (`mixins.py`, `catalog.py`, `dashboards.py` using `SingleTableMixin`/`SingleTableView`, `commerce.py`, `account.py`, `public.py`, unified `errors.py`) enforcing RBAC, ownership isolation, lazy partial loading, and `django-ratelimit`. `/health/` delegates to `django-health-check`.

## Security Controls

- **Authorization:** Fail-closed HTTP 403 mixins and `RoleService.can_manage_object` isolation on both events and categories; self-signup allows only `Participant` or `Organizer`.
- **Rate Limiting:** Configured via `RATELIMIT_*` and `ACCOUNT_RATE_LIMITS` environment variables with unified HTTP 429 handling (`events.views.errors.ratelimited_handler`).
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

Configure `DEBUG=False`, a high-entropy `SECRET_KEY`, `DATABASE_URL`, `CACHE_URL` (`redis://...` required for multi-worker rate limiting), email settings, and SSLCommerz credentials in the runtime environment.

## Verification Gates

```bash
bun run build
bun test
uv run ruff check .
uv run mypy eventMan events conftest.py
uv run python manage.py check
uv run python manage.py makemigrations --check --dry-run
uv run pytest --cov=events --cov-report=term-missing
```
