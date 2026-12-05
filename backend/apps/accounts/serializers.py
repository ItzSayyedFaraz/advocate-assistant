from django.contrib.auth import password_validation
from rest_framework import serializers

from apps.chambers.permissions import CATALOG, current_membership, normalise
from apps.core.models import Court, PracticeArea

from .models import (
    SELF_SIGNUP_TYPES,
    SPOKEN_LANGUAGES,
    AccountType,
    AdvocateProfile,
    ConsultationMode,
    Language,
    User,
    VerificationRequest,
)


def validate_new_password(password: str, user: User | None = None) -> str:
    try:
        password_validation.validate_password(password, user)
    except Exception as exc:  # django ValidationError → DRF
        raise serializers.ValidationError(list(getattr(exc, "messages", [str(exc)]))) from exc
    return password


class MembershipSummarySerializer(serializers.Serializer):
    public_id = serializers.UUIDField()
    role = serializers.CharField()
    status = serializers.CharField()
    permissions = serializers.DictField(child=serializers.BooleanField())
    chamber = serializers.SerializerMethodField()

    def get_chamber(self, m) -> dict:
        return {
            "public_id": str(m.chamber.public_id),
            "name": m.chamber.name,
            "closing_due_at": m.chamber.closing_due_at,
        }

    def to_representation(self, m):
        data = super().to_representation(m)
        if m.is_owner:
            data["permissions"] = dict.fromkeys(CATALOG, True)
        else:
            data["permissions"] = normalise(m.role, m.permissions)
        return data


class MeSerializer(serializers.ModelSerializer):
    email_verified = serializers.BooleanField(source="is_email_verified", read_only=True)
    membership = serializers.SerializerMethodField()
    has_advocate_profile = serializers.SerializerMethodField()
    can_have_advocate_profile = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = [
            "public_id",
            "email",
            "full_name",
            "account_type",
            "preferred_language",
            "email_verified",
            "totp_enabled",
            "membership",
            "has_advocate_profile",
            "can_have_advocate_profile",
            "deletion_due_at",
        ]
        read_only_fields = ["public_id", "email", "account_type", "totp_enabled", "deletion_due_at"]

    def get_membership(self, user) -> dict | None:
        m = current_membership(user)
        return MembershipSummarySerializer(m).data if m else None

    def get_has_advocate_profile(self, user) -> bool:
        return hasattr(user, "advocate_profile")

    def get_can_have_advocate_profile(self, user) -> bool:
        return user.account_type in {AccountType.ADVOCATE, AccountType.JUNIOR}

    def validate_full_name(self, value: str) -> str:
        value = value.strip()
        if len(value) < 2:
            raise serializers.ValidationError("Please enter your full name.")
        return value


class SignupSerializer(serializers.Serializer):
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True, trim_whitespace=False)
    full_name = serializers.CharField(max_length=150)
    account_type = serializers.ChoiceField(choices=[t.value for t in SELF_SIGNUP_TYPES])
    preferred_language = serializers.ChoiceField(choices=Language.choices, default=Language.EN)

    def validate_email(self, value: str) -> str:
        return value.strip().lower()

    def validate_full_name(self, value: str) -> str:
        value = value.strip()
        if len(value) < 2:
            raise serializers.ValidationError("Please enter your full name.")
        return value

    def validate(self, attrs):
        probe = User(email=attrs["email"], full_name=attrs["full_name"])
        try:
            validate_new_password(attrs["password"], probe)
        except serializers.ValidationError as exc:
            raise serializers.ValidationError({"password": exc.detail}) from exc
        return attrs


class LoginSerializer(serializers.Serializer):
    email = serializers.EmailField()
    password = serializers.CharField(trim_whitespace=False)
    otp_code = serializers.CharField(required=False, allow_blank=True, max_length=20)


class TokenSerializer(serializers.Serializer):
    token = serializers.CharField(max_length=500)


class EmailSerializer(serializers.Serializer):
    email = serializers.EmailField()


class PasswordResetConfirmSerializer(serializers.Serializer):
    uid = serializers.CharField(max_length=64)
    token = serializers.CharField(max_length=200)
    new_password = serializers.CharField(trim_whitespace=False)


class PasswordChangeSerializer(serializers.Serializer):
    old_password = serializers.CharField(trim_whitespace=False)
    new_password = serializers.CharField(trim_whitespace=False)


class OtpCodeSerializer(serializers.Serializer):
    code = serializers.CharField(max_length=20)


