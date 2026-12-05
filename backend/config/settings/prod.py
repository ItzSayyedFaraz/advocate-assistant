"""Production settings (Phase 11, D-139). Every secret comes from the environment (.env.production).

The site runs behind Caddy (HTTPS, automatic certificates); Django sees plain HTTP from Caddy and
trusts its X-Forwarded-Proto header.
"""

from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

from .base import *  # noqa: F401,F403
from .base import BASE_DIR, LOGGING, SECRET_KEY, env

DEBUG = False
if len(SECRET_KEY) < 50 or SECRET_KEY.startswith(("change-me", "dev-", "ci-")):
    raise ImproperlyConfigured("Set a long random DJANGO_SECRET_KEY for production.")

# --- HTTPS (Caddy terminates TLS) --------------------------------------------
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
USE_X_FORWARDED_HOST = False
SECURE_SSL_REDIRECT = False  # Caddy already redirects http -> https
# W008: the redirect is Caddy's job. W021: HSTS preload is a one-way choice for the domain owner.
SILENCED_SYSTEM_CHECKS = ["security.W008", "security.W021"]
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Lax"
SECURE_HSTS_SECONDS = 60 * 60 * 24 * 365
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_CROSS_ORIGIN_OPENER_POLICY = "same-origin"

# --- Safety switches that must be on in production --------------------------
ADMIN_CONSOLE_REQUIRE_2FA = True
PAYMENTS_SIMULATED_ALLOWED = False
SUBSCRIPTIONS_ENFORCE_LIMITS = env.bool("SUBSCRIPTIONS_ENFORCE_LIMITS", default=True)

# --- Logs: stdout for `docker compose logs`, plus daily files kept 190 days --------------------
# CERT-In directions (28-04-2022) ask for ICT system logs to be kept for 180 days in India
# (docs/COMPLIANCE.md). Never log passwords, tokens or case text (A-rules).
LOG_DIR = Path(env("LOG_DIR", default=str(BASE_DIR / "logs")))
LOG_DIR.mkdir(parents=True, exist_ok=True)
LOGGING = {
    **LOGGING,
    "handlers": {
        **LOGGING["handlers"],
        "file": {
            "class": "logging.handlers.TimedRotatingFileHandler",
            "filename": str(LOG_DIR / "app.log"),
            "when": "midnight",
            "backupCount": 190,
            "encoding": "utf-8",
            "formatter": "plain",
        },
    },
    "root": {**LOGGING["root"], "handlers": ["console", "file"]},
}
