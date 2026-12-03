"""Chamber clients and the fees ledger.

The ledger only RECORDS money paid directly to the advocate (PROMPT.md A6.2);
no money passes through the platform. Ledger rows are never edited or deleted —
a wrong entry is voided with a reason and stays visible.
"""

from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q

from apps.core.models import PublicIdModel, TimeStampedModel


class Client(PublicIdModel, TimeStampedModel):
    class Language(models.TextChoices):
        EN = "en", "English"
        MR = "mr", "मराठी"

    chamber = models.ForeignKey("chambers.Chamber", on_delete=models.CASCADE, related_name="clients")
    name = models.CharField(max_length=200)
    phone = models.CharField(max_length=20, blank=True)
    whatsapp_phone = models.CharField(max_length=20, blank=True, help_text="Leave blank if same as phone")
    email = models.EmailField(blank=True)
    address = models.TextField(blank=True)
    city = models.CharField(max_length=100, blank=True)
    preferred_language = models.CharField(max_length=5, choices=Language.choices, default=Language.MR)
    notes = models.TextField(blank=True)
    is_archived = models.BooleanField(default=False)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+"
    )

    class Meta:
        ordering = ["name"]
        indexes = [models.Index(fields=["chamber", "name"])]

    def __str__(self) -> str:
        return self.name


class PaymentMode(models.TextChoices):
    CASH = "cash", "Cash"
    UPI = "upi", "UPI"
    BANK = "bank", "Bank transfer"
    CHEQUE = "cheque", "Cheque"


class LedgerEntry(PublicIdModel, TimeStampedModel):
    chamber = models.ForeignKey("chambers.Chamber", on_delete=models.CASCADE)
    client = models.ForeignKey(Client, on_delete=models.PROTECT)
    case = models.ForeignKey("cases.Case", null=True, blank=True, on_delete=models.PROTECT)
    date = models.DateField()
    amount = models.DecimalField(
        max_digits=12, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))]
    )
    note = models.CharField(max_length=300, blank=True)
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+"
    )
    voided_at = models.DateTimeField(null=True, blank=True)
    voided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    void_reason = models.CharField(max_length=300, blank=True)

    class Meta:
        abstract = True
        ordering = ["-date", "-id"]


class Payment(LedgerEntry):
    """Fee received directly by the advocate (recorded only)."""

    mode = models.CharField(max_length=10, choices=PaymentMode.choices)
    reference = models.CharField(max_length=100, blank=True, help_text="UPI ref / cheque no. / bank ref")
    receipt_number = models.PositiveIntegerField()

    class Meta(LedgerEntry.Meta):
        constraints = [
            models.UniqueConstraint(fields=["chamber", "receipt_number"], name="unique_receipt_per_chamber")
        ]

    def __str__(self) -> str:
        return f"Receipt {self.receipt_number}"


class Expense(LedgerEntry):
    """Out-of-pocket expense recoverable from the client (court fee, stamp, travel...)."""

    def __str__(self) -> str:
        return f"Expense {self.amount}"


ACTIVE = Q(voided_at__isnull=True)
