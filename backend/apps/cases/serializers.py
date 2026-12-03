from django.db.models import Q
from rest_framework import serializers

from apps.chambers.models import Membership
from apps.chambers.permissions import has_perm
from apps.clients.models import Client
from apps.core.models import Court

from .models import Case, CaseClient, CaseNote, CaseType, SavedFilter, Stage, Tag, TimelineEvent


class StageSerializer(serializers.ModelSerializer):
    id = serializers.IntegerField(required=False)

    class Meta:
        model = Stage
        fields = ["id", "order", "name_en", "name_mr"]
        read_only_fields = ["order"]


class CaseTypeSerializer(serializers.ModelSerializer):
    stages = StageSerializer(many=True)
    is_system = serializers.SerializerMethodField()

    class Meta:
        model = CaseType
        fields = ["id", "code", "name_en", "name_mr", "category", "is_active", "is_system", "stages"]
        read_only_fields = ["code"]

    def get_is_system(self, ct) -> bool:
        return ct.chamber_id is None

    def validate_stages(self, value):
        if not value:
            raise serializers.ValidationError("Add at least one stage.")
        for s in value:
            if not s.get("name_en", "").strip() or not s.get("name_mr", "").strip():
                raise serializers.ValidationError("Every stage needs an English and a Marathi name.")
        return value


def case_types_for(chamber):
    return CaseType.objects.filter(Q(chamber__isnull=True) | Q(chamber=chamber)).prefetch_related("stages")


class TagSerializer(serializers.ModelSerializer):
    class Meta:
        model = Tag
        fields = ["id", "name"]


class CaseClientSerializer(serializers.Serializer):
    client = serializers.UUIDField()
    role = serializers.CharField(max_length=60, required=False, allow_blank=True)


class CaseListSerializer(serializers.ModelSerializer):
    court_name_en = serializers.CharField(source="court.name_en", default="", read_only=True)
    court_name_mr = serializers.CharField(source="court.name_mr", default="", read_only=True)
    case_type_name_en = serializers.CharField(source="case_type.name_en", read_only=True)
    case_type_name_mr = serializers.CharField(source="case_type.name_mr", read_only=True)
    stage_name_en = serializers.CharField(source="stage.name_en", default="", read_only=True)
    stage_name_mr = serializers.CharField(source="stage.name_mr", default="", read_only=True)
    tags = serializers.SlugRelatedField(slug_field="name", many=True, read_only=True)
    client_names = serializers.SerializerMethodField()
    assigned_names = serializers.SerializerMethodField()

    class Meta:
        model = Case
        fields = [
            "public_id",
            "internal_ref",
            "title",
            "court_case_number",
            "court_other",
            "court_name_en",
            "court_name_mr",
            "case_type_name_en",
            "case_type_name_mr",
            "stage_name_en",
            "stage_name_mr",
            "status",
            "outcome",
            "priority",
            "source",
            "next_hearing_date",
            "tags",
            "client_names",
            "assigned_names",
            "created_at",
        ]

    def get_client_names(self, case) -> list[str]:
        return [c.name for c in case.clients.all()]

    def get_assigned_names(self, case) -> list[str]:
        return [m.user.full_name for m in case.assigned_members.all()]


