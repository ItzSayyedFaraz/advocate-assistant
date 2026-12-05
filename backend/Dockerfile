# Two targets from one file (D-139):
#   docker build --target dev  ./backend   -> local development (runserver, test tools)
#   docker build --target prod ./backend   -> production (gunicorn, runtime packages only)
FROM python:3.12-slim AS base

ENV PLAYWRIGHT_BROWSERS_PATH=/ms-playwright \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# Tesseract OCR with Marathi, Hindi and English (Phase 5, D-077); PostgreSQL client for
# `manage.py backup` / `restore` (pg_dump, pg_restore; Phase 11, D-138).
RUN apt-get update \
    && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-mar tesseract-ocr-hin postgresql-client \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt ./
# Chromium renders PDFs with correct Marathi/Hindi shaping (receipts, exports, invoices).
RUN pip install -r requirements.txt \
    && python -m playwright install --with-deps chromium \
    && useradd --create-home --uid 10001 appuser \
    && mkdir -p /app/private_media /app/logs /app/staticfiles /backups \
    && chown -R appuser /app /backups /ms-playwright

# ---------------------------------------------------------------------------- development
FROM base AS dev
COPY requirements-dev.txt ./
RUN pip install -r requirements-dev.txt
COPY --chown=appuser . .
USER appuser
EXPOSE 8000
CMD ["python", "manage.py", "runserver", "0.0.0.0:8000"]

# ---------------------------------------------------------------------------- production
FROM base AS prod
ENV DJANGO_SETTINGS_MODULE=config.settings.prod
COPY --chown=appuser . .
# Static files for the Django admin pages only (the app itself is the React build served by Caddy).
RUN DJANGO_SECRET_KEY=build-only-placeholder-not-used-at-runtime-0000000000000000000 \
    DATABASE_URL=sqlite:////tmp/build.sqlite3 DJANGO_SETTINGS_MODULE=config.settings.base \
    python manage.py collectstatic --noinput
USER appuser
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
    CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/v1/reference/courts/', timeout=4).status == 200 else 1)"
# 3 workers suit a 2-4 GB VM; raise with WEB_CONCURRENCY. --forwarded-allow-ips: only Caddy talks to us.
CMD ["sh", "-c", "if [ -d /app/staticfiles-shared ]; then cp -r /app/staticfiles/. /app/staticfiles-shared/; fi; exec gunicorn config.wsgi:application --bind 0.0.0.0:8000 --workers ${WEB_CONCURRENCY:-3} --timeout 120 --max-requests 1000 --max-requests-jitter 100 --forwarded-allow-ips='*' --access-logfile - --error-logfile -"]
