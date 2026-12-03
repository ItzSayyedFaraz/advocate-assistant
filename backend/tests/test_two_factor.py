import pyotp
import pytest
from rest_framework.test import APIClient

from apps.accounts.models import AccountType

from .conftest import PASSWORD, make_user, session_client

pytestmark = pytest.mark.django_db
LOGIN = "/api/v1/auth/login/"


def enable_2fa(c) -> tuple[str, list[str]]:
    setup = c.post("/api/v1/auth/2fa/setup/")
    assert setup.status_code == 200
    secret = setup.json()["secret"]
    assert setup.json()["qr_svg"].startswith("<svg")
    response = c.post("/api/v1/auth/2fa/enable/", {"code": pyotp.TOTP(secret).now()}, format="json")
    assert response.status_code == 200
    return secret, response.json()["recovery_codes"]


def test_client_accounts_cannot_enable_2fa():
    c = session_client(make_user("client@example.test", AccountType.CLIENT))
    assert c.post("/api/v1/auth/2fa/setup/").status_code == 403


def test_enable_requires_correct_code():
    c = session_client(make_user("lawyer@example.test"))
    c.post("/api/v1/auth/2fa/setup/")
    assert c.post("/api/v1/auth/2fa/enable/", {"code": "000000"}, format="json").status_code == 400


def test_secret_is_encrypted_at_rest():
    user = make_user("lawyer@example.test")
    secret, _ = enable_2fa(session_client(user))
    user.refresh_from_db()
    assert user.totp_enabled
    assert secret not in user.totp_secret_encrypted


def test_login_with_2fa_requires_code_and_accepts_recovery_code_once(api):
    user = make_user("lawyer@example.test")
    secret, recovery = enable_2fa(session_client(user))
    creds = {"email": user.email, "password": PASSWORD}

    first = api.post(LOGIN, creds, format="json")
    assert first.status_code == 400 and first.json()["code"] == "otp_required"
    assert api.post(LOGIN, {**creds, "otp_code": "123456"}, format="json").json()["code"] == "otp_invalid"
    assert api.post(LOGIN, {**creds, "otp_code": pyotp.TOTP(secret).now()}, format="json").status_code == 200

    assert APIClient().post(LOGIN, {**creds, "otp_code": recovery[0]}, format="json").status_code == 200
    again = APIClient().post(LOGIN, {**creds, "otp_code": recovery[0]}, format="json")
    assert again.json()["code"] == "otp_invalid"


def test_disable_requires_password_and_code():
    user = make_user("lawyer@example.test")
    c = session_client(user)
    secret, _ = enable_2fa(c)
    assert (
        c.post(
            "/api/v1/auth/2fa/disable/",
            {"password": "wrong", "code": pyotp.TOTP(secret).now()},
            format="json",
        ).status_code
        == 400
    )
    assert (
        c.post(
            "/api/v1/auth/2fa/disable/",
            {"password": PASSWORD, "code": pyotp.TOTP(secret).now()},
            format="json",
        ).status_code
        == 204
    )
    user.refresh_from_db()
    assert not user.totp_enabled and user.totp_secret_encrypted == ""