class CaseSerializer(serializers.ModelSerializer):
    """Full case. `fee_agreed` is hidden from members without fees.view."""

    court = serializers.SlugRelatedField(
        slug_field="code", queryset=Court.objects.all(), allow_null=True, required=False
    )
    case_type = serializers.PrimaryKeyRelatedField(queryset=CaseType.objects.none())
    stage = serializers.PrimaryKeyRelatedField(queryset=Stage.objects.all(), allow_null=True, required=False)
    # Write-only here; to_representation adds the readable versions of these four.
    tags = serializers.ListField(child=serializers.CharField(max_length=50), required=False, write_only=True)
    clients = CaseClientSerializer(many=True, required=False, write_only=True)
    billing_client = serializers.UUIDField(allow_null=True, required=False, write_only=True)
    assigned_members = serializers.ListField(child=serializers.UUIDField(), required=False, write_only=True)
    cnr = serializers.CharField(max_length=20, required=False, allow_blank=True)

    class Meta:
        model = Case
        fields = [
            "public_id",
            "internal_ref",
            "title",
            "court_case_number",
            "cnr",
            "court",
            "court_other",
            "case_type",
            "stage",
            "tags",
            "source",
            "clients",
            "billing_client",
            "opposite_party",
            "opposite_advocate",
            "filing_date",
            "date_of_offence",
            "status",
            "outcome",
            "disposal_date",
            "priority",
            "next_hearing_date",
            "fee_agreed",
            "remarks",
            "assigned_members",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["public_id", "internal_ref", "next_hearing_date", "created_at", "updated_at"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # The schema generator builds serializers without a request; real use always passes membership.
        self.membership: Membership | None = self.context.get("membership")
        if self.membership is not None:
            self.fields["case_type"].queryset = case_types_for(self.membership.chamber).filter(is_active=True)

    # --- output ---------------------------------------------------------------
    def to_representation(self, case):
        data = super().to_representation(case)
        data["tags"] = [t.name for t in case.tags.all()]
        data["clients"] = [
            {"client": str(cc.client.public_id), "name": cc.client.name, "role": cc.role}
            for cc in CaseClient.objects.filter(case=case).select_related("client")
        ]
        data["billing_client"] = str(case.billing_client.public_id) if case.billing_client else None
        data["assigned_members"] = [
            {"public_id": str(m.public_id), "full_name": m.user.full_name}
            for m in case.assigned_members.select_related("user")
        ]
        if not has_perm(self.membership, "fees.view"):
            data.pop("fee_agreed", None)
        return data

    # --- validation -----------------------------------------------------------
    def validate_cnr(self, value: str) -> str:
        from django.core.exceptions import ValidationError as DjangoValidationError

        from .models import validate_cnr

        value = value.strip().upper().replace("-", "").replace(" ", "")
        try:
            validate_cnr(value)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.messages) from exc
        return value

    def validate_title(self, value: str) -> str:
        value = value.strip()
        if len(value) < 3:
            raise serializers.ValidationError('Enter a case title, e.g. "Patil vs. Joshi".')
        return value

    def validate_clients(self, value):
        ids = [c["client"] for c in value]
        if len(ids) != len(set(ids)):
            raise serializers.ValidationError("A client is listed twice.")
        found = set(
            Client.objects.filter(chamber=self.membership.chamber, public_id__in=ids).values_list(
                "public_id", flat=True
            )
        )
        if found != set(ids):
            raise serializers.ValidationError("Unknown client.")
        return value

    def validate_assigned_members(self, value):
        if not self.membership.is_owner:
            raise serializers.ValidationError("Only the senior advocate can assign members.")
        members = list(
            Membership.objects.filter(
                chamber=self.membership.chamber, public_id__in=value, status=Membership.Status.ACTIVE
            )
        )
        if len(members) != len(set(value)):
            raise serializers.ValidationError("Unknown or inactive member.")
        return members

    def validate_fee_agreed(self, value):
        if not has_perm(self.membership, "fees.record"):
            raise serializers.ValidationError("You do not have permission to change fees.")
        if value is not None and value < 0:
            raise serializers.ValidationError("Fee cannot be negative.")
        return value

    def validate(self, attrs):
        instance = self.instance
        case_type = attrs.get("case_type", getattr(instance, "case_type", None))
        stage = attrs.get("stage", getattr(instance, "stage", None))
        if stage is not None and case_type is not None and stage.case_type_id != case_type.id:
            raise serializers.ValidationError({"stage": ["This stage belongs to a different case type."]})
        status = attrs.get("status", getattr(instance, "status", Case.Status.ACTIVE))
        outcome = attrs.get("outcome", getattr(instance, "outcome", ""))
        disposal_date = attrs.get("disposal_date", getattr(instance, "disposal_date", None))
        if status == Case.Status.DISPOSED and (not outcome or not disposal_date):
            raise serializers.ValidationError(
                {"outcome": ["A disposed case needs an outcome and a disposal date."]},
                code="disposal_incomplete",
            )
        if status != Case.Status.DISPOSED and outcome:
            attrs["outcome"] = ""
            attrs["disposal_date"] = None
        court = attrs.get("court", getattr(instance, "court", None))
        court_other = attrs.get("court_other", getattr(instance, "court_other", ""))
        if court is None and not court_other.strip():
            raise serializers.ValidationError({"court": ["Choose a court or type its name."]})
        clients = attrs.get("clients")
        billing = attrs.get("billing_client", None)
        if "billing_client" in attrs and billing is not None:
            client_ids = (
                [c["client"] for c in clients]
                if clients is not None
                else (
                    [
                        cc.client.public_id
                        for cc in CaseClient.objects.filter(case=instance).select_related("client")
                    ]
                    if instance
                    else []
                )
            )
            if billing not in client_ids:
                raise serializers.ValidationError(
                    {"billing_client": ["Fees must be billed to one of the case's clients."]}
                )
        return attrs


class CaseNoteSerializer(serializers.ModelSerializer):
    author_name = serializers.CharField(source="author.full_name", default="", read_only=True)
    hearing = serializers.SerializerMethodField()

    class Meta:
        model = CaseNote
        fields = ["public_id", "body", "author_name", "hearing", "created_at", "updated_at"]
        read_only_fields = ["public_id", "author_name", "created_at", "updated_at"]

    def get_hearing(self, note) -> str | None:
        return str(note.hearing.public_id) if note.hearing else None

    def validate_body(self, value: str) -> str:
        if not value.strip():
            raise serializers.ValidationError("Write something.")
        return value


class TimelineEventSerializer(serializers.ModelSerializer):
    actor_name = serializers.CharField(source="actor.full_name", default="", read_only=True)

    class Meta:
        model = TimelineEvent
        fields = ["id", "kind", "occurred_on", "created_at", "actor_name", "data"]


class SavedFilterSerializer(serializers.ModelSerializer):
    class Meta:
        model = SavedFilter
        fields = ["public_id", "name", "params", "created_at"]
        read_only_fields = ["public_id", "created_at"]

    def validate_params(self, value):
        if not isinstance(value, dict) or any(not isinstance(v, str) for v in value.values()):
            raise serializers.ValidationError("Filters must be text values.")
        return value
