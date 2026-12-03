import io
from decimal import Decimal

import pytest

from apps.clients.models import Payment
from apps.core.formatting import format_inr

from .conftest import client_for, make_case, make_client

pytestmark = pytest.mark.django_db


@pytest.fixture
def setup(world):
    client = make_client(world["chamber_a"], "श्री. क्षितिज ज्ञानेश्वर शुद्धे")
    case = make_case(world["chamber_a"], "Kshitij vs. Bank", client=client, fee_agreed=Decimal("10000"))
    return client, case


def pay(c, client, case=None, amount="3000", **extra):
    body = {"date": "2026-11-01", "amount": amount, "mode": "upi", "reference": "UPI123", **extra}
    if case is not None:
        body["case"] = str(case.public_id)
    return c.post(f"/api/v1/clients/{client.public_id}/payments/", body, format="json")


def test_format_inr():
    assert format_inr(Decimal("100000")) == "₹1,00,000"
    assert format_inr(Decimal("12345678.5")) == "₹1,23,45,678.50"
    assert format_inr(999) == "₹999"


def test_balance_and_receipt_numbers(world, setup):
    client, case = setup
    owner = client_for(world["owner_a"])
    first = pay(owner, client, case)
    assert first.status_code == 201 and first.json()["receipt_number"] == 1
    assert pay(owner, client, case, amount="1000").json()["receipt_number"] == 2
    expense = owner.post(
        f"/api/v1/clients/{client.public_id}/expenses/",
        {"date": "2026-11-02", "amount": "500", "note": "Court fee stamp", "case": str(case.public_id)},
        format="json",
    )
    assert expense.status_code == 201
    ledger = owner.get(f"/api/v1/clients/{client.public_id}/ledger/").json()
    assert ledger["balance"] == {
        "fee_agreed": "10000.00",
        "expenses": "500.00",
        "received": "4000.00",
        "outstanding": "6500.00",
    }
    # Another chamber's numbering is independent.
    client_b = make_client(world["chamber_b"], "B client")
    assert pay(client_for(world["owner_b"]), client_b).json()["receipt_number"] == 1


def test_void_is_owner_only_and_keeps_the_entry(world, setup):
    client, case = setup
    owner = client_for(world["owner_a"])
    payment = pay(owner, client, case).json()
    world["m_junior_a"].permissions.update({"fees.view": True, "fees.record": True})
    world["m_junior_a"].save()
    junior = client_for(world["junior_a"])
    assert (
        junior.post(
            f"/api/v1/payments/{payment['public_id']}/void/", {"reason": "x"}, format="json"
        ).status_code
        == 403
    )
    assert (
        owner.post(
            f"/api/v1/payments/{payment['public_id']}/void/", {"reason": "Entered twice"}, format="json"
        ).status_code
        == 204
    )
    ledger = owner.get(f"/api/v1/clients/{client.public_id}/ledger/").json()
    assert ledger["payments"][0]["is_void"] and ledger["payments"][0]["void_reason"] == "Entered twice"
    assert ledger["balance"]["outstanding"] == "10000.00"
    assert (
        owner.post(
            f"/api/v1/payments/{payment['public_id']}/void/", {"reason": "again"}, format="json"
        ).status_code
        == 404
    )


@pytest.mark.parametrize("override", [{"amount": "0"}, {"date": "2999-01-01"}, {"mode": "crypto"}])
def test_payment_validation(world, setup, override):
    client, case = setup
    assert pay(client_for(world["owner_a"]), client, case, **override).status_code == 400


def test_payment_case_must_belong_to_client(world, setup):
    client, _ = setup
    other_case = make_case(world["chamber_a"], "Unrelated")
    assert pay(client_for(world["owner_a"]), client, other_case).status_code == 404


def test_fee_permissions(world, setup):
    client, case = setup
    junior = client_for(world["junior_a"])
    assert junior.get(f"/api/v1/clients/{client.public_id}/ledger/").status_code == 403
    world["m_junior_a"].permissions["fees.view"] = True
    world["m_junior_a"].save()
    assert junior.get(f"/api/v1/clients/{client.public_id}/ledger/").status_code == 200
    assert pay(junior, client, case).status_code == 403  # fees.record still off


