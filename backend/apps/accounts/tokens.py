"""Signed links for email verification and password reset."""

from django.conf import settings
from django.contrib.auth.tokens import default_token_generator
from django.core import signing
from django.core.exceptions import ValidationError as DjangoValidationError

from .models import User

_VERIFY_SALT = "accounts.verify-email"


def make_verification_token(user: User) -> str:
    return signing.dumps({"u": str(user.public_id), "e": user.email}, salt=_VERIFY_SALT)


def read_verification_token(token: str) -> User | None:
    try:
        data = signing.loads(token, salt=_VERIFY_SALT, max_age=settings.EMAIL_VERIFICATION_MAX_AGE)
    except signing.BadSignature:
        return None
    try:
        return User.objects.filter(public_id=data.get("u"), email=data.get("e"), is_active=True).first()
    except (ValueError, DjangoValidationError):
        return None


def verification_link(user: User) -> str:
    return f"{settings.FRONTEND_URL}/verify-email?token={make_verification_token(user)}"


def password_reset_link(user: User) -> str:
    token = default_token_generator.make_token(user)
    return f"{settings.FRONTEND_URL}/reset-password?uid={user.public_id}&token={token}"


def read_password_reset(uid: str, token: str) -> User | None:
    try:
        user = User.objects.get(public_id=uid, is_active=True)
    except (User.DoesNotExist, ValueError, DjangoValidationError):
        return None
    return user if default_token_generator.check_token(user, token) else None
