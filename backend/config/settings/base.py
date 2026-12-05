"""Base settings shared by every environment.

All secrets and environment-specific values come from environment variables
(see /.env.example). Nothing secret is committed.
"""

from pathlib import Path

import environ
from celery.schedules import crontab

BASE_DIR = Path(__file__).resolve().parent.parent.parent  # /backend

env = environ.Env(
    DJANGO_DEBUG=(bool, False),
    DJANGO_ALLOWED_HOSTS=(list, ["localhost", "127.0.0.1"]),
    FEATURE_PUBLIC_DIRECTORY=(bool, False),
)
# Read a local .env if present (repo root first, then backend/).
for candidate in (BASE_DIR.parent / ".env", BASE_DIR / ".env"):
    if candidate.exists():
        environ.Env.read_env(str(candidate))
        break

SECRET_KEY = env("DJANGO_SECRET_KEY")
DEBUG = env("DJANGO_DEBUG")
ALLOWED_HOSTS = env("DJANGO_ALLOWED_HOSTS")
CSRF_TRUSTED_ORIGINS = env.list("DJANGO_CSRF_TRUSTED_ORIGINS", default=["http://localhost:5173"])

APP_VERSION = env("APP_VERSION", default="0.0.0-phase0")

DJANGO_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.postgres",
]
THIRD_PARTY_APPS = [
    "rest_framework",
    "drf_spectacular",
]
# One Django app per product module (see docs/ARCHITECTURE.md).
LOCAL_APPS = [
    "apps.core",
    "apps.accounts",
    "apps.chambers",
    "apps.audit",
    "apps.clients",
    "apps.cases",
    "apps.hearings",
    "apps.reminders",
    "apps.notifications",
    "apps.tasks",
    "apps.reviews",
    "apps.documents",
    "apps.drafting",
    "apps.utilities",
    "apps.directory",
    "apps.appointments",
    "apps.chat",
    "apps.library",
    "apps.ai_assistant",
    "apps.forum",
    "apps.subscriptions",
    "apps.adminconsole",
    "apps.privacy",
]
INSTALLED_APPS = DJANGO_APPS + THIRD_PARTY_APPS + LOCAL_APPS

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.locale.LocaleMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "apps.privacy.middleware.DeletionPendingMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

# --- Database: PostgreSQL + pgvector (Docker). ---------------------------
DATABASES = {"default": env.db("DATABASE_URL")}
DATABASES["default"]["ATOMIC_REQUESTS"] = True
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
AUTH_USER_MODEL = "accounts.User"

# --- Passwords --------------------------------------------------------------
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 10}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# --- Language & time (India) -----------------------------------------------
LANGUAGE_CODE = "en"
LANGUAGES = [("en", "English"), ("mr", "मराठी"), ("hi", "हिन्दी")]
LOCALE_PATHS = [BASE_DIR / "locale"]
TIME_ZONE = "Asia/Kolkata"
USE_I18N = True
USE_TZ = True

# --- Static & media ---------------------------------------------------------
STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
# Private files: local disk now, MinIO/S3 adapter from Phase 4. Never served publicly.
MEDIA_ROOT = Path(env("MEDIA_ROOT", default=str(BASE_DIR / "media")))

# --- Security defaults ------------------------------------------------------
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Lax"
X_FRAME_OPTIONS = "DENY"
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"

# --- REST API ---------------------------------------------------------------
REST_FRAMEWORK = {
    # Secure by default: every endpoint requires login unless it opts out.
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_AUTHENTICATION_CLASSES": ["rest_framework.authentication.SessionAuthentication"],
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.PageNumberPagination",
    "PAGE_SIZE": 25,
    "DEFAULT_THROTTLE_RATES": {
        "auth": "20/min",  # login, signup, reset, verification, invite lookup (per IP)
        "triage": "60/hour",  # "describe your problem" suggestions (per IP / user)
        "library_search": "120/min",  # research library search (per user)
        "ai_ask": "30/hour",  # AI assistant questions (per user)
        "forum_write": "60/hour",  # forum discussions, comments, reasons, reports (per user)
    },
    "EXCEPTION_HANDLER": "apps.core.exceptions.api_exception_handler",
}
SPECTACULAR_SETTINGS = {
    "TITLE": "Advocate Assistant API",
    "DESCRIPTION": "API for the Advocate Assistant platform.",
    "VERSION": APP_VERSION,
    "SERVE_INCLUDE_SCHEMA": False,
    "ENUM_NAME_OVERRIDES": {
        "AppointmentModeEnum": "apps.appointments.models.Appointment.Mode",
        "AppointmentStatusEnum": "apps.appointments.models.Appointment.Status",
        "ResearchLanguageEnum": [("en", "en"), ("mr", "mr"), ("hi", "hi")],
    },
}