class DisableTwoFactorSerializer(serializers.Serializer):
    password = serializers.CharField(trim_whitespace=False)
    code = serializers.CharField(max_length=20)


# --- Reference data -----------------------------------------------------------
class PracticeAreaSerializer(serializers.ModelSerializer):
    class Meta:
        model = PracticeArea
        fields = ["code", "name_en", "name_mr"]


class CourtSerializer(serializers.ModelSerializer):
    class Meta:
        model = Court
        fields = ["code", "name_en", "name_mr", "level", "state", "district"]


# --- Advocate profile -----------------------------------------------------------
class AdvocateProfileSerializer(serializers.ModelSerializer):
    full_name = serializers.CharField(source="user.full_name", read_only=True)
    practice_areas = serializers.SlugRelatedField(
        slug_field="code", many=True, queryset=PracticeArea.objects.all(), required=False
    )
    courts = serializers.SlugRelatedField(
        slug_field="code", many=True, queryset=Court.objects.all(), required=False
    )
    languages = serializers.ListField(
        child=serializers.ChoiceField(choices=SPOKEN_LANGUAGES),
        required=False,
        max_length=len(SPOKEN_LANGUAGES),
    )
    consultation_modes = serializers.ListField(
        child=serializers.ChoiceField(choices=ConsultationMode.choices), required=False, max_length=2
    )
    years_of_experience = serializers.SerializerMethodField()
    consultation_fee = serializers.DecimalField(
        max_digits=10, decimal_places=2, min_value=0, required=False, allow_null=True
    )

    class Meta:
        model = AdvocateProfile
        fields = [
            "full_name",
            "enrolment_number",
            "enrolment_date",
            "years_of_experience",
            "state_bar_council",
            "bar_association",
            "qualifications",
            "practice_areas",
            "courts",
            "other_courts",
            "languages",
            "office_address",
            "city",
            "district",
            "state",
            "pincode",
            "contact_phone",
            "contact_email",
            "consultation_modes",
            "consultation_fee",
            "verification_status",
            "verified_at",
            "listed_in_directory",
            "listed_at",
            "updated_at",
        ]
        read_only_fields = ["verification_status", "verified_at", "listed_at", "updated_at"]

    def get_years_of_experience(self, profile) -> int | None:
        return profile.years_of_experience()

    def validate_enrolment_number(self, value: str) -> str:
        return value.strip().upper()

    def validate_enrolment_date(self, value):
        from django.utils import timezone

        if value and value > timezone.localdate():
            raise serializers.ValidationError("Enrolment date cannot be in the future.")
        if value and value.year < 1940:
            raise serializers.ValidationError("Please check the enrolment date.")
        return value

    def validate_languages(self, value):
        return list(dict.fromkeys(value))

    def validate_consultation_modes(self, value):
        return list(dict.fromkeys(value))

    def validate(self, attrs):
        """Listing in the public directory needs the facts clients filter on."""
        inst = self.instance

        def current(name):
            if name in attrs:
                return attrs[name]
            if inst is None:
                return None
            if name == "practice_areas":
                return list(inst.practice_areas.all())
            return getattr(inst, name)

        if current("listed_in_directory"):
            missing = [name for name in ("enrolment_date", "district", "practice_areas") if not current(name)]
            if missing:
                raise serializers.ValidationError(
                    {"listed_in_directory": [f"Fill these first: {', '.join(missing)}."]},
                    code="listing_incomplete",
                )
        return attrs

    def _listing_time(self, profile):
        from django.utils import timezone

        if profile.listed_in_directory and profile.listed_at is None:
            profile.listed_at = timezone.now()
            profile.save(update_fields=["listed_at"])
        elif not profile.listed_in_directory and profile.listed_at is not None:
            profile.listed_at = None
            profile.save(update_fields=["listed_at"])
        return profile

    def create(self, validated_data):
        return self._listing_time(super().create(validated_data))

    def update(self, instance, validated_data):
        return self._listing_time(super().update(instance, validated_data))


class VerificationRequestSerializer(serializers.ModelSerializer):
    class Meta:
        model = VerificationRequest
        fields = [
            "public_id",
            "status",
            "enrolment_number",
            "enrolment_date",
            "certificate_mime",
            "certificate_size",
            "reason",
            "created_at",
            "reviewed_at",
        ]


class VerificationUploadSerializer(serializers.Serializer):
    file = serializers.FileField()
