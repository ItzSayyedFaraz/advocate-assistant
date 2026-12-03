from urllib.parse import unquote

import pytest
from django.core import mail
from django.test import override_settings
from rest_framework.test import APIClient

from apps.accounts.models import AccountType, User
from apps.audit.models import AuditEvent

from .conftest import PASSWORD, link_from_last_email, make_user, session_client

pytestmark = pytest.mark.django_db

SIGNUP = "/api/v1/auth/signup/"
LOGIN = "/api/v1/auth/login/"
ME = "/api/v1/auth/me/"


def signup(api, **overrides):
    data = {
        "email": "New.Advocate@Example.test",
        "password": PASSWORD,
        "full_name": "New Advocate",
        "account_type": "advocate",
        "preferred_language": "mr",
    }
    data.update(overrides)
    return api.post(SIGNUP, data, format="json")


def test_signup_creates_unverified_user_and_sends_verification_email(api, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        response = signup(api)
    assert response.status_code == 201
    user = User.objects.get(email="new.advocate@example.test")
    assert user.account_type == AccountType.ADVOCATE
    assert not user.is_email_verified
    assert hasattr(user, "advocate_profile")
    assert len(mail.outbox) == 1
    assert "पडताळा" in mail.outbox[0].subject  # Marathi email for a Marathi-preferring user
    assert AuditEvent.objects.filter(action="auth.signup", actor=user).exists()


def test_signup_does_not_reveal_existing_accounts(api, django_capture_on_commit_callbacks):
    make_user("taken@example.test")
    with django_capture_on_commit_callbacks(execute=True):
        response = signup(api, email="taken@example.test")
    assert response.status_code == 201
    assert len(mail.outbox) == 0  # already verified: nothing sent, same answer
    assert User.objects.filter(email="taken@example.test").count() == 1


@pytest.mark.parametrize("account_type", ["admin", "moderator", "junior", "staff"])
def test_signup_cannot_choose_privileged_or_team_types(api, account_type):
    assert signup(api, account_type=account_type).status_code == 400


def test_signup_rejects_weak_password(api):
    response = signup(api, password="password")
    assert response.status_code == 400
    assert "password" in response.json()["errors"]


def test_verify_email_then_login(api, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        signup(api)
    blocked = api.post(LOGIN, {"email": "new.advocate@example.test", "password": PASSWORD}, format="json")
    assert blocked.status_code == 403
    assert blocked.json()["code"] == "email_not_verified"

    token = unquote(link_from_last_email("token"))
    assert api.post("/api/v1/auth/verify-email/", {"token": token}, format="json").status_code == 200

    response = api.post(LOGIN, {"email": "NEW.ADVOCATE@example.test", "password": PASSWORD}, format="json")
    assert response.status_code == 200
    assert response.json()["email_verified"] is True
    assert api.get(ME).json()["email"] == "new.advocate@example.test"


def test_verify_email_rejects_tampered_token(api):
    response = api.post("/api/v1/auth/verify-email/", {"token": "nonsense"}, format="json")
    assert response.status_code == 400
    assert response.json()["code"] == "invalid_token"


def test_wrong_password_is_generic_and_audited(api):
    make_user("lawyer@example.test")
    response = api.post(LOGIN, {"email": "lawyer@example.test", "password": "wrong"}, format="json")
    assert response.status_code == 400
    assert response.json()["code"] == "invalid_credentials"
    unknown = api.post(LOGIN, {"email": "nobody@example.test", "password": "wrong"}, format="json")
    assert unknown.json() == response.json()  # same answer for unknown emails
    event = AuditEvent.objects.filter(action="auth.login_failed").first()
    assert event is not None
    assert "password" not in event.metadata


@override_settings(LOGIN_FAILURE_LIMIT=3)
def test_login_locks_after_repeated_failures(api):
    make_user("lawyer@example.test")
    for _ in range(3):
        api.post(LOGIN, {"email": "lawyer@example.test", "password": "wrong"}, format="json")
    locked = api.post(LOGIN, {"email": "lawyer@example.test", "password": PASSWORD}, format="json")
    assert locked.status_code == 403
    assert locked.json()["code"] == "locked"


def test_me_requires_login(api):
    assert api.get(ME).status_code == 403


def test_csrf_is_enforced_for_session_requests():
    user = make_user("lawyer@example.test")
    c = APIClient(enforce_csrf_checks=True)
    c.login(username=user.email, password=PASSWORD)
    assert c.patch(ME, {"full_name": "Changed"}, format="json").status_code == 403


def test_update_profile_language(api):
    c = session_client(make_user("lawyer@example.test"))
    response = c.patch(ME, {"preferred_language": "mr", "account_type": "admin"}, format="json")
    assert response.status_code == 200
    assert response.json()["preferred_language"] == "mr"
    assert response.json()["account_type"] == "advocate"  # read-only, cannot escalate


def test_logout(api):
    c = session_client(make_user("lawyer@example.test"))
    assert c.post("/api/v1/auth/logout/").status_code == 204
    assert c.get(ME).status_code == 403


def test_password_reset_flow_logs_out_other_sessions(api, django_capture_on_commit_callbacks):
    user = make_user("lawyer@example.test")
    other_device = session_client(user)
    with django_capture_on_commit_callbacks(execute=True):
        assert (
            api.post("/api/v1/auth/password-reset/", {"email": user.email}, format="json").status_code == 200
        )
    uid, token = link_from_last_email("uid"), link_from_last_email("token")
    weak = api.post(
        "/api/v1/auth/password-reset/confirm/",
        {"uid": uid, "token": token, "new_password": "123"},
        format="json",
    )
    assert weak.status_code == 400
    response = api.post(
        "/api/v1/auth/password-reset/confirm/",
        {"uid": uid, "token": token, "new_password": "Another-Synthetic-9!"},
        format="json",
    )
    assert response.status_code == 200
    assert other_device.get(ME).status_code == 403
    reused = api.post(
        "/api/v1/auth/password-reset/confirm/",
        {"uid": uid, "token": token, "new_password": "Third-Synthetic-9!"},
        format="json",
    )
    assert reused.status_code == 400
    assert (
        api.post(LOGIN, {"email": user.email, "password": "Another-Synthetic-9!"}, format="json").status_code
        == 200
    )


def test_password_reset_for_unknown_email_gives_same_answer(api, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        response = api.post("/api/v1/auth/password-reset/", {"email": "ghost@example.test"}, format="json")
    assert response.status_code == 200
    assert len(mail.outbox) == 0


def test_password_change_keeps_this_session_and_ends_others():
    user = make_user("lawyer@example.test")
    this_device, other_device = session_client(user), session_client(user)
    bad = this_device.post(
        "/api/v1/auth/password-change/",
        {"old_password": "wrong", "new_password": "Another-Synthetic-9!"},
        format="json",
    )
    assert bad.status_code == 400
    ok = this_device.post(
        "/api/v1/auth/password-change/",
        {"old_password": PASSWORD, "new_password": "Another-Synthetic-9!"},
        format="json",
    )
    assert ok.status_code == 204
    assert this_device.get(ME).status_code == 200
    assert other_device.get(ME).status_code == 403


def test_logout_all_other_devices():
    user = make_user("lawyer@example.test")
    this_device, other_device = session_client(user), session_client(user)
    assert this_device.post("/api/v1/auth/logout-all/").status_code == 204
    assert this_device.get(ME).status_code == 200
    assert other_device.get(ME).status_code == 403