def test_clients_crud_and_permissions(world):
    owner = client_for(world["owner_a"])
    created = owner.post(
        "/api/v1/clients/", {"name": "Sunita Kale", "phone": "9822012345", "city": "Pune"}, format="json"
    )
    assert created.status_code == 201
    assert owner.get("/api/v1/clients/?q=sunita").json()["results"][0]["name"] == "Sunita Kale"
    junior = client_for(world["junior_a"])  # clients.view yes, clients.edit no
    assert junior.get("/api/v1/clients/").status_code == 200
    assert junior.post("/api/v1/clients/", {"name": "X Y"}, format="json").status_code == 403
    assert (
        owner.post("/api/v1/clients/", {"name": "Bad phone", "phone": "abc"}, format="json").status_code
        == 400
    )


def test_payment_reminder_message(world, setup):
    client, case = setup
    owner = client_for(world["owner_a"])
    response = owner.post(
        f"/api/v1/clients/{client.public_id}/payment-reminder/",
        {"channel": "whatsapp_link", "language": "mr", "case": str(case.public_id)},
        format="json",
    )
    assert response.status_code == 200, response.json()
    assert "₹10,000" in response.json()["text"] and "बाकी" in response.json()["text"]
    pay(owner, client, case, amount="10000")
    nothing = owner.post(
        f"/api/v1/clients/{client.public_id}/payment-reminder/",
        {"channel": "copy", "case": str(case.public_id)},
        format="json",
    )
    assert nothing.json()["code"] == "nothing_outstanding"


def _chromium_available() -> bool:
    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            p.chromium.launch().close()
        return True
    except Exception:
        return False


@pytest.mark.skipif(not _chromium_available(), reason="Chromium for Playwright is not installed")
def test_receipt_pdf_renders_marathi_conjuncts(world, setup):
    from pypdf import PdfReader

    client, case = setup
    owner = client_for(world["owner_a"])
    payment = pay(owner, client, case, amount="100000").json()
    response = owner.get(f"/api/v1/payments/{payment['public_id']}/receipt/?lang=mr")
    assert response.status_code == 200
    assert response["Content-Type"] == "application/pdf"
    reader = PdfReader(io.BytesIO(response.content))
    font_dict = reader.pages[0]["/Resources"]["/Font"].get_object()
    names = [str(ref.get_object().get("/BaseFont", "")) for ref in font_dict.values()]
    assert any("NotoSansDevanagari" in n for n in names), names  # our bundled font, embedded
    text = reader.pages[0].extract_text()
    # Plain words extract cleanly. Conjuncts are drawn as ligature glyphs, which text extraction
    # cannot map back — their correctness is checked visually in test_pdf_shapes_devanagari_conjuncts.
    for word in ("पावती", "₹1,00,000", "Kshitij vs. Bank"):
        assert word in text, text
    assert (
        client_for(world["owner_b"]).get(f"/api/v1/payments/{payment['public_id']}/receipt/").status_code
        == 404
    )
    assert Payment.objects.count() == 1


def _pdf_bitmap(html: str) -> bytes:
    import pypdfium2 as pdfium

    from apps.core.adapters.pdf import html_to_pdf

    page = pdfium.PdfDocument(html_to_pdf(html))[0]
    return bytes(page.render(scale=2, grayscale=True).buffer)


@pytest.mark.skipif(not _chromium_available(), reason="Chromium for Playwright is not installed")
@pytest.mark.parametrize("word", ["श्री", "क्ष", "ज्ञ", "द्ध"])
def test_pdf_shapes_devanagari_conjuncts(word):
    """A correct conjunct must look different from the same letters forced apart with ZWNJ.

    Without proper shaping both would show the same broken form (letter + visible halant + letter),
    which is the bug many PDF tools have with Marathi.
    """
    halant = word.index("्")
    broken = word[: halant + 1] + "‌" + word[halant + 1 :]
    style = "<p style='font-size:64pt;margin:0'>{}</p>"
    assert _pdf_bitmap(style.format(word)) != _pdf_bitmap(style.format(broken))
