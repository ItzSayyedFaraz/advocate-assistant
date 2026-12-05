"""Invoice PDF (rendered on request from the stored, never-changing invoice row).

Until the platform's legal name, GSTIN and address are filled in (admin console -> Billing),
and for every test-mode payment, the document says plainly that it is **not a tax invoice**.
The layout and GST wording should be confirmed by the platform's accountant (docs/STATUS.md).
"""

from __future__ import annotations

from decimal import Decimal
from html import escape

from django.utils import timezone

from apps.core.adapters.pdf import html_to_pdf

from .models import Invoice


def _money(v: Decimal) -> str:
    return f"₹ {v:,.2f}"


def _date(d) -> str:
    return timezone.localtime(d).strftime("%d-%m-%Y") if d else "-"


def is_tax_invoice(inv: Invoice) -> bool:
    s = inv.supplier or {}
    return not inv.test_mode and bool(s.get("legal_name") and s.get("gstin") and s.get("address"))


def invoice_html(inv: Invoice) -> str:
    s, b = inv.supplier or {}, inv.buyer or {}
    title = "Tax invoice" if is_tax_invoice(inv) else "Payment receipt - not a tax invoice"
    notice = ""
    if inv.test_mode:
        notice = "<p class='warn'>TEST MODE: no real money was charged. This document has no tax value.</p>"
    elif not is_tax_invoice(inv):
        notice = (
            "<p class='warn'>The platform's GST details are not set yet, so this is not a tax invoice.</p>"
        )
    rows = [("Taxable value", inv.taxable_amount)]
    rate = inv.gst_rate
    if inv.igst:
        rows.append((f"IGST @ {rate}%", inv.igst))
    else:
        rows += [(f"CGST @ {rate / 2}%", inv.cgst), (f"SGST @ {rate / 2}%", inv.sgst)]
    tax_rows = "".join(f"<tr><td>{escape(k)}</td><td class='n'>{_money(v)}</td></tr>" for k, v in rows)

    def party(p: dict, heading: str) -> str:
        lines = [f"<strong>{escape(p.get('legal_name') or '-')}</strong>"]
        if p.get("address"):
            lines.append(escape(p["address"]).replace("\n", "<br>"))
        lines.append(f"State: {escape(p.get('state') or '-')}")
        lines.append(f"GSTIN: {escape(p.get('gstin') or 'not registered / not given')}")
        return f"<div class='party'><h3>{heading}</h3>{'<br>'.join(lines)}</div>"

    sac = escape(s.get("sac_code") or "")
    return f"""
<h1>{title}</h1>{notice}
<table class='meta'><tr><td>Number</td><td>{escape(inv.number)}</td></tr>
<tr><td>Date</td><td>{_date(inv.issued_at)}</td></tr>
<tr><td>Payment reference</td><td>{escape(inv.provider_payment_id)}</td></tr>
<tr><td>Place of supply</td><td>{escape(b.get("state") or "-")}</td></tr></table>
<div class='parties'>{party(s, "From")}{party(b, "Billed to")}</div>
<table class='lines'><thead><tr><th>Description</th>{"<th>SAC</th>" if sac else ""}<th class='n'>Amount</th></tr></thead>
<tbody><tr><td>Advocate Assistant subscription - {escape(inv.plan_name)} ({escape(inv.period)})<br>
<small>Period {_date(inv.period_start)} to {_date(inv.period_end)}</small></td>{f"<td>{sac}</td>" if sac else ""}
<td class='n'>{_money(inv.taxable_amount)}</td></tr></tbody></table>
<table class='totals'>{tax_rows}<tr class='total'><td>Total paid</td><td class='n'>{_money(inv.total)}</td></tr></table>
<p class='small'>Prices include GST at the rate shown. Consultation fees between clients and advocates are never
collected by the platform; this is only the advocate's software subscription.</p>
"""


CSS = """
h1{font-size:18pt;margin:0 0 8px} h3{font-size:10pt;margin:0 0 4px;color:#555}
.warn{border:1px solid #b45309;background:#fef3c7;padding:6px;font-weight:bold}
table{border-collapse:collapse;width:100%;margin:8px 0} td,th{padding:4px 6px;text-align:left;vertical-align:top}
.meta td:first-child{width:35%;color:#555} .lines th,.lines td{border-bottom:1px solid #ddd}
.n{text-align:right;white-space:nowrap} .totals{width:55%;margin-left:auto} .total td{font-weight:bold;border-top:2px solid #111}
.parties{display:flex;gap:24px;margin:12px 0} .party{flex:1} .small{font-size:8.5pt;color:#555}
"""


def render(inv: Invoice) -> bytes:
    return html_to_pdf(
        invoice_html(inv), title=inv.number, extra_css=CSS, page_css="@page{size:A4;margin:16mm}"
    )
