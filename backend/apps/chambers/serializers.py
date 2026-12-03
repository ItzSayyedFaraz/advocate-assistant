from rest_framework import serializers

from apps.audit.models import AuditEvent

from .models import Chamber, Invite, Membership, Role
from .permissions import CATALOG, normalise, unknown_codes


def _validate_flags(value: dict) -> dict:
    if not isinstance(value, dict):
        raise serializers.ValidationError("Permissions must be an object of {code: true/false}.")
    bad = unknown_codes(value)
    if bad:
        raise serializers.ValidationError(f"Unknown permission(s): {', '.join(sorted(bad))}")
    if any(not isinstance(v, bool) for v in value.values()):
        raise serializers.ValidationError("Each permission must be true or false.")
    return value


class ChamberSerializer(serializers.ModelSerializer):
    owner_name = serializers.CharField(source="owner.full_name", read_only=True)

    class Meta:
        model = Chamber
        fields = ["public_id", "name", "owner_name", "address", "city", "phone", "email", "created_at"]
        read_only_fields = ["public_id", "owner_name", "created_at"]

    def validate_name(self, value: str) -> str:
        value = value.strip()
        if len(value) < 2:
            raise serializers.ValidationError("Please enter the chamber name.")
        return value


class MemberSerializer(serializers.ModelSerializer):
    full_name = serializers.CharField(source="user.full_name", read_only=True)
    email = serializers.EmailField(source="user.email", read_only=True)
    permissions = serializers.SerializerMethodField()

    class Meta:
        model = Membership
        fields = ["public_id", "full_name", "email", "role", "status", "permissions", "created_at"]

    def get_permissions(self, m) -> dict[str, bool]:
        return dict.fromkeys(CATALOG, True) if m.is_owner else normalise(m.role, m.permissions)


class MemberUpdateSerializer(serializers.Serializer):
    permissions = serializers.JSONField(required=False)
    status = serializers.ChoiceField(
        choices=[Membership.Status.ACTIVE, Membership.Status.SUSPENDED], required=False
    )

    def validate_permissions(self, value):
        return _validate_flags(value)


class InviteSerializer(serializers.ModelSerializer):
    invited_by_name = serializers.CharField(source="invited_by.full_name", read_only=True)
    permissions = serializers.JSONField(required=False)
    is_expired = serializers.SerializerMethodField()

    class Meta:
        model = Invite
        fields = [
            "public_id",
            "email",
            "full_name",
            "role",
            "permissions",
            "status",
            "expires_at",
            "is_expired",
            "invited_by_name",
            "created_at",
        ]
        read_only_fields = ["public_id", "status", "expires_at", "invited_by_name", "created_at"]

    def get_is_expired(self, invite) -> bool:
        from django.utils import timezone

        return invite.expires_at <= timezone.now()

    def validate_email(self, value: str) -> str:
        return value.strip().lower()

    def validate_role(self, value: str) -> str:
        if value not in (Role.JUNIOR, Role.STAFF):
            raise serializers.ValidationError("Invite a junior advocate or staff member.")
        return value

    def validate_permissions(self, value):
        return _validate_flags(value)

    def to_representation(self, invite):
        data = super().to_representation(invite)
        data["permissions"] = normalise(invite.role, invite.permissions)
        return data


class InviteAcceptSerializer(serializers.Serializer):
    token = serializers.CharField(max_length=200)
    full_name = serializers.CharField(max_length=150, required=False, allow_blank=True)
    password = serializers.CharField(required=False, allow_blank=True, trim_whitespace=False)


class AuditEventSerializer(serializers.ModelSerializer):
    actor_name = serializers.SerializerMethodField()

    class Meta:
        model = AuditEvent
        fields = ["id", "created_at", "action", "actor_name", "object_type", "object_id", "metadata"]

    def get_actor_name(self, event) -> str | None:
        return event.actor.full_name or event.actor.email if event.actor else None


class PermissionCatalogSerializer(serializers.Serializer):
    code = serializers.CharField()
    description = serializers.CharField()
    junior_default = serializers.BooleanField()
    staff_default = serializers.BooleanField()