# --- Email: Mailpit locally (SMTP adapter); paid provider later. -------------
EMAIL_BACKEND = env("EMAIL_BACKEND", default="django.core.mail.backends.smtp.EmailBackend")
EMAIL_FILE_PATH = env("EMAIL_FILE_PATH", default=str(BASE_DIR / "sent_emails"))
EMAIL_HOST = env("EMAIL_HOST", default="localhost")
EMAIL_PORT = env.int("EMAIL_PORT", default=1025)
# Production SMTP login (Phase 11). Empty for Mailpit.
EMAIL_HOST_USER = env("EMAIL_HOST_USER", default="")
EMAIL_HOST_PASSWORD = env("EMAIL_HOST_PASSWORD", default="")
EMAIL_USE_TLS = env.bool("EMAIL_USE_TLS", default=False)
EMAIL_TIMEOUT = env.int("EMAIL_TIMEOUT", default=20)
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", default="Advocate Assistant <no-reply@localhost>")

# --- Celery (Redis) ---------------------------------------------------------
CELERY_BROKER_URL = env("REDIS_URL", default="redis://localhost:6379/0")
CELERY_RESULT_BACKEND = CELERY_BROKER_URL
CELERY_TIMEZONE = TIME_ZONE
CELERY_TASK_ACKS_LATE = True
CELERY_TASK_REJECT_ON_WORKER_LOST = True
CELERY_BEAT_SCHEDULE = {
    "hearing-reminders": {"task": "apps.reminders.tasks.dispatch_hearing_reminders", "schedule": 15 * 60},
    "task-reminders": {"task": "apps.tasks.tasks.dispatch_task_reminders", "schedule": 15 * 60},
    "stale-tool-jobs": {"task": "apps.utilities.tasks.fail_stale_tool_jobs", "schedule": 10 * 60},
    "appointments": {"task": "apps.appointments.tasks.appointment_housekeeping", "schedule": 5 * 60},
    # Research library digests (India time): Mondays 07:30 and the 1st of each month 07:45
    "library-sync": {"task": "apps.library.tasks.sync_due_sources", "schedule": crontab(minute=5)},
    "forum-headlines": {
        "task": "apps.forum.tasks.refresh_headline_feeds",
        "schedule": crontab(minute=20, hour="*/3"),
    },
    "subscriptions": {
        "task": "apps.subscriptions.tasks.subscription_housekeeping",
        "schedule": crontab(minute=40),
    },
    # Erase accounts whose 30 days are over; exports and retention (D-136, D-137). 02:15 India time.
    "privacy": {"task": "apps.privacy.tasks.privacy_housekeeping", "schedule": crontab(minute=15, hour=2)},
    "library-weekly-digest": {
        "task": "apps.library.tasks.weekly_digest",
        "schedule": crontab(minute=30, hour=7, day_of_week=1),
    },
    "library-monthly-digest": {
        "task": "apps.library.tasks.monthly_digest",
        "schedule": crontab(minute=45, hour=7, day_of_month=1),
    },
}

# --- Cache (throttling, login lockout). Redis/Valkey via CACHE_URL in Docker. ---
CACHES = {"default": env.cache("CACHE_URL", default="locmemcache://")}

