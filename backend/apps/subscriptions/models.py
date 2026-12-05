"""Subscriptions: plans and limits (stored in the database), webhook-verified subscriptions,
payment events (idempotent), GST invoices and monthly usage counters.

The only online payments on the platform are advocates' subscriptions (PROMPT.md B8).
There is deliberately no relation from anything here to the client directory: a plan never
changes who is listed or in what order (A6.5, test in tests/test_subscriptions.py).
"""

from __future__ import annotations

from decimal import Decimal

from django.conf import settings
from django.core.validators import RegexValidator
from django.db import models
from django.db.models import Q

from apps.core.models import PublicIdModel, TimeStampedModel

# Limit keys. A missing or null value means "no limit".
LIMIT_KEYS = ("active_cases", "juniors", "storage_mb", "ai_queries_month", "ocr_pages_month")
MONTHLY_KEYS = ("ai_queries_month", "ocr_pages_month")  # counted per calendar month (India time)


class Plan(TimeStampedModel):
    class Kind(models.TextChoices):
        BASE = "base", "Plan"
        ADDON = "addon", "Add-on"

    code = models.SlugField(max_length=30, unique=True)
    kind = models.CharField(max_length=10, choices=Kind.choices, default=Kind.BASE)
    name_en = models.CharField(max_length=80)
    name_mr = models.CharField(max_length=80)
    description_en = models.CharField(max_length=300, blank=True)
    description_mr = models.CharField(max_length=300, blank=True)
    # Prices in rupees, before GST.
    price_monthly = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0"))
    price_yearly = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0"))
    gst_rate = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("18.00"))
    # {key: int | None}; for add-ons the numbers are added to the base plan's.
    limits = models.JSONField(default=dict, blank=True)
    is_active = models.BooleanField(default=True)
    sort_order = models.PositiveSmallIntegerField(default=0)
    # Plan ids created in the payment provider's dashboard (Razorpay plans cannot be edited there).
    provider_plan_monthly = models.CharField(max_length=60, blank=True)
    provider_plan_yearly = models.CharField(max_length=60, blank=True)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )

    class Meta:
        ordering = ["sort_order", "code"]

    def __str__(self) -> str:
        return self.code

    @property
    def is_free(self) -> bool:
        return self.price_monthly == 0 and self.price_yearly == 0

    def price(self, period: str) -> Decimal:
        return self.price_yearly if period == "yearly" else self.price_monthly

    def provider_plan(self, period: str) -> str:
        return self.provider_plan_yearly if period == "yearly" else self.provider_plan_monthly


gstin_validator = RegexValidator(
    r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][0-9A-Z]Z[0-9A-Z]$", "Enter a valid 15-character GSTIN."
)


class BillingProfile(TimeStampedModel):
    """Who the invoices are made out to (one per chamber). GSTIN is optional."""

    chamber = models.OneToOneField("chambers.Chamber", on_delete=models.CASCADE, related_name="billing")
    legal_name = models.CharField(max_length=200)
    gstin = models.CharField(max_length=15, blank=True, validators=[gstin_validator])
    address = models.TextField(max_length=500, blank=True)
    state = models.CharField(max_length=60)
    email = models.EmailField(blank=True)

    def __str__(self) -> str:
        return self.legal_name


class BillingSettings(models.Model):
    """The platform's own details printed on invoices (singleton, edited in the admin console)."""

    legal_name = models.CharField(max_length=200, blank=True)
    gstin = models.CharField(max_length=15, blank=True, validators=[gstin_validator])
    address = models.TextField(max_length=500, blank=True)
    state = models.CharField(max_length=60, default="Maharashtra")
    sac_code = models.CharField(
        max_length=10, blank=True, help_text="Service code for the invoice; set by the platform's accountant."
    )
    invoice_prefix = models.CharField(max_length=10, default="AA")
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )

    def __str__(self) -> str:
        return "Billing settings"

    @classmethod
    def current(cls) -> BillingSettings:
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj

    @property
    def is_tax_invoice_ready(self) -> bool:
        return bool(self.legal_name and self.gstin and self.address)


