from rest_framework import serializers

from apps.cases.models import Stage

from .models import Hearing, HearingVersion


class HearingSerializer(serializers.ModelSerializer):
    stage = serializers.PrimaryKeyRelatedField(queryset=Stage.objects.all(), allow_null=True, required=False)
    stage_name_en = serializers.CharField(source="stage.name_en", default="", read_only=True)
    stage_name_mr = serializers.CharField(source="stage.name_mr", default="", read_only=True)
    is_recorded = serializers.BooleanField(read_only=True)
    has_order_copy = serializers.SerializerMethodField()
    updated_by_name = serializers.CharField(source="updated_by.full_name", default="", read_only=True)
    change_reason = serializers.CharField(write_only=True, required=False, allow_blank=True, max_length=300)
    case = serializers.SerializerMethodField()

    class Meta:
        model = Hearing
        fields = [
            "public_id",
            "case",
            "hearing_date",
            "purpose",
            "stage",
            "stage_name_en",
            "stage_name_mr",
            "what_happened",
            "order_outcome",
            "next_date",
            "next_purpose",
            "is_recorded",
            "has_order_copy",
            "version",
            "updated_by_name",
            "updated_at",
            "change_reason",
        ]
        read_only_fields = ["public_id", "version", "updated_at"]

    def get_has_order_copy(self, h) -> bool:
        return bool(h.order_copy_key)

    def get_case(self, h) -> dict:
        return {
            "public_id": str(h.case.public_id),
            "title": h.case.title,
            "internal_ref": h.case.internal_ref,
        }

    def validate(self, attrs):
        case = self.context["case"]
        stage = attrs.get("stage")
        if stage is not None and stage.case_type_id != case.case_type_id:
            raise serializers.ValidationError({"stage": ["This stage belongs to a different case type."]})
        hearing_date = attrs.get("hearing_date", getattr(self.instance, "hearing_date", None))
        next_date = attrs.get("next_date", getattr(self.instance, "next_date", None))
        if next_date and hearing_date and next_date <= hearing_date:
            raise serializers.ValidationError(
                {"next_date": ["The next date must be after the hearing date."]}
            )
        if (
            self.instance is not None
            and not attrs.get("change_reason", "").strip()
            and self.instance.is_recorded
        ):
            raise serializers.ValidationError(
                {"change_reason": ["Say why you are changing a recorded hearing."]}, code="reason_required"
            )
        if "hearing_date" in attrs:
            clash = case.hearings.filter(hearing_date=attrs["hearing_date"])
            if self.instance is not None:
                clash = clash.exclude(pk=self.instance.pk)
            if clash.exists():
                raise serializers.ValidationError(
                    {"hearing_date": ["This case already has an entry on that date."]}, code="hearing_exists"
                )
        return attrs


class HearingVersionSerializer(serializers.ModelSerializer):
    changed_by_name = serializers.CharField(source="changed_by.full_name", default="", read_only=True)

    class Meta:
        model = HearingVersion
        fields = ["version", "snapshot", "changed_by_name", "change_reason", "created_at"]


class ClientMessageRequestSerializer(serializers.Serializer):
    client = serializers.UUIDField()
    channel = serializers.ChoiceField(choices=["whatsapp_link", "sms_link", "copy"])
    language = serializers.ChoiceField(choices=["en", "mr"], required=False)