# --- Accounts & sessions ----------------------------------------------------
FRONTEND_URL = env("FRONTEND_URL", default="http://localhost:5173").rstrip("/")
SESSION_COOKIE_AGE = 60 * 60 * 24 * 14  # 14 days
PASSWORD_RESET_TIMEOUT = 60 * 60  # reset links valid for 1 hour
EMAIL_VERIFICATION_MAX_AGE = 60 * 60 * 24 * 3  # 3 days
CHAMBER_INVITE_MAX_AGE_DAYS = 7
LOGIN_FAILURE_LIMIT = 10  # failed logins per email per window before temporary lock
LOGIN_FAILURE_WINDOW = 15 * 60
# Key for encrypting secrets stored in the DB (2FA). Set explicitly in production;
# if empty it is derived from SECRET_KEY (rotating SECRET_KEY then breaks 2FA). See DECISIONS D-024.
FIELD_ENCRYPTION_KEY = env("FIELD_ENCRYPTION_KEY", default="")

# --- Private uploads ----------------------------------------------------------
PRIVATE_MEDIA_ROOT = Path(env("PRIVATE_MEDIA_ROOT", default=str(BASE_DIR / "private_media")))
MAX_UPLOAD_BYTES = env.int("MAX_UPLOAD_BYTES", default=5 * 1024 * 1024)
MAX_DOCUMENT_BYTES = env.int("MAX_DOCUMENT_BYTES", default=20 * 1024 * 1024)
DATA_UPLOAD_MAX_MEMORY_SIZE = MAX_UPLOAD_BYTES + 1024 * 1024
FILE_UPLOAD_MAX_MEMORY_SIZE = 2 * 1024 * 1024  # bigger uploads stream to a temp file
FILE_STORAGE = env("FILE_STORAGE", default="local")  # local | s3 (D-067)
S3_ENDPOINT_URL = env("S3_ENDPOINT_URL", default="")
S3_BUCKET = env("S3_BUCKET", default="")
S3_REGION = env("S3_REGION", default="")
S3_ACCESS_KEY = env("S3_ACCESS_KEY", default="")
S3_SECRET_KEY = env("S3_SECRET_KEY", default="")
SIGNED_LINK_MAX_AGE = env.int("SIGNED_LINK_MAX_AGE", default=300)

# --- PDF & document tools, OCR (Phase 5, D-077..D-080) -----------------------
TOOL_JOB_RUNNER = env("TOOL_JOB_RUNNER", default="celery")  # celery | thread (demo) | inline
TOOL_MAX_FILES = env.int("TOOL_MAX_FILES", default=20)
TOOL_MAX_TOTAL_BYTES = env.int("TOOL_MAX_TOTAL_BYTES", default=100 * 1024 * 1024)
TOOL_MAX_PAGES = env.int("TOOL_MAX_PAGES", default=500)
TOOL_MAX_IMAGE_PIXELS = env.int("TOOL_MAX_IMAGE_PIXELS", default=60_000_000)
TOOL_MAX_ACTIVE_JOBS = env.int("TOOL_MAX_ACTIVE_JOBS", default=3)
TESSERACT_CMD = env("TESSERACT_CMD", default="")  # empty: find "tesseract" on PATH
TESSDATA_PREFIX = env("TESSDATA_PREFIX", default="")
OCR_DPI = env.int("OCR_DPI", default=300)
OCR_MAX_PAGES = env.int("OCR_MAX_PAGES", default=100)
OCR_PAGE_TIMEOUT = env.int("OCR_PAGE_TIMEOUT", default=120)
OCR_LOW_CONFIDENCE = env.int("OCR_LOW_CONFIDENCE", default=70)  # mean word confidence, 0-100
DOC_CONVERTER = env("DOC_CONVERTER", default="auto")  # auto | libreoffice | builtin
LIBREOFFICE_CMD = env("LIBREOFFICE_CMD", default="")
CONVERT_TIMEOUT = env.int("CONVERT_TIMEOUT", default=180)

# --- Feature flags ----------------------------------------------------------
# Public client directory stays OFF until the Bar Council legal review is done (A6, Phase 6).
FEATURE_PUBLIC_DIRECTORY = env("FEATURE_PUBLIC_DIRECTORY")

