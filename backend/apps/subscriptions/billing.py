"""Subscribe, change plan, cancel, webhooks, invoices.

Rules (D-128..D-130):
* A plan's limits apply only after a **verified webhook** activates the subscription - never
  because the browser said the payment went through.
* Webhooks: HMAC-SHA256 signature checked on the raw body; ``event_id`` is unique, so a
  repeated delivery is applied once; an event older than the last applied one does not change
  the status (but a payment it reports still gets its invoice). Bad signatures are rejected
  and not stored under the sender's event id (a forger cannot block a real event id).
* Upgrade = a new subscription that starts now; the old one is cancelled when the new one is
  activated. Downgrade / monthly-to-yearly = a new subscription that starts when the current
  period ends; the current one is cancelled at its period end.
* Cancel = at the end of the paid period; then the chamber is on Free.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import logging
from decimal import ROUND_HALF_UP, Decimal

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.audit import service as audit
from apps.notifications.service import notify

from . import providers
from .models import (
    BillingProfile,
    BillingSettings,
    Invoice,
    InvoiceSequence,
    PaymentEvent,
    Plan,
    Subscription,
)

log = logging.getLogger(__name__)
S = Subscription.Status
CENT = Decimal("0.01")
GRACE = dt.timedelta(days=3)  # a renewal payment may arrive a little after the period end
CHECKOUT_TTL = dt.timedelta(days=2)


def _ts(value) -> dt.datetime | None:
    try:
        return dt.datetime.fromtimestamp(int(value), tz=dt.UTC) if value else None
    except (TypeError, ValueError, OSError):
        return None


def _monthly(plan: Plan, period: str) -> Decimal:
    return plan.price_yearly / 12 if period == "yearly" else plan.price_monthly


def _owner_notice(sub: Subscription, kind: str, title: str, body: str, key: str) -> None:
    notify(
        user=sub.chamber.owner, chamber=sub.chamber, kind=kind, title=title, body=body,
        link="/app/subscription", dedupe_key=f"sub:{sub.pk}:{key}", email=True,
    )  # fmt: skip


# ------------------------------------------------------------------------------- checkout


@transaction.atomic
def start_checkout(*, chamber, user, plan: Plan, period: str, request=None) -> Subscription:
    if period not in Subscription.Period.values:
        raise ValidationError({"period": ["Choose monthly or yearly."]})
    if not plan.is_active or plan.is_free:
        raise ValidationError({"plan": ["Choose a paid plan. To move to Free, cancel the current plan."]})
    if plan.price(period) <= 0:
        raise ValidationError({"period": ["This plan is not sold for that period."]})
    if not BillingProfile.objects.filter(chamber=chamber).exists():
        raise ValidationError(
            {"billing": ["Add the billing name and state first (they are printed on the invoice)."]},
            code="billing_details_required",
        )
    # one open checkout at a time per kind; an unpaid earlier one is dropped
    Subscription.objects.filter(chamber=chamber, kind=plan.kind, status=S.CREATED).update(
        status=S.ABANDONED, ended_at=timezone.now()
    )
    _drop_scheduled(chamber, plan.kind)
    current = (
        Subscription.objects.select_for_update()
        .filter(chamber=chamber, kind=plan.kind, status__in=Subscription.LIVE)
        .first()
    )
    starts_at = None
    if current is not None:
        if current.plan_id == plan.pk and current.period == period and not current.cancel_at_period_end:
            raise ValidationError({"plan": ["You are already on this plan."]}, code="same_plan")
        upgrade = current.status == S.PAST_DUE or _monthly(plan, period) > _monthly(
            current.plan, current.period
        )
        if not upgrade and current.current_period_end and current.current_period_end > timezone.now():
            starts_at = current.current_period_end
    provider = providers.get()
    created = provider.create(
        plan_id=plan.provider_plan(period),
        period=period,
        start_at=int(starts_at.timestamp()) if starts_at else None,
        notes={"chamber": str(chamber.public_id), "plan": plan.code, "period": period},
    )
    sub = Subscription.objects.create(
        chamber=chamber, plan=plan, kind=plan.kind, period=period, provider=providers.name(),
        provider_subscription_id=created.id, checkout_url=created.checkout_url, replaces=current,
        starts_at=starts_at, created_by=user,
    )  # fmt: skip
    if sub.provider == "simulated":
        sub.checkout_url = f"/app/subscription/checkout/{sub.public_id}"
        sub.save(update_fields=["checkout_url"])
    audit.record(
        "subscription.checkout", request=request, chamber=chamber, obj=sub,
        metadata={"plan": plan.code, "period": period, "change": "scheduled" if starts_at else "now"},
    )  # fmt: skip
    return sub


def _drop_scheduled(chamber, kind: str) -> None:
    """A later plan change replaces one that was waiting for the period end."""
    for old in Subscription.objects.filter(chamber=chamber, kind=kind, status=S.AUTHENTICATED):
        try:
            providers.get().cancel(old.provider_subscription_id, at_cycle_end=False)
        except providers.ProviderError:
            log.warning("could not cancel scheduled subscription %s at the provider", old.pk)
        old.status, old.ended_at = S.CANCELLED, timezone.now()
        old.save(update_fields=["status", "ended_at", "updated_at"])


@transaction.atomic
def cancel(sub: Subscription, *, user, request=None) -> Subscription:
    """Cancel at the end of the paid period (nothing is refunded; limits stay until then)."""
    sub = Subscription.objects.select_for_update().get(pk=sub.pk)
    if sub.status in (S.CREATED, S.AUTHENTICATED):
        if sub.status == S.AUTHENTICATED:
            providers.get().cancel(sub.provider_subscription_id, at_cycle_end=False)
        sub.status, sub.ended_at = (S.ABANDONED if sub.status == S.CREATED else S.CANCELLED), timezone.now()
        sub.save(update_fields=["status", "ended_at", "updated_at"])
    elif sub.status in Subscription.LIVE:
        if (
            sub.cancel_at_period_end
            and Subscription.objects.filter(
                chamber=sub.chamber, kind=sub.kind, status=S.AUTHENTICATED
            ).exists()
        ):
            _drop_scheduled(sub.chamber, sub.kind)  # the waiting plan change is dropped too: plain cancel
        elif sub.cancel_at_period_end:
            raise ValidationError(
                {"non_field_errors": ["This plan is already set to end."]}, code="already_cancelled"
            )
        providers.get().cancel(sub.provider_subscription_id, at_cycle_end=True)
        sub.cancel_at_period_end = True
        sub.save(update_fields=["cancel_at_period_end", "updated_at"])
        _drop_scheduled(sub.chamber, sub.kind)
    else:
        raise ValidationError({"non_field_errors": ["This subscription has already ended."]}, code="ended")
    audit.record("subscription.cancel", request=request, actor=user, chamber=sub.chamber, obj=sub,
                 metadata={"plan": sub.plan.code, "status": sub.status})  # fmt: skip
    return sub


# ------------------------------------------------------------------------------- webhooks


class WebhookRejected(Exception):
    pass


def _slim(data: dict) -> dict:
    """Keep only what billing uses; card, bank, email and phone details are dropped."""
    payload = data.get("payload") or {}
    sub = ((payload.get("subscription") or {}).get("entity")) or {}
    pay = ((payload.get("payment") or {}).get("entity")) or {}
    keep_sub = (
        "id",
        "plan_id",
        "status",
        "current_start",
        "current_end",
        "start_at",
        "ended_at",
        "charge_at",
    )
    keep_pay = ("id", "amount", "currency", "status", "created_at", "error_code", "error_description")
    return {
        "event": data.get("event", ""),
        "created_at": data.get("created_at"),
        "subscription": {k: sub.get(k) for k in keep_sub if k in sub},
        "payment": {k: pay.get(k) for k in keep_pay if k in pay},
    }


def handle_webhook(body: bytes, signature: str, event_id: str, *, provider: str = "razorpay") -> PaymentEvent:
    """Verify and apply one webhook. Returns the stored event (existing one for a repeat)."""
    if not providers.signature_ok(body, signature):
        audit.record("payment.webhook_rejected", metadata={"provider": provider, "bytes": len(body)})
        raise WebhookRejected()
    try:
        data = json.loads(body)
        if not isinstance(data, dict):
            raise ValueError
    except ValueError as exc:
        raise WebhookRejected() from exc
    slim = _slim(data)
    event_id = (event_id or "").strip()[:100] or "sha256:" + hashlib.sha256(body).hexdigest()
    try:
        with transaction.atomic():
            ev = PaymentEvent.objects.create(
                provider=provider, event_id=event_id, event_type=str(slim["event"])[:60],
                signature_valid=True, payload=slim, occurred_at=_ts(slim["created_at"]),
            )  # fmt: skip
    except IntegrityError:
        ev = PaymentEvent.objects.get(event_id=event_id)
        if ev.result != PaymentEvent.Result.ERROR:  # applied once already; a failed one is retried
            log.info("duplicate payment event %s ignored", ev.pk)
            ev.result_for_caller = PaymentEvent.Result.DUPLICATE
            return ev
    try:
        with transaction.atomic():
            result, message, sub = _apply(slim, ev.occurred_at)
    except Exception as exc:  # noqa: BLE001 - recorded; the provider will retry
        log.error("payment event %s failed: %s", ev.pk, type(exc).__name__)
        result, message, sub = PaymentEvent.Result.ERROR, type(exc).__name__, None
    ev.result, ev.message, ev.subscription, ev.processed_at = result, message[:300], sub, timezone.now()
    ev.save(update_fields=["result", "message", "subscription", "processed_at"])
    ev.result_for_caller = result
    return ev


def _apply(e: dict, occurred: dt.datetime | None):
    R = PaymentEvent.Result
    etype, ent = e["event"], e["subscription"]
    if not ent.get("id"):
        return R.IGNORED, "no subscription in the event", None
    sub = (
        Subscription.objects.select_for_update()
        .select_related("plan", "chamber__owner")
        .filter(provider_subscription_id=ent["id"])
        .first()
    )
    if sub is None:
        return R.IGNORED, "unknown subscription", None
    if (
        sub.provider == "razorpay"
        and ent.get("plan_id")
        and ent["plan_id"] != sub.plan.provider_plan(sub.period)
    ):
        return R.ERROR, "plan id does not match the subscription", sub
    late = bool(occurred and sub.last_event_at and occurred < sub.last_event_at)
    if etype == "subscription.charged":
        invoice = _invoice(sub, e["payment"], ent)
        if late:
            return R.LATE, f"late charge; invoice {invoice.number if invoice else '-'}", sub
        _activate(sub, ent)
        _seen(sub, occurred)
        return R.APPLIED, f"invoice {invoice.number}" if invoice else "charged", sub
    if late:
        return R.LATE, "older than the last applied event", sub
    if etype == "subscription.activated":
        _activate(sub, ent)
    elif etype == "subscription.authenticated":
        if sub.status == S.CREATED and sub.starts_at and sub.starts_at > timezone.now():
            sub.status = S.AUTHENTICATED
            sub.save(update_fields=["status", "updated_at"])
            old = sub.replaces
            if old is not None and old.status in Subscription.LIVE and not old.cancel_at_period_end:
                # the new plan takes over at the period end: stop the old one renewing
                old.cancel_at_period_end = True
                old.save(update_fields=["cancel_at_period_end", "updated_at"])
                pid = old.provider_subscription_id
                transaction.on_commit(lambda: _cancel_quietly(pid, at_cycle_end=True))
    elif etype == "subscription.pending":
        if sub.status == S.ACTIVE:
            sub.status = S.PAST_DUE
            sub.save(update_fields=["status", "updated_at"])
            _owner_notice(sub, "subscription.past_due", "Subscription payment failed",
                          "The renewal payment did not go through; the payment service will try again. "
                          "Check your payment method.", f"pending:{ent.get('charge_at')}")  # fmt: skip
    elif etype in ("subscription.halted", "subscription.cancelled", "subscription.completed"):
        ended = {"subscription.halted": S.HALTED, "subscription.completed": S.EXPIRED}.get(etype, S.CANCELLED)
        if sub.status not in (S.CANCELLED, S.EXPIRED, S.HALTED, S.ABANDONED):
            _end(sub, ended)
    elif etype == "payment.failed":
        _owner_notice(sub, "subscription.payment_failed", "Payment failed",
                      "The payment for your subscription did not go through. You can try again.",
                      f"failed:{e['payment'].get('id', '')}")  # fmt: skip
    else:
        return R.IGNORED, f"event {etype} not used", sub
    _seen(sub, occurred)
    return R.APPLIED, etype, sub


def _seen(sub: Subscription, occurred) -> None:
    if occurred and (sub.last_event_at is None or occurred > sub.last_event_at):
        sub.last_event_at = occurred
        sub.save(update_fields=["last_event_at", "updated_at"])


def _activate(sub: Subscription, ent: dict) -> None:
    now = timezone.now()
    start, end = _ts(ent.get("current_start")), _ts(ent.get("current_end"))
    if sub.status not in Subscription.LIVE:
        # the subscription being replaced ends now (or has ended at its period end already)
        for old in (
            Subscription.objects.select_for_update()
            .filter(chamber=sub.chamber, kind=sub.kind, status__in=Subscription.LIVE)
            .exclude(pk=sub.pk)
        ):
            if not old.cancel_at_period_end:
                transaction.on_commit(lambda pid=old.provider_subscription_id: _cancel_quietly(pid))
            _end(old, S.CANCELLED, notify_owner=False)
        sub.status, sub.activated_at = S.ACTIVE, sub.activated_at or now
        _owner_notice(sub, "subscription.active", f"Plan active: {sub.plan.name_en}",
                      "Your payment was confirmed and the plan is now active.", "active")  # fmt: skip
        audit.record("subscription.activated", chamber=sub.chamber, obj=sub, metadata={"plan": sub.plan.code})
    elif sub.status == S.PAST_DUE:
        sub.status = S.ACTIVE
    sub.current_period_start = start or sub.current_period_start or now
    sub.current_period_end = end or sub.current_period_end
    sub.save()


def _cancel_quietly(provider_id: str, at_cycle_end: bool = False) -> None:
    try:
        providers.get().cancel(provider_id, at_cycle_end=at_cycle_end)
    except providers.ProviderError:
        log.warning("could not cancel a replaced subscription at the provider")


def _end(sub: Subscription, status: str, notify_owner: bool = True) -> None:
    sub.status, sub.ended_at = status, timezone.now()
    sub.save(update_fields=["status", "ended_at", "updated_at"])
    audit.record("subscription.ended", chamber=sub.chamber, obj=sub, metadata={"status": status})
    waiting = Subscription.objects.filter(replaces=sub, status__in=[S.AUTHENTICATED, S.ACTIVE]).exists()
    if notify_owner and not waiting:
        _owner_notice(sub, "subscription.ended", f"Plan ended: {sub.plan.name_en}",
                      "Your chamber is now on the Free plan. Nothing was deleted; adding more above the "
                      "Free limits needs a paid plan.", f"ended:{status}")  # fmt: skip


# ------------------------------------------------------------------------------- invoices


def financial_year(when: dt.datetime) -> str:
    d = timezone.localtime(when)
    start = d.year if d.month >= 4 else d.year - 1
    return f"{start}-{(start + 1) % 100:02d}"


def _next_number(prefix: str, when) -> str:
    fy = financial_year(when)
    seq, _ = InvoiceSequence.objects.get_or_create(financial_year=fy)
    seq = InvoiceSequence.objects.select_for_update().get(pk=seq.pk)
    seq.last_number += 1
    seq.save(update_fields=["last_number"])
    return f"{prefix}/{fy}/{seq.last_number:06d}"


def split_gst(total: Decimal, rate: Decimal, same_state: bool) -> dict:
    """The amount paid includes GST: taxable = total / (1 + rate)."""
    taxable = (total * 100 / (100 + rate)).quantize(CENT, ROUND_HALF_UP)
    tax = total - taxable
    if same_state:
        cgst = (tax / 2).quantize(CENT, ROUND_HALF_UP)
        return {"taxable_amount": taxable, "cgst": cgst, "sgst": tax - cgst, "igst": Decimal("0")}
    return {"taxable_amount": taxable, "cgst": Decimal("0"), "sgst": Decimal("0"), "igst": tax}


def _invoice(sub: Subscription, pay: dict, ent: dict) -> Invoice | None:
    pid = str(pay.get("id") or "")
    if not pid or pay.get("status") not in (None, "captured", "authorized"):
        return None
    existing = Invoice.objects.filter(provider_payment_id=pid).first()
    if existing:
        return existing
    total = (Decimal(int(pay.get("amount") or 0)) / 100).quantize(CENT)
    bs = BillingSettings.current()
    bp = BillingProfile.objects.filter(chamber=sub.chamber).first()
    buyer_state = (bp.state if bp else "").strip().lower()
    issued = _ts(pay.get("created_at")) or timezone.now()
    inv = Invoice.objects.create(
        number=_next_number(bs.invoice_prefix, issued), subscription=sub, chamber=sub.chamber,
        provider_payment_id=pid, plan_name=sub.plan.name_en, period=sub.period,
        period_start=_ts(ent.get("current_start")), period_end=_ts(ent.get("current_end")),
        gst_rate=sub.plan.gst_rate, total=total,
        **split_gst(total, sub.plan.gst_rate, buyer_state == bs.state.strip().lower()),
        buyer={"legal_name": bp.legal_name if bp else sub.chamber.name, "gstin": bp.gstin if bp else "",
               "address": bp.address if bp else "", "state": bp.state if bp else "", "email": bp.email if bp else ""},
        supplier={"legal_name": bs.legal_name, "gstin": bs.gstin, "address": bs.address, "state": bs.state,
                  "sac_code": bs.sac_code},
        test_mode=sub.provider == "simulated" or settings.RAZORPAY_KEY_ID.startswith("rzp_test_")
        or not settings.RAZORPAY_KEY_ID,
        issued_at=issued,
    )  # fmt: skip
    audit.record("invoice.issued", chamber=sub.chamber, obj=inv, metadata={"number": inv.number})
    return inv


# ------------------------------------------------------------------------------- simulated checkout


def simulated_events(sub: Subscription, outcome: str) -> list[dict]:
    """Razorpay-shaped events the simulated checkout sends (signed like real webhooks)."""
    now = timezone.now()
    start = sub.starts_at if sub.starts_at and sub.starts_at > now else now
    end = start + (dt.timedelta(days=365) if sub.period == "yearly" else dt.timedelta(days=30))
    ent = {"id": sub.provider_subscription_id, "plan_id": sub.plan.provider_plan(sub.period),
           "current_start": int(start.timestamp()), "current_end": int(end.timestamp())}  # fmt: skip
    t = int(now.timestamp())
    if outcome == "failure":
        pay = {"id": f"sim_pay_{sub.pk}_{t}_f", "amount": 0, "status": "failed",
               "error_description": "Simulated failure"}  # fmt: skip
        return [{"event": "payment.failed", "created_at": t,
                 "payload": {"subscription": {"entity": ent}, "payment": {"entity": pay}}}]  # fmt: skip
    if sub.starts_at and sub.starts_at > now:
        return [
            {
                "event": "subscription.authenticated",
                "created_at": t,
                "payload": {"subscription": {"entity": ent}},
            }
        ]
    price = sub.plan.price(sub.period)
    amount = int((price * (100 + sub.plan.gst_rate)).quantize(Decimal("1"), ROUND_HALF_UP))  # paise
    pay = {
        "id": f"sim_pay_{sub.pk}_{t}",
        "amount": amount,
        "currency": "INR",
        "status": "captured",
        "created_at": t,
    }
    return [
        {"event": "subscription.activated", "created_at": t, "payload": {"subscription": {"entity": ent}}},
        {"event": "subscription.charged", "created_at": t,
         "payload": {"subscription": {"entity": ent}, "payment": {"entity": pay}}},
    ]  # fmt: skip


def send_simulated(sub: Subscription, outcome: str) -> list[PaymentEvent]:
    out = []
    for i, event in enumerate(simulated_events(sub, outcome)):
        body = json.dumps(event).encode()
        eid = f"sim_evt_{sub.pk}_{event['created_at']}_{i}_{event['event']}"
        out.append(handle_webhook(body, providers.sign(body), eid, provider="simulated"))
    return out


# ------------------------------------------------------------------------------- housekeeping


def housekeeping(now=None) -> dict:
    """Periodic: end subscriptions whose paid period is over, drop stale checkouts, and (simulated
    provider only) start plan changes that were waiting for the period end."""
    now = now or timezone.now()
    counts = {"ended": 0, "abandoned": 0, "started": 0}
    counts["abandoned"] = Subscription.objects.filter(
        status=S.CREATED, created_at__lt=now - CHECKOUT_TTL
    ).update(status=S.ABANDONED, ended_at=now)
    for sub in Subscription.objects.filter(status__in=Subscription.LIVE, current_period_end__isnull=False):
        due = sub.current_period_end if sub.cancel_at_period_end else sub.current_period_end + GRACE
        if due <= now:
            with transaction.atomic():
                _end(sub, S.CANCELLED if sub.cancel_at_period_end else S.EXPIRED)
            counts["ended"] += 1
    if providers.name() == "simulated" and settings.PAYMENTS_SIMULATED_ALLOWED:
        for sub in Subscription.objects.filter(status=S.AUTHENTICATED, starts_at__lte=now):
            sub.starts_at = None
            sub.save(update_fields=["starts_at"])
            send_simulated(sub, "success")
            counts["started"] += 1
    return counts
