#!/usr/bin/env bash
set -euo pipefail

bun install --frozen-lockfile
bun run build

uv sync --frozen --no-dev
uv run python manage.py collectstatic --noinput
uv run python manage.py migrate --noinput