# --- Client door: triage, appointments, video (Phase 6, D-084..D-090) ---------
TRIAGE_ENGINE = env("TRIAGE_ENGINE", default="rules")  # rules | ollama (local, free)
OLLAMA_URL = env("OLLAMA_URL", default="http://127.0.0.1:11434")
OLLAMA_MODEL = env("OLLAMA_MODEL", default="llama3.2")
OLLAMA_TIMEOUT = env.int("OLLAMA_TIMEOUT", default=20)
APPOINTMENT_HOLD_MINUTES = env.int("APPOINTMENT_HOLD_MINUTES", default=10)
APPOINTMENT_MIN_LEAD_MINUTES = env.int("APPOINTMENT_MIN_LEAD_MINUTES", default=120)
JITSI_BASE_URL = env("JITSI_BASE_URL", default="https://meet.jit.si")

# Research library (Phase 7)
LIBRARY_INGEST_RUNNER = env("LIBRARY_INGEST_RUNNER", default="celery")  # celery | thread | inline
EMBEDDINGS_ENGINE = env("EMBEDDINGS_ENGINE", default="hashing")  # hashing (offline) | ollama
OLLAMA_EMBED_MODEL = env("OLLAMA_EMBED_MODEL", default="bge-m3")  # default only; admins change it in the app
SARVAM_API_KEY = env("SARVAM_API_KEY", default="")  # secret: environment only, never stored or shown
OPENAI_COMPAT_API_KEY = env("OPENAI_COMPAT_API_KEY", default="")  # secret: any OpenAI-compatible service
ANTHROPIC_API_KEY = env("ANTHROPIC_API_KEY", default="")  # secret: Claude via the Anthropic API
# Amazon Bedrock uses the normal AWS credential chain (AWS_* variables, profile or instance role).
LIBRARY_UPLOAD_MAX_BYTES = env.int("LIBRARY_UPLOAD_MAX_BYTES", default=50 * 1024 * 1024)
AI_CHAT_TIMEOUT = env.int("AI_CHAT_TIMEOUT", default=900)  # seconds; a laptop CPU model is slow
AI_RUNNER = env("AI_RUNNER", default="celery")  # celery | thread | inline (answers run in the background)
EMBEDDING_DIMS = env.int("EMBEDDING_DIMS", default=384)  # must match the model; change = re-embed

# --- Subscriptions (Phase 10, D-128..D-131) -----------------------------------
# razorpay: Razorpay Subscriptions (use TEST-MODE keys until launch) | simulated: local demo/tests only
PAYMENTS_PROVIDER = env("PAYMENTS_PROVIDER", default="razorpay")
PAYMENTS_SIMULATED_ALLOWED = env.bool("PAYMENTS_SIMULATED_ALLOWED", default=False)
RAZORPAY_KEY_ID = env("RAZORPAY_KEY_ID", default="")  # public key id (rzp_test_...)
RAZORPAY_KEY_SECRET = env("RAZORPAY_KEY_SECRET", default="")  # secret: environment only
RAZORPAY_WEBHOOK_SECRET = env("RAZORPAY_WEBHOOK_SECRET", default="")  # secret: environment only
SUBSCRIPTIONS_ENFORCE_LIMITS = env.bool("SUBSCRIPTIONS_ENFORCE_LIMITS", default=True)

# --- Admin console (Phase 10) -------------------------------------------------
ADMIN_CONSOLE_REQUIRE_2FA = env.bool("ADMIN_CONSOLE_REQUIRE_2FA", default=True)
SUPPORT_ACCESS_MAX_HOURS = env.int("SUPPORT_ACCESS_MAX_HOURS", default=72)

# --- Privacy (Phase 11): "celery" or "thread" (no broker, e.g. e2e runs) ------
PRIVACY_EXPORT_RUNNER = env("PRIVACY_EXPORT_RUNNER", default="celery")

# --- Logging: never log passwords, tokens or confidential case text. --------
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"plain": {"format": "%(asctime)s %(levelname)s %(name)s %(message)s"}},
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "plain"}},
    "root": {"handlers": ["console"], "level": env("LOG_LEVEL", default="INFO")},
}
