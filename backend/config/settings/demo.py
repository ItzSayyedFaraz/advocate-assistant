"""Local demo without Docker: SQLite database, emails saved as files in backend/sent_emails/.

Never use in production. Run: DJANGO_SETTINGS_MODULE=config.settings.demo python manage.py runserver
"""

import os

os.environ.setdefault("DJANGO_SECRET_KEY", "demo-only-not-secret")
os.environ.setdefault("DATABASE_URL", "sqlite:///demo.sqlite3")
os.environ.setdefault("DJANGO_DEBUG", "true")

from .base import *  # noqa: E402,F401,F403

EMAIL_BACKEND = "django.core.mail.backends.filebased.EmailBackend"
EMAIL_FILE_PATH = BASE_DIR / "sent_emails"  # noqa: F405
PRIVATE_MEDIA_ROOT = BASE_DIR / "private_media"  # noqa: F405
CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
CELERY_TASK_ALWAYS_EAGER = True  # no broker needed for the demo
TOOL_JOB_RUNNER = "thread"  # PDF tools run in the background so the progress bar can be watched

# SQLite: wait for a busy database instead of failing ("database is locked") when two
# browsers write at the same time, and take the write lock at the start of each transaction.
DATABASES["default"].setdefault("OPTIONS", {}).update({"timeout": 20, "transaction_mode": "IMMEDIATE"})  # noqa: F405

# Local demo only: show the client directory (off by default until the legal review, D-084).
FEATURE_PUBLIC_DIRECTORY = env.bool("FEATURE_PUBLIC_DIRECTORY", default=True)  # noqa: F405
LIBRARY_INGEST_RUNNER = "thread"
AI_RUNNER = "thread"
PRIVACY_EXPORT_RUNNER = "thread"  # data exports (Phase 11) build in a thread: no Celery broker in the demo

# Local demo only: payments are simulated (signed test webhooks, no money), admin console without 2FA.
PAYMENTS_PROVIDER = env("PAYMENTS_PROVIDER", default="simulated")  # noqa: F405
PAYMENTS_SIMULATED_ALLOWED = True
ADMIN_CONSOLE_REQUIRE_2FA = env.bool("ADMIN_CONSOLE_REQUIRE_2FA", default=False)  # noqa: F405
