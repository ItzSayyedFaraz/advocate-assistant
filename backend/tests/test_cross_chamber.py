"""Chamber A's data must be invisible and untouchable from Chamber B (PROMPT.md A5)."""

import pytest

from apps.audit import service as audit
from apps.audit.models import AuditEvent

from .conftest import client_for

pytestmark = pytest.mark.django_db

MEMBERS = "/api/v1/chambers/current/members/"
INVITES = "/api/v1/chambers/current/invites/"


@pytest.fixture
def invite_a(world):
    response = client_for(world["owner_a"]).post(
        INVITES, {"email": "a-only@example.test", "role": "staff"}, format="json"
    )
    return response.json()["public_id"]


@pytest.mark.parametrize("who", ["owner_b", "junior_b"])
def test_other_chamber_cannot_change_or_remove_members(world, who):
    c = client_for(world[who])
    target = world["m_junior_a"].public_id
    patch = c.patch(f"{MEMBERS}{target}/", {"status": "suspended"}, format="json")
    remove = c.post(f"{MEMBERS}{target}/remove/")
    expected = {404} if who == "owner_b" else {403}  # junior B is stopped earlier: not an owner
    assert patch.status_code in expected
    assert remove.status_code in expected
    world["m_junior_a"].refresh_from_db()
    assert world["m_junior_a"].status == "active"


def test_other_chamber_owner_cannot_revoke_invite(world, invite_a):
    response = client_for(world["owner_b"]).post(f"{INVITES}{invite_a}/revoke/")
    assert response.status_code == 404


def test_lists_show_only_own_chamber(world, invite_a):
    owner_b = client_for(world["owner_b"])
    assert {m["full_name"] for m in owner_b.get(MEMBERS).json()} == {"Senior B", "Junior B"}
    assert owner_b.get(INVITES).json() == []
    assert owner_b.get("/api/v1/chambers/current/").json()["name"] == "Chamber B"


def test_audit_log_shows_only_own_chamber(world):
    audit.record("chamber.update", actor=world["owner_a"], chamber=world["chamber_a"], obj=world["chamber_a"])
    events = client_for(world["owner_b"]).get("/api/v1/chambers/current/audit/").json()["results"]
    assert events == []
    assert AuditEvent.objects.filter(chamber=world["chamber_a"]).exists()


def test_client_accounts_see_no_chamber(world):
    c = client_for(world["client"])
    assert c.get("/api/v1/chambers/current/").status_code == 404
    assert c.get(MEMBERS).status_code == 404
    assert c.get("/api/v1/auth/me/").json()["membership"] is None


# --- Phase 2: cases, hearings, clients, ledger --------------------------------------
from .conftest import make_case, make_client  # noqa: E402


@pytest.fixture
def a_data(world):
    from decimal import Decimal

    from apps.clients.models import Payment
    from apps.hearings.models import Hearing

    client = make_client(world["chamber_a"], "A's client")
    case = make_case(world["chamber_a"], "A's case", client=client)
    hearing = Hearing.objects.create(chamber=world["chamber_a"], case=case, hearing_date="2026-12-20")
    payment = Payment.objects.create(
        chamber=world["chamber_a"],
        client=client,
        case=case,
        date="2026-11-01",
        amount=Decimal("100"),
        mode="cash",
        receipt_number=1,
    )
    return {"client": client, "case": case, "hearing": hearing, "payment": payment}


@pytest.mark.parametrize(
    "method,url",
    [
        ("get", "/api/v1/cases/{case}/"),
        ("patch", "/api/v1/cases/{case}/"),
        ("get", "/api/v1/cases/{case}/timeline/"),
        ("get", "/api/v1/cases/{case}/notes/"),
        ("post", "/api/v1/cases/{case}/notes/"),
        ("get", "/api/v1/cases/{case}/hearings/"),
        ("post", "/api/v1/cases/{case}/hearings/"),
        ("patch", "/api/v1/hearings/{hearing}/"),
        ("get", "/api/v1/hearings/{hearing}/versions/"),
        ("post", "/api/v1/hearings/{hearing}/client-message/"),
        ("get", "/api/v1/clients/{client}/"),
        ("patch", "/api/v1/clients/{client}/"),
        ("get", "/api/v1/clients/{client}/ledger/"),
        ("post", "/api/v1/clients/{client}/payments/"),
        ("post", "/api/v1/clients/{client}/expenses/"),
        ("post", "/api/v1/clients/{client}/payment-reminder/"),
        ("post", "/api/v1/payments/{payment}/void/"),
        ("get", "/api/v1/payments/{payment}/receipt/"),
    ],
)
def test_other_chamber_cannot_reach_case_data(world, a_data, method, url):
    path = url.format(**{k: v.public_id for k, v in a_data.items()})
    body = {
        "body": "x",
        "hearing_date": "2026-12-21",
        "reason": "x",
        "client": str(a_data["client"].public_id),
        "channel": "copy",
        "date": "2026-11-01",
        "amount": "1",
        "mode": "cash",
        "note": "x",
        "title": "Hijack",
    }
    response = getattr(client_for(world["owner_b"]), method)(path, body, format="json")
    assert response.status_code == 404, (path, response.status_code)


def test_other_chamber_lists_are_empty(world, a_data):
    c = client_for(world["owner_b"])
    assert c.get("/api/v1/cases/").json()["results"] == []
    assert c.get("/api/v1/clients/").json()["results"] == []
    assert c.get("/api/v1/cases/?q=A's").json()["results"] == []


def test_cannot_attach_another_chambers_client_to_a_case(world, a_data):
    from apps.cases.models import CaseType

    response = client_for(world["owner_b"]).post(
        "/api/v1/cases/",
        {
            "title": "B vs A",
            "court": "district-pune",
            "case_type": CaseType.objects.get(code="civil-suit").id,
            "clients": [{"client": str(a_data["client"].public_id)}],
        },
        format="json",
    )
    assert response.status_code == 400 and "clients" in response.json()["errors"]
