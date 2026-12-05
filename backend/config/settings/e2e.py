"""Settings for Playwright end-to-end runs: real Django, SQLite, emails written to files.

Never use in production.
"""

import os

os.environ.setdefault("DJANGO_SECRET_KEY", "e2e-only-not-secret")
os.environ.setdefault("DATABASE_URL", "sqlite:///e2e.sqlite3")
os.environ.setdefault("DJANGO_DEBUG", "true")

from .base import *  # noqa: E402,F401,F403

EMAIL_BACKEND = "django.core.mail.backends.filebased.EmailBackend"
EMAIL_FILE_PATH = BASE_DIR / ".e2e_emails"  # noqa: F405
PRIVATE_MEDIA_ROOT = BASE_DIR / ".e2e_private_media"  # noqa: F405
CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
REST_FRAMEWORK = {
    **REST_FRAMEWORK,  # noqa: F405
    "DEFAULT_THROTTLE_RATES": {
        "auth": "1000/min",
        "triage": "1000/min",
        "library_search": "1000/min",
        "ai_ask": "1000/min",
        "forum_write": "1000/min",
    },
}  # noqa: F405
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]

# SQLite: wait for a busy database instead of failing ("database is locked") when two
# browsers write at the same time, and take the write lock at the start of each transaction.
DATABASES["default"].setdefault("OPTIONS", {}).update({"timeout": 20, "transaction_mode": "IMMEDIATE"})  # noqa: F405

# PDF tools run in a background thread (no Celery broker in e2e runs).
TOOL_JOB_RUNNER = "thread"

# The client door is tested end to end (it stays off by default everywhere else).
FEATURE_PUBLIC_DIRECTORY = True
LIBRARY_INGEST_RUNNER = "thread"
AI_RUNNER = "thread"
PRIVACY_EXPORT_RUNNER = "thread"
PAYMENTS_PROVIDER = "simulated"
PAYMENTS_SIMULATED_ALLOWED = True
SUBSCRIPTIONS_ENFORCE_LIMITS = False
ADMIN_CONSOLE_REQUIRE_2FA = False
