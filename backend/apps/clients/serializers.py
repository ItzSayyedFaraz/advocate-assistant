from django.utils import timezone
from rest_framework import serializers

from apps.accounts.models import phone_validator

from .models import Client, Expense, Payment, PaymentMode


class ClientSerializer(serializers.ModelSerializer):
    phone = serializers.CharField(
        max_length=20, required=False, allow_blank=True, validators=[phone_validator]
    )
    whatsapp_phone = serializers.CharField(
        max_length=20, required=False, allow_blank=True, validators=[phone_validator]
    )
    case_count = serializers.SerializerMethodField()

    class Meta:
        model = Client
        fields = [
            "public_id",
            "name",
            "phone",
            "whatsapp_phone",
            "email",
            "address",
            "city",
            "preferred_language",
            "notes",
            "is_archived",
            "case_count",
            "created_at",
        ]
        read_only_fields = ["public_id", "case_count", "created_at"]

    def get_case_count(self, client) -> int:
        return getattr(client, "case_count", None) or client.cases.count()

    def validate_name(self, value: str) -> str:
        value = value.strip()
        if len(value) < 2:
            raise serializers.ValidationError("Enter the client's name.")
        return value


class LedgerEntrySerializer(serializers.ModelSerializer):
    case = serializers.UUIDField(required=False, allow_null=True, write_only=True)
    case_info = serializers.SerializerMethodField()
    recorded_by_name = serializers.CharField(source="recorded_by.full_name", default="", read_only=True)
    is_void = serializers.SerializerMethodField()

    def get_case_info(self, entry) -> dict | None:
        return {"public_id": str(entry.case.public_id), "title": entry.case.title} if entry.case else None

    def get_is_void(self, entry) -> bool:
        return entry.voided_at is not None

    def validate_date(self, value):
        if value > timezone.localdate():
            raise serializers.ValidationError("Date cannot be in the future.")
        return value


class PaymentSerializer(LedgerEntrySerializer):
    mode = serializers.ChoiceField(choices=PaymentMode.choices)

    class Meta:
        model = Payment
        fields = [
            "public_id",
            "receipt_number",
            "date",
            "amount",
            "mode",
            "reference",
            "note",
            "case",
            "case_info",
            "recorded_by_name",
            "is_void",
            "void_reason",
            "created_at",
        ]
        read_only_fields = ["public_id", "receipt_number", "void_reason", "created_at"]


class ExpenseSerializer(LedgerEntrySerializer):
    class Meta:
        model = Expense
        fields = [
            "public_id",
            "date",
            "amount",
            "note",
            "case",
            "case_info",
            "recorded_by_name",
            "is_void",
            "void_reason",
            "created_at",
        ]
        read_only_fields = ["public_id", "void_reason", "created_at"]

    def validate_note(self, value: str) -> str:
        if not value.strip():
            raise serializers.ValidationError("Describe the expense, e.g. court fee stamp.")
        return value


class VoidSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=300)


class PaymentReminderSerializer(serializers.Serializer):
    channel = serializers.ChoiceField(choices=["whatsapp_link", "sms_link", "copy"])
    language = serializers.ChoiceField(choices=["en", "mr"], required=False)
    case = serializers.UUIDField(required=False, allow_null=True)
