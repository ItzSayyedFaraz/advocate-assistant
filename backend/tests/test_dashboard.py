import datetime as dt
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.clients.models import Payment
from apps.hearings.models import Hearing

from .conftest import client_for, make_case, make_client

pytestmark = pytest.mark.django_db
TODAY = timezone.localdate()


@pytest.fixture
def data(world):
    chamber = world["chamber_a"]
    client = make_client(chamber)
    active = make_case(chamber, "Active one", client=client, fee_agreed=Decimal("20000"))
    make_case(chamber, "Pending one", status="pending")
    make_case(chamber, "Won", status="disposed", outcome="allowed", disposal_date=TODAY)
    make_case(
        chamber, "Settled", status="disposed", outcome="settled", disposal_date=TODAY - dt.timedelta(days=400)
    )
    Hearing.objects.create(chamber=chamber, case=active, hearing_date=TODAY, purpose="Arguments")
    Hearing.objects.create(
        chamber=chamber, case=active, hearing_date=TODAY - dt.timedelta(days=3)
    )  # not written
    Payment.objects.create(
        chamber=chamber,
        client=client,
        case=active,
        date=TODAY,
        amount=Decimal("5000"),
        mode="cash",
        receipt_number=1,
    )
    active.assigned_members.add(world["m_junior_a"])
    return active


def test_owner_dashboard_numbers_come_from_records(world, data):
    body = client_for(world["owner_a"]).get("/api/v1/dashboard/").json()
    assert body["counts"] == {"total": 4, "active": 1, "pending": 1, "disposed": 2, "disposed_in_period": 1}
    assert body["outcomes"]["allowed"] == 1 and body["outcomes"]["settled"] == 1
    assert [h["case"]["title"] for h in body["hearings_today"]] == ["Active one"]
    assert body["overdue_diary"]["count"] == 1
    assert body["finance"] == {
        "received_in_period": "5000.00",
        "outstanding": "15000.00",
        "agreed_total": "20000.00",
    }
    assert body["appointments_today"] is None  # Phase 6, not a fake zero
    assert body["tasks_today"] == {"due_today": 0, "overdue": 0, "items": []}
    assert body["pending_reviews"] == {"count": 0, "items": []}


def test_junior_dashboard_is_limited_to_visible_cases_and_hides_money(world, data):
    body = client_for(world["junior_a"]).get("/api/v1/dashboard/").json()
    assert body["counts"]["total"] == 1
    assert body["finance"] is None


def test_dashboard_filters_and_validation(world, data):
    owner = client_for(world["owner_a"])
    assert owner.get("/api/v1/dashboard/?court=supreme-court").json()["counts"]["total"] == 0
    assert owner.get("/api/v1/dashboard/?from=2026-12-31&to=2026-01-01").status_code == 400
    other = client_for(world["owner_b"]).get("/api/v1/dashboard/").json()
    assert other["counts"]["total"] == 0 and other["hearings_today"] == []
