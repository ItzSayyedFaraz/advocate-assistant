"""Login lockout, two-factor (TOTP) and recovery codes."""

import hashlib
import secrets

import pyotp
import segno
from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.core.cache import cache
from django.utils import timezone

from apps.core import crypto

from .models import RecoveryCode, User

ISSUER = "Advocate Assistant"


# --- Login lockout (per email, independent of IP throttling) ---------------
def _lock_key(email: str) -> str:
    return "login-fail:" + hashlib.sha256(email.lower().encode()).hexdigest()


def is_locked(email: str) -> bool:
    return cache.get(_lock_key(email), 0) >= settings.LOGIN_FAILURE_LIMIT


def register_failure(email: str) -> None:
    key = _lock_key(email)
    try:
        cache.incr(key)
    except ValueError:
        cache.set(key, 1, timeout=settings.LOGIN_FAILURE_WINDOW)


def clear_failures(email: str) -> None:
    cache.delete(_lock_key(email))


# --- TOTP -------------------------------------------------------------------
def start_totp_setup(user: User) -> dict[str, str]:
    secret = pyotp.random_base32()
    user.totp_secret_encrypted = crypto.encrypt(secret)
    user.save(update_fields=["totp_secret_encrypted"])
    uri = pyotp.TOTP(secret).provisioning_uri(name=user.email, issuer_name=ISSUER)
    qr_svg = segno.make(uri, error="m").svg_inline(scale=4, dark="#1c1f24", light="#ffffff")
    return {"secret": secret, "otpauth_uri": uri, "qr_svg": qr_svg}


def verify_totp(user: User, code: str) -> bool:
    if not user.totp_secret_encrypted:
        return False
    code = "".join(ch for ch in (code or "") if ch.isdigit())
    if len(code) != 6:
        return False
    secret = crypto.decrypt(user.totp_secret_encrypted)
    return pyotp.TOTP(secret).verify(code, valid_window=1)


def _normalise_recovery(code: str) -> str:
    return "".join(ch for ch in (code or "").lower() if ch.isalnum())


def new_recovery_codes(user: User, count: int = 10) -> list[str]:
    RecoveryCode.objects.filter(user=user).delete()
    codes = [f"{secrets.token_hex(2)}-{secrets.token_hex(2)}-{secrets.token_hex(2)}" for _ in range(count)]
    RecoveryCode.objects.bulk_create(
        RecoveryCode(user=user, code_hash=make_password(_normalise_recovery(c))) for c in codes
    )
    return codes


def use_recovery_code(user: User, code: str) -> bool:
    raw = _normalise_recovery(code)
    if len(raw) != 12:
        return False
    for rc in RecoveryCode.objects.filter(user=user, used_at__isnull=True):
        if check_password(raw, rc.code_hash):
            rc.used_at = timezone.now()
            rc.save(update_fields=["used_at"])
            return True
    return False


def check_second_factor(user: User, code: str) -> bool:
    return verify_totp(user, code) or use_recovery_code(user, code)


def disable_totp(user: User) -> None:
    user.totp_enabled = False
    user.totp_secret_encrypted = ""
    user.save(update_fields=["totp_enabled", "totp_secret_encrypted"])
    RecoveryCode.objects.filter(user=user).delete()
