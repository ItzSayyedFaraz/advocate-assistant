from datetime import timedelta
from urllib.parse import unquote

import pytest
from django.core import mail
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import AccountType, User
from apps.audit.models import AuditEvent
from apps.chambers.models import Invite, Membership

from .conftest import PASSWORD, client_for, link_from_last_email, make_user

pytestmark = pytest.mark.django_db

INVITES = "/api/v1/chambers/current/invites/"
MEMBERS = "/api/v1/chambers/current/members/"


def invite(c, email="new.junior@example.test", role="junior", **extra):
    return c.post(INVITES, {"email": email, "role": role, **extra}, format="json")


def test_advocate_creates_chamber_once():
    c = client_for(make_user("adv@example.test"))
    response = c.post("/api/v1/chambers/", {"name": "Patil & Associates", "city": "Pune"}, format="json")
    assert response.status_code == 201
    me = c.get("/api/v1/auth/me/").json()
    assert me["membership"]["role"] == "owner"
    assert all(me["membership"]["permissions"].values())
    again = c.post("/api/v1/chambers/", {"name": "Second"}, format="json")
    assert again.json()["code"] == "already_member"


@pytest.mark.parametrize("account_type", [AccountType.CLIENT, AccountType.JUNIOR, AccountType.STAFF])
def test_only_advocates_create_chambers(account_type):
    c = client_for(make_user("x@example.test", account_type))
    assert c.post("/api/v1/chambers/", {"name": "Nope"}, format="json").status_code == 403


def test_invite_new_person_and_accept(world, django_capture_on_commit_callbacks):
    owner = client_for(world["owner_a"])
    with django_capture_on_commit_callbacks(execute=True):
        response = invite(owner, permissions={"fees.view": True})
    assert response.status_code == 201
    assert response.json()["permissions"]["fees.view"] is True
    assert "token" not in response.json()
    token = unquote(link_from_last_email("token"))
    assert "Chamber A" in mail.outbox[-1].subject

    anon = APIClient()
    lookup = anon.post("/api/v1/invites/lookup/", {"token": token}, format="json").json()
    assert lookup["chamber_name"] == "Chamber A" and lookup["account_exists"] is False

    weak = anon.post(
        "/api/v1/invites/accept/", {"token": token, "full_name": "New Junior", "password": "x"}, format="json"
    )
    assert weak.status_code == 400
    accepted = anon.post(
        "/api/v1/invites/accept/",
        {"token": token, "full_name": "New Junior", "password": PASSWORD},
        format="json",
    )
    assert accepted.status_code == 200, accepted.json()
    assert accepted.json()["membership"]["chamber"]["name"] == "Chamber A"
    user = User.objects.get(email="new.junior@example.test")
    assert user.account_type == AccountType.JUNIOR and user.is_email_verified
    assert anon.get("/api/v1/auth/me/").status_code == 200  # logged in
    assert anon.post("/api/v1/invites/accept/", {"token": token}, format="json").status_code == 400  # used


def test_existing_account_must_log_in_and_match_email(world, django_capture_on_commit_callbacks):
    existing = make_user("free.advocate@example.test")
    with django_capture_on_commit_callbacks(execute=True):
        invite(client_for(world["owner_a"]), email=existing.email)
    token = unquote(link_from_last_email("token"))
    anon = APIClient().post("/api/v1/invites/accept/", {"token": token}, format="json")
    assert anon.json()["code"] == "login_required"
    wrong = client_for(world["owner_b"]).post("/api/v1/invites/accept/", {"token": token}, format="json")
    assert wrong.json()["code"] == "invite_email_mismatch"
    ok = client_for(existing).post("/api/v1/invites/accept/", {"token": token}, format="json")
    assert ok.status_code == 200
    assert Membership.objects.get(user=existing).chamber == world["chamber_a"]


