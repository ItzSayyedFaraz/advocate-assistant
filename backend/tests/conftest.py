import re

import pytest
from django.core import mail
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import AccountType, AdvocateProfile, User
from apps.chambers.models import Chamber, Membership, Role
from apps.chambers.permissions import normalise

PASSWORD = "Synthetic-Pass-2024!"


@pytest.fixture(autouse=True)
def _private_media(settings, tmp_path):
    settings.PRIVATE_MEDIA_ROOT = tmp_path / "private"


@pytest.fixture(autouse=True)
def _clear_cache():
    from django.core.cache import cache

    cache.clear()


@pytest.fixture
def api() -> APIClient:
    return APIClient()


def make_user(email: str, account_type=AccountType.ADVOCATE, verified=True, **extra) -> User:
    user = User.objects.create_user(
        email=email,
        password=PASSWORD,
        full_name=extra.pop("full_name", email.split("@")[0].title()),
        account_type=account_type,
        email_verified_at=timezone.now() if verified else None,
        **extra,
    )
    if account_type in (AccountType.ADVOCATE, AccountType.JUNIOR):
        AdvocateProfile.objects.create(user=user)
    return user


def make_chamber(owner: User, name: str) -> Chamber:
    chamber = Chamber.objects.create(name=name, owner=owner)
    Membership.objects.create(chamber=chamber, user=owner, role=Role.OWNER)
    return chamber


def add_member(chamber: Chamber, user: User, role=Role.JUNIOR, **flags) -> Membership:
    return Membership.objects.create(
        chamber=chamber, user=user, role=role, permissions=normalise(role, flags)
    )


def client_for(user: User) -> APIClient:
    c = APIClient()
    c.force_authenticate(user=user)
    return c


def session_client(user: User) -> APIClient:
    """A real session login (not force_authenticate) for session/epoch tests."""
    c = APIClient()
    assert c.login(username=user.email, password=PASSWORD)
    return c


def link_from_last_email(param: str) -> str:
    body = mail.outbox[-1].body
    match = re.search(rf"[?&]{param}=([^\s&]+)", body)
    assert match, body
    return match.group(1)


@pytest.fixture
def world(db):
    """Two independent chambers A and B with an owner and a junior each, plus a client."""
    owner_a = make_user("senior.a@example.test", full_name="Senior A")
    owner_b = make_user("senior.b@example.test", full_name="Senior B")
    junior_a = make_user("junior.a@example.test", AccountType.JUNIOR, full_name="Junior A")
    junior_b = make_user("junior.b@example.test", AccountType.JUNIOR, full_name="Junior B")
    chamber_a = make_chamber(owner_a, "Chamber A")
    chamber_b = make_chamber(owner_b, "Chamber B")
    m_junior_a = add_member(chamber_a, junior_a)
    m_junior_b = add_member(chamber_b, junior_b)
    client_user = make_user("client@example.test", AccountType.CLIENT)
    return {
        "owner_a": owner_a,
        "owner_b": owner_b,
        "junior_a": junior_a,
        "junior_b": junior_b,
        "chamber_a": chamber_a,
        "chamber_b": chamber_b,
        "m_junior_a": m_junior_a,
        "m_junior_b": m_junior_b,
        "client": client_user,
    }


# --- Phase 2 helpers ----------------------------------------------------------------
from apps.cases.models import Case, CaseClient, CaseType  # noqa: E402
from apps.clients.models import Client  # noqa: E402
from apps.core.models import Court  # noqa: E402


def make_client(chamber, name="Ramesh Patil", phone="9876543210", language="mr") -> Client:
    return Client.objects.create(chamber=chamber, name=name, phone=phone, preferred_language=language)


def make_case(chamber, title="Patil vs. Joshi", client=None, **extra) -> Case:
    case_type = CaseType.objects.get(chamber=None, code=extra.pop("type_code", "civil-suit"))
    n = Case.objects.filter(chamber=chamber).count() + 1
    case = Case.objects.create(
        chamber=chamber,
        internal_ref=f"T-{n:04d}",
        title=title,
        case_type=case_type,
        court=extra.pop("court", Court.objects.get(code="district-pune")),
        stage=case_type.stages.order_by("order").first(),
        **extra,
    )
    if client is not None:
        CaseClient.objects.create(case=case, client=client, role="Plaintiff")
        case.billing_client = client
        case.save()
    return case
