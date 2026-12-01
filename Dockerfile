# syntax=docker/dockerfile:1

FROM oven/bun:1.4-slim AS frontend-builder

WORKDIR /app
COPY package.json bun.lock tsconfig.json ./
RUN --mount=type=cache,target=/root/.bun/install/cache bun install --frozen-lockfile

COPY static/src ./static/src
COPY templates ./templates
COPY events ./events
RUN bun run build


FROM python:3.14-slim AS python-builder

COPY --from=ghcr.io/astral-sh/uv:0.13 /uv /uvx /bin/
WORKDIR /app

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never

RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --frozen --no-dev


FROM python:3.14-slim AS runtime

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/app/.venv/bin:$PATH" \
    DJANGO_SETTINGS_MODULE="eventMan.settings" \
    PORT="8000" \
    GUNICORN_WORKERS="2" \
    GUNICORN_THREADS="4" \
    GUNICORN_TIMEOUT="60"

RUN groupadd --gid 10001 appgroup \
    && useradd --uid 10001 --gid appgroup --no-create-home --shell /usr/sbin/nologin appuser

COPY --from=python-builder --chown=appuser:appgroup /app/.venv /app/.venv
COPY --chown=appuser:appgroup manage.py ./
COPY --chown=appuser:appgroup eventMan ./eventMan
COPY --chown=appuser:appgroup events ./events
COPY --chown=appuser:appgroup templates ./templates
COPY --from=frontend-builder --chown=appuser:appgroup /app/static/dist ./static/dist

RUN mkdir -p /app/staticfiles /app/media \
    && SECRET_KEY="build-only-collectstatic-placeholder-not-used-at-runtime" \
       DEBUG=False \
       python manage.py collectstatic --noinput --clear \
    && chown -R appuser:appgroup /app/staticfiles /app/media

USER appuser

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD ["python", "-c", "import os, urllib.request; host = os.environ.get('ALLOWED_HOSTS', 'localhost').split(',')[0].strip().lstrip('.') or 'localhost'; req = urllib.request.Request(f'http://127.0.0.1:{os.environ.get(\"PORT\", \"8000\")}/health/?format=json', headers={'Host': host, 'X-Forwarded-Proto': 'https'}); urllib.request.urlopen(req, timeout=3)"]

CMD ["sh", "-c", "exec gunicorn eventMan.wsgi:application --bind 0.0.0.0:${PORT:-8000} --workers ${GUNICORN_WORKERS:-2} --threads ${GUNICORN_THREADS:-4} --timeout ${GUNICORN_TIMEOUT:-60} --access-logfile - --error-logfile -"]