def test_member_of_another_chamber_cannot_accept(world, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        invite(client_for(world["owner_a"]), email=world["junior_b"].email)
    token = unquote(link_from_last_email("token"))
    response = client_for(world["junior_b"]).post("/api/v1/invites/accept/", {"token": token}, format="json")
    assert response.json()["code"] == "already_member"


def test_expired_and_revoked_invites_do_not_work(world, django_capture_on_commit_callbacks):
    owner = client_for(world["owner_a"])
    with django_capture_on_commit_callbacks(execute=True):
        created = invite(owner).json()
    token = unquote(link_from_last_email("token"))
    Invite.objects.filter(public_id=created["public_id"]).update(
        expires_at=timezone.now() - timedelta(minutes=1)
    )
    assert APIClient().post("/api/v1/invites/lookup/", {"token": token}, format="json").status_code == 400

    with django_capture_on_commit_callbacks(execute=True):
        second = invite(owner, email="other@example.test").json()
    token2 = unquote(link_from_last_email("token"))
    assert owner.post(f"{INVITES}{second['public_id']}/revoke/").status_code == 204
    assert APIClient().post("/api/v1/invites/lookup/", {"token": token2}, format="json").status_code == 400


def test_invite_validation(world):
    owner = client_for(world["owner_a"])
    assert invite(owner, email=world["junior_a"].email).json()["code"] == "already_member"
    assert invite(owner, role="owner").status_code == 400
    assert invite(owner, permissions={"god.mode": True}).status_code == 400
    invite(owner, email="dup@example.test")
    assert invite(owner, email="DUP@example.test").json()["code"] == "invite_exists"


def test_owner_sets_permissions_and_suspends(world):
    owner = client_for(world["owner_a"])
    member_url = f"{MEMBERS}{world['m_junior_a'].public_id}/"
    response = owner.patch(member_url, {"permissions": {"fees.view": True}}, format="json")
    assert response.status_code == 200
    assert response.json()["permissions"]["fees.view"] is True
    assert owner.patch(member_url, {"permissions": {"bogus": True}}, format="json").status_code == 400
    assert AuditEvent.objects.filter(action="member.permissions_change", chamber=world["chamber_a"]).exists()

    junior = client_for(world["junior_a"])
    assert junior.get("/api/v1/chambers/current/").status_code == 200
    assert owner.patch(member_url, {"status": "suspended"}, format="json").status_code == 200
    suspended = junior.get("/api/v1/chambers/current/")
    assert suspended.status_code == 403 and suspended.json()["code"] == "membership_suspended"
    owner.patch(member_url, {"status": "active"}, format="json")
    assert junior.get("/api/v1/chambers/current/").status_code == 200


def test_owner_removes_member(world):
    owner = client_for(world["owner_a"])
    assert owner.post(f"{MEMBERS}{world['m_junior_a'].public_id}/remove/").status_code == 204
    assert client_for(world["junior_a"]).get("/api/v1/chambers/current/").status_code == 404
    names = [m["full_name"] for m in owner.get(MEMBERS).json()]
    assert "Junior A" not in names


def test_owner_membership_cannot_be_changed(world):
    owner_membership = Membership.objects.get(user=world["owner_a"])
    owner = client_for(world["owner_a"])
    url = f"{MEMBERS}{owner_membership.public_id}/"
    assert owner.patch(url, {"status": "suspended"}, format="json").status_code == 403
    assert owner.post(f"{url}remove/").status_code == 403


def test_juniors_cannot_manage_the_chamber(world):
    junior = client_for(world["junior_a"])
    other = world["m_junior_a"]
    assert (
        junior.patch(
            f"{MEMBERS}{other.public_id}/", {"permissions": {"fees.view": True}}, format="json"
        ).status_code
        == 403
    )
    assert invite(junior).status_code == 403
    assert junior.get(INVITES).status_code == 403
    assert junior.patch("/api/v1/chambers/current/", {"name": "Hijack"}, format="json").status_code == 403
    assert junior.get("/api/v1/chambers/current/audit/").status_code == 403
    # Juniors can see who is in their chamber.
    assert {m["full_name"] for m in junior.get(MEMBERS).json()} == {"Senior A", "Junior A"}


def test_juniors_cannot_raise_their_own_permissions(world):
    junior = client_for(world["junior_a"])
    url = f"{MEMBERS}{world['m_junior_a'].public_id}/"
    assert junior.patch(url, {"permissions": {"cases.view_all": True}}, format="json").status_code == 403
    world["m_junior_a"].refresh_from_db()
    assert world["m_junior_a"].permissions["cases.view_all"] is False


def test_audit_log_lists_chamber_events(world):
    owner = client_for(world["owner_a"])
    owner.patch("/api/v1/chambers/current/", {"city": "Pune"}, format="json")
    events = owner.get("/api/v1/chambers/current/audit/").json()["results"]
    assert events[0]["action"] == "chamber.update"
    assert owner.get("/api/v1/chambers/current/audit/?action=member").json()["results"] == []


def test_audit_events_are_append_only(world):
    owner = client_for(world["owner_a"])
    owner.patch("/api/v1/chambers/current/", {"city": "Pune"}, format="json")
    event = AuditEvent.objects.first()
    event.action = "tampered"
    with pytest.raises(RuntimeError):
        event.save()
    with pytest.raises(RuntimeError):
        event.delete()