class Subscription(PublicIdModel, TimeStampedModel):
    class Status(models.TextChoices):
        CREATED = "created", "Waiting for payment"
        AUTHENTICATED = "authenticated", "Payment authorised, starts later"
        ACTIVE = "active", "Active"
        PAST_DUE = "past_due", "Payment failed, retrying"
        HALTED = "halted", "Stopped: payments failed"
        CANCELLED = "cancelled", "Cancelled"
        EXPIRED = "expired", "Ended"
        ABANDONED = "abandoned", "Not paid"

    class Period(models.TextChoices):
        MONTHLY = "monthly", "Monthly"
        YEARLY = "yearly", "Yearly"

    chamber = models.ForeignKey("chambers.Chamber", on_delete=models.CASCADE, related_name="subscriptions")
    plan = models.ForeignKey(Plan, on_delete=models.PROTECT, related_name="subscriptions")
    kind = models.CharField(max_length=10, choices=Plan.Kind.choices, default=Plan.Kind.BASE)
    period = models.CharField(max_length=10, choices=Period.choices, default=Period.MONTHLY)
    status = models.CharField(max_length=15, choices=Status.choices, default=Status.CREATED)
    provider = models.CharField(max_length=20)
    provider_subscription_id = models.CharField(max_length=60, unique=True)
    checkout_url = models.CharField(max_length=300, blank=True)
    # The subscription this one replaces (plan change); it is cancelled when this one starts.
    replaces = models.ForeignKey("self", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    starts_at = models.DateTimeField(null=True, blank=True)  # set for changes that wait for the period end
    current_period_start = models.DateTimeField(null=True, blank=True)
    current_period_end = models.DateTimeField(null=True, blank=True)
    cancel_at_period_end = models.BooleanField(default=False)
    activated_at = models.DateTimeField(null=True, blank=True)
    ended_at = models.DateTimeField(null=True, blank=True)
    last_event_at = models.DateTimeField(null=True, blank=True)  # provider time of the last applied event
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["chamber", "kind", "status"])]
        constraints = [
            # at most one subscription per chamber and kind whose limits apply
            models.UniqueConstraint(
                fields=["chamber", "kind"],
                condition=Q(status__in=["active", "past_due"]),
                name="one_live_subscription_per_kind",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.chamber_id} {self.plan_id} {self.status}"

    LIVE = (Status.ACTIVE, Status.PAST_DUE)  # the plan's limits apply
    OPEN = (Status.CREATED, Status.AUTHENTICATED, Status.ACTIVE, Status.PAST_DUE)


class PaymentEvent(models.Model):
    """Every webhook received. ``event_id`` is unique, so a repeated delivery is applied once."""

    class Result(models.TextChoices):
        APPLIED = "applied", "Applied"
        DUPLICATE = "duplicate", "Duplicate (already applied)"
        LATE = "late", "Late (older than the last applied event)"
        IGNORED = "ignored", "Ignored (not for a known subscription or not used)"
        REJECTED = "rejected", "Rejected (bad signature)"
        ERROR = "error", "Error"

    provider = models.CharField(max_length=20)
    event_id = models.CharField(max_length=100, unique=True)
    event_type = models.CharField(max_length=60, blank=True)
    signature_valid = models.BooleanField(default=False)
    # Only the fields we use (ids, amounts, status, dates) - never card or contact details.
    payload = models.JSONField(default=dict, blank=True)
    subscription = models.ForeignKey(
        Subscription, null=True, blank=True, on_delete=models.SET_NULL, related_name="events"
    )
    result = models.CharField(max_length=10, choices=Result.choices, blank=True)
    message = models.CharField(max_length=300, blank=True)
    occurred_at = models.DateTimeField(null=True, blank=True)  # provider time
    received_at = models.DateTimeField(auto_now_add=True)
    processed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-received_at", "-id"]

    def __str__(self) -> str:
        return f"{self.event_type} {self.event_id}"


class InvoiceSequence(models.Model):
    """Gap-free invoice numbers per financial year (April-March)."""

    financial_year = models.CharField(max_length=7, unique=True)  # e.g. 2026-27
    last_number = models.PositiveIntegerField(default=0)

    def __str__(self) -> str:
        return f"{self.financial_year}: {self.last_number}"


class Invoice(PublicIdModel):
    number = models.CharField(max_length=40, unique=True)
    subscription = models.ForeignKey(Subscription, on_delete=models.PROTECT, related_name="invoices")
    chamber = models.ForeignKey("chambers.Chamber", on_delete=models.PROTECT, related_name="invoices")
    provider_payment_id = models.CharField(max_length=60, unique=True)  # one invoice per payment
    plan_name = models.CharField(max_length=80)
    period = models.CharField(max_length=10)
    period_start = models.DateTimeField(null=True, blank=True)
    period_end = models.DateTimeField(null=True, blank=True)
    # Rupees. total = taxable + cgst + sgst + igst (the amount actually paid).
    taxable_amount = models.DecimalField(max_digits=12, decimal_places=2)
    gst_rate = models.DecimalField(max_digits=5, decimal_places=2)
    cgst = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0"))
    sgst = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0"))
    igst = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0"))
    total = models.DecimalField(max_digits=12, decimal_places=2)
    # Snapshots, so an invoice never changes after it is issued.
    buyer = models.JSONField(default=dict)
    supplier = models.JSONField(default=dict)
    test_mode = models.BooleanField(default=True)
    issued_at = models.DateTimeField()

    class Meta:
        ordering = ["-issued_at", "-id"]

    def __str__(self) -> str:
        return self.number


class UsageCounter(models.Model):
    """Monthly usage (AI questions, OCR pages) per chamber; ``period`` is YYYY-MM in India time."""

    chamber = models.ForeignKey("chambers.Chamber", on_delete=models.CASCADE, related_name="usage_counters")
    metric = models.CharField(max_length=30)
    period = models.CharField(max_length=7)
    count = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["chamber", "metric", "period"], name="one_usage_counter"),
        ]

    def __str__(self) -> str:
        return f"{self.chamber_id} {self.metric} {self.period}: {self.count}"
