# EventMan

EventMan is a Django 6.1 event publishing, attendance coordination, and SSLCommerz-verified ticketing platform built with server-rendered templates, HTMX 2.x partials, Tailwind CSS v4, strict TypeScript 7.0 controllers, and a three-theme Liquid Glass interface (`Light`, `Dark`, and `Neon`).

## Table of Contents

- [Demo Accounts & Seeding](#demo-accounts--seeding)
- [System Architecture](#system-architecture)
- [Domain Data Model](#domain-data-model)
- [Paid Ticket Settlement Flow](#paid-ticket-settlement-flow)
- [Route & Access Map](#route--access-map)
- [Technology Stack & Project Structure](#technology-stack--project-structure)
- [Security Controls](#security-controls)
- [Local Development Setup](#local-development-setup)
- [Docker Deployment](#docker-deployment)
- [Production Build & Vercel Deployment](#production-build--vercel-deployment)
- [Verification Gates](#verification-gates)

## Demo Accounts & Seeding

The repository ships with an idempotent seeding command (`populate_demo_data`) driven by environment variables (`DEMO_ADMIN_PASSWORD`, `DEMO_ORGANIZER_PASSWORD`, `DEMO_PARTICIPANT_PASSWORD`). Zero passwords are hardcoded in application source code.

### Demo Credentials (Non-Production / Staging)

| Role | Username | Password | Email | Default Dashboard | Key Capabilities |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Admin** | `admin` | `admin1234` | `admin@example.com` | `/dashboard/admin/` | Full platform revenue & payment ledger, participant directory, manage any event or category |
| **Organizer** | `organizer` | `organizer1234` | `alice@example.com` | `/dashboard/organizer/` | Create/edit/delete own events and categories, monitor organizer revenue & ticket sales |
| **Participant** | `participant` | `participant1234` | `charlie@example.com` | `/dashboard/participant/` | Browse/search events, free RSVP toggle, SSLCommerz paid checkout, profile & receipts |

> **Security Notice:** These credentials are for local evaluation and staging/preview demos only. Rotate or remove demo accounts before exposing a real production deployment.

### Seeded Records

Running `populate_demo_data` provisions:

- **Users (3):** `admin` (superuser), `organizer` (`Organizer` group), and `participant` (`Participant` group), each with a profile avatar fetched from `picsum.photos`.
- **Categories (4):** `Conference`, `Workshop`, `Concert`, and `Meetup` (owned by `organizer`).
- **Events (2 published):**
  - `Future Tech Summit` (`Conference`, `BDT 99.99`, `1` ticket sold)
  - `Free Community Meetup` (`Meetup`, free `BDT 0.00`, `1` RSVP participant)
- **Payments (1):** `1` `VALID` payment on `Future Tech Summit` for `participant`.

### Seeding Commands

```bash
# Local development (DEBUG=True in .env, reads DEMO_*_PASSWORD from .env or shell)
DEMO_ADMIN_PASSWORD=admin1234 DEMO_ORGANIZER_PASSWORD=organizer1234 DEMO_PARTICIPANT_PASSWORD=participant1234 \
  uv run python manage.py populate_demo_data

# Staging / preview when DEBUG=False (requires explicit --allow-production guard)
DEMO_ADMIN_PASSWORD=admin1234 DEMO_ORGANIZER_PASSWORD=organizer1234 DEMO_PARTICIPANT_PASSWORD=participant1234 \
  uv run python manage.py populate_demo_data --allow-production

# Offline seeding without fetching remote picsum.photos images
uv run python manage.py populate_demo_data --skip-images
```

## System Architecture

```mermaid
flowchart LR
    Client["Browser (HTML, HTMX 2.x, Tailwind CSS v4, TypeScript)"]
    Edge["Django 6.1 WSGI + WhiteNoise + CSP + RateLimit"]

    subgraph App["Application Layer"]
        Views["Views (Catalog, Dashboards, Commerce, Allauth)"]
        Services["Services (Attendance, Payments, Analytics, Notifications)"]
        Tasks["django.tasks (Email Dispatch)"]
    end

    subgraph Data["Data & External Services"]
        DB["PostgreSQL (SearchVector) / SQLite"]
        Cache["Redis (CACHE_URL / REDIS_URL) / LocMemCache"]
        Media["Cloudinary / Local Media Storage"]
        Gateway["SSLCommerz Payment Gateway"]
        Mailer["SMTP Mailer (Django 6.1 MAILERS)"]
    end

    Client -->|"HTTPS / HTMX Partials"| Edge
    Edge --> Views
    Views --> Services
    Services -->|"Atomic Transactions"| DB
    Services -->|"Stats & View Counters"| Cache
    Services -->|"Image Uploads"| Media
    Services -->|"Session Init & Validation"| Gateway
    Services -->|"Enqueue Receipt / Contact"| Tasks
    Tasks --> Mailer
```

## Domain Data Model

```mermaid
erDiagram
    USER ||--|| PROFILE : "provisioned via post_save"
    USER ||--o{ CATEGORY : "owns"
    USER ||--o{ EVENT : "organizes"
    CATEGORY ||--o{ EVENT : "categorizes"
    USER }o--o{ EVENT : "attends (participants)"
    USER ||--o{ PAYMENT : "initiates"
    EVENT ||--o{ PAYMENT : "billed for"

    USER {
        int id PK
        string username
        string email
        bool is_superuser
    }
    PROFILE {
        int id PK
        int user_id FK
        string profile_picture
        string phone_number
    }
    CATEGORY {
        int id PK
        string name UK
        int owner_id FK
    }
    EVENT {
        int id PK
        string name
        date date
        time time
        string location
        string status
        decimal ticket_price
        int tickets_sold
        int category_id FK
        int organizer_id FK
    }
    PAYMENT {
        int id PK
        int user_id FK
        int event_id FK
        decimal amount
        string currency
        string transaction_id UK
        string gateway_val_id
        string status
    }
```

Database-level integrity constraints in [events/models.py](events/models.py):

- `event_ticket_price_non_negative`: `ticket_price >= 0.00`
- `payment_amount_positive`: `amount >= 0.01`
- `unique_valid_payment_per_user_event`: Partial `UniqueConstraint` ensuring at most one `VALID` payment per `(user, event)` pair

## Paid Ticket Settlement Flow

```mermaid
sequenceDiagram
    actor Participant
    participant Service as PaymentService
    participant DB as PostgreSQL
    participant Gateway as SSLCommerz Gateway
    participant Tasks as django.tasks / Mailer

    Participant->>Service: POST /events/{pk}/pay/
    Service->>DB: select_for_update() on Event
    DB-->>Service: Lock upcoming paid event & verify no valid ticket
    Service->>DB: Mark prior PENDING payments FAILED & create PENDING Payment
    Service->>Gateway: Create hosted checkout session (off DB lock)
    Gateway-->>Participant: Redirect to SSLCommerz hosted checkout
    Participant->>Gateway: Complete card / MFS payment
    Gateway-->>Service: Callback / IPN POST (/payments/success/ or /payments/ipn/)
    Service->>Gateway: Validate transaction off DB lock (val_id, amount, currency)
    Gateway-->>Service: Verified VALID status
    Service->>DB: Atomic lock -> set Payment VALID, increment tickets_sold + 1, add participant
    Service->>Tasks: Invalidate cached analytics & enqueue HTML/text receipt email
    Tasks-->>Participant: Confirmation email + payment success view
```

## Route & Access Map

| Route | Purpose | Required Role |
| :--- | :--- | :--- |
| `/` | Landing hero, live-polling stats snapshot, featured upcoming events | Public |
| `/events/` | Paginated event catalog with search, category pills, and date filters (HTMX) | Public |
| `/events/<pk>/` | Event detail page with live view counter and RSVP / ticket status | Public |
| `/categories/` | Category directory with organizer/admin management actions | Public (`GET`) / Owner or Admin (create/edit/delete) |
| `/events/<pk>/rsvp/` | Atomic free RSVP toggle with optimistic UI feedback | Authenticated |
| `/events/<pk>/checkout/` & `/events/<pk>/pay/` | Paid admission checkout summary and SSLCommerz session initiation | Authenticated |
| `/dashboard/` | Role-aware redirect to Participant, Organizer, or Admin dashboard | Authenticated |
| `/dashboard/participant/` | Upcoming schedule, active RSVPs, and payment receipt ledger | Authenticated |
| `/dashboard/organizer/` | Organizer revenue, ticket count, and managed events table (`django-tables2`) | Organizer or Admin |
| `/dashboard/admin/` | Platform-wide revenue, totals, and verified payment ledger | Admin (superuser) |
| `/participants/` | Sortable directory of participants and event counts | Admin or Organizer |
| `/profile/` & `/profile/edit/` | User profile, Cloudinary avatar, and contact preferences | Authenticated |
| `/contact/` | Contact inquiry form dispatched via `django.tasks` | Public (rate-limited) |
| `/health/?format=json` | Database and cache readiness probe (`django-health-check`) | Public |

## Technology Stack & Project Structure

- **Backend:** Python 3.14, Django 6.1 (`MAILERS`, `django.tasks`), `django-allauth`, `django-htmx`, `neapolitan`, `django-filter`, `django-tables2`, `django-cotton`, `django-ratelimit`, `django-health-check`, `django-environ`, `gunicorn`
- **Database & Cache:** SQLite (local dev) / PostgreSQL 18 (production with `SearchVector` full-text indexing) and `LocMemCache` (local) / Redis 8 (`django-redis` via `CACHE_URL` or `REDIS_URL`) in production
- **Media & Static Delivery:** WhiteNoise (`CompressedManifestStaticFilesStorage` from compiled `static/dist/`) and optional Cloudinary storage ([events/storage.py](events/storage.py))
- **Frontend & Theming:** Tailwind CSS v4 (`@tailwindcss/forms`), strict TypeScript 7.0 OOP controllers ([app.ts](static/src/ts/app.ts)), HTMX 2.x, native HTML Popover API, and a three-theme Liquid Glass material system (`Light`, `Dark`, and `Neon`)
- **Tooling:** `uv` (Python dependency, lint, strict type-checking, and test execution) and `bun@1.4.5` (TypeScript compilation, `happy-dom` unit tests, and CSS bundling)

```text
EventMan/
├── eventMan/                  # Settings (DJANGO_SETTINGS_MODULE), URLs, WSGI (application + Vercel app)
├── events/
│   ├── management/commands/   # populate_demo_data command
│   ├── migrations/            # Schema and constraint migrations
│   ├── services/              # attendance, payments, analytics, notifications
│   ├── tests/                 # pytest suite (isolated sqlite + locmemcache test plugin)
│   ├── views/                 # Domain-sliced CBVs: public, catalog, commerce, dashboards, account, errors
│   ├── filters.py             # django-filter FilterSet
│   ├── forms.py               # ModelForms, allauth signup role form, contact form
│   ├── models.py              # Category, Event, Payment, Profile, ProfileProvisioner
│   ├── permissions.py         # UserRole, RoleService, fail-closed CBV mixins
│   ├── storage.py             # Hardened CloudinaryMediaStorage
│   ├── tables.py              # django-tables2 definitions
│   └── tasks.py               # Django 6.1 django.tasks email worker wrappers
├── static/
│   ├── src/                   # input.css (Tailwind v4 + theme tokens) & strict TypeScript sources
│   └── dist/                  # Compiled app.js, output.css, self-hosted woff2 fonts
├── templates/                 # cotton/ primitives, dashboards/, events/, account/, allauth/, partials/
├── Dockerfile                 # Multi-stage non-root build (bun + uv + python:3.14-slim + gunicorn)
├── docker-compose.yml         # External DB/Redis by default; bundled db + redis via --profile local
├── build.sh                   # Unified production build + collectstatic + migrate script
├── pyproject.toml             # uv dependencies, ruff (CC <= 6), mypy strict, pytest, Vercel entrypoint
└── vercel.json                # Native Vercel Django WSGI configuration
```

## Security Controls

- **Authorization:** Fail-closed HTTP 403 mixins and `RoleService.can_manage_object` ownership isolation on both events and categories; self-signup restricts role selection to `Participant` or `Organizer`.
- **Rate Limiting:** Configured via `RATELIMIT_*` and `ACCOUNT_RATELIMIT_*` environment variables with unified HTTP 429 handling ([ratelimited_handler](events/views/errors.py)).
- **Content Security Policy:** Production enforces `default-src 'self'` and `style-src 'self'` without `unsafe-inline` (`<meta name="htmx-config" content='{"includeIndicatorStyles": false}'>`), nonce-scoped theme initialization, and env-configured media/form origins.
- **Concurrency Integrity:** Row-level `select_for_update()` locks protect free RSVPs and pending payment creation, while SSLCommerz HTTP initiation and validation execute outside database locks.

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

### Local Production-Mode Testing (`DEBUG=False` with Gunicorn over HTTPS)

Modern browsers (including Chrome HTTPS-First mode) frequently reject plain HTTP on `localhost`. To verify production settings (`DEBUG=False`, WhiteNoise manifest static files, strict CSP, and Gunicorn gthread workers) locally with HTTPS:

```bash
openssl req -x509 -newkey rsa:2048 -keyout /tmp/dev.key -out /tmp/dev.crt -days 7 -nodes \
  -subj "/CN=localhost" -addext "subjectAltName=DNS:localhost,IP:127.0.0.1"

uv run python manage.py collectstatic --noinput

ALLOWED_HOSTS=localhost,127.0.0.1 CSRF_TRUSTED_ORIGINS=https://localhost:8000,https://127.0.0.1:8000 \
  SECURE_HSTS_SECONDS=0 uv run gunicorn eventMan.wsgi:application \
  --bind 127.0.0.1:8000 --workers 2 --threads 4 \
  --certfile /tmp/dev.crt --keyfile /tmp/dev.key
```

Open `https://localhost:8000` (`SECURE_HSTS_SECONDS=0` avoids pinning HSTS on `localhost` while keeping `DEBUG=False` active).

## Docker Deployment

The repository provides a multi-stage, non-root [Dockerfile](Dockerfile), [.dockerignore](.dockerignore), and [docker-compose.yml](docker-compose.yml) with two deployment modes:

- **Default (External `DATABASE_URL` & `CACHE_URL`/`REDIS_URL`):** Runs one-shot `migrate` and `web` (`gunicorn` on port `8000`) against the database and cache configured in `.env`, automatically appending `localhost` and `127.0.0.1` to `ALLOWED_HOSTS` and `CSRF_TRUSTED_ORIGINS` for local access at `http://localhost:8000`:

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

Run administrative or seeding commands inside the running `web` container:

```bash
docker compose exec web python manage.py createsuperuser
```

## Production Build & Vercel Deployment

`build.sh` installs frozen JavaScript and Python runtime dependencies, compiles `static/dist/`, runs `collectstatic`, and applies database migrations:

```bash
./build.sh
```

EventMan uses Vercel's native Django WSGI integration without deprecated `builds`/`routes` blocks:

- **Runtime & Entrypoint:** `.python-version` (`3.14`), `[tool.vercel]` (`entrypoint = "eventMan.wsgi:application"`) and `[tool.vercel.scripts]` build hook in [pyproject.toml](pyproject.toml), [wsgi.py](eventMan/wsgi.py) (`app = application`), [vercel.json](vercel.json) (`"framework": "django"`), and `.vercelignore`.
- **Required External Services (Read-Only Filesystem):** Provision managed PostgreSQL (`DATABASE_URL`), Redis (`CACHE_URL` or `REDIS_URL` required for multi-worker rate limiting), Cloudinary (`CLOUDINARY_URL`), SMTP (`EMAIL_URL`, e.g., `smtp+tls://...`), single-origin `SITE_BASE_URL` (for email links), and `DEBUG=False`. Leave `TASKS_BACKEND` at the default `ImmediateBackend` unless an external queue worker is deployed. When `VERCEL=1`, `settings.py` automatically registers `VERCEL_URL` / `VERCEL_PROJECT_PRODUCTION_URL` in `ALLOWED_HOSTS` and `CSRF_TRUSTED_ORIGINS`, enables `SECURE_PROXY_SSL_HEADER`, and defaults `DB_CONN_MAX_AGE` to `0`.
- **Dashboard Env-Var Migration (`main` → current schema):**
  - Replace `CLOUDINARY_CLOUD_NAME`, `CLOUDINARY_API_KEY`, `CLOUDINARY_API_SECRET` → `CLOUDINARY_URL`
  - Replace `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `EMAIL_USE_TLS` → `EMAIL_URL`
  - Remove obsolete keys: `REDIS_TOKEN`, `CLOUDINARY_ENABLED`, `FORCE_WHITENOISE`, `JWT_ACCESS_TOKEN_LIFETIME_MINUTES`, `JWT_REFRESH_TOKEN_LIFETIME_DAYS`

## Verification Gates

```bash
bunx @biomejs/biome check
bun run build
bun test
uv run ruff check .
uv run ruff format --check .
uv run mypy eventMan events conftest.py
uv run python manage.py check
uv run python manage.py check --deploy
uv run python manage.py makemigrations --check --dry-run
uv run pytest --cov=events --cov-report=term-missing
```
