"""Chamber, members, invites and the chamber audit log.

Every lookup is scoped to the requester's own chamber (request.membership.chamber);
an ID from another chamber simply is not found (404).
"""

import hashlib
import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import login
from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import generics, status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.accounts.models import AccountType, AdvocateProfile, User
from apps.accounts.serializers import MeSerializer, TokenSerializer, validate_new_password
from apps.audit import service as audit
from apps.audit.models import AuditEvent
from apps.core.adapters import email as email_adapter
from apps.subscriptions import limits

from . import serializers as s
from .models import Invite, Membership, Role
from .permissions import (
    CATALOG,
    DEFAULTS,
    IsActiveChamberMember,
    IsChamberOwner,
    current_membership,
    normalise,
)

ROLE_LABELS = {
    "en": {Role.JUNIOR: "junior advocate", Role.STAFF: "staff member"},
    "mr": {Role.JUNIOR: "कनिष्ठ वकील", Role.STAFF: "कर्मचारी"},
}


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class PermissionCatalogView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=s.PermissionCatalogSerializer(many=True))
    def get(self, request):
        rows = [
            {
                "code": code,
                "description": text,
                "junior_default": DEFAULTS[Role.JUNIOR][code],
                "staff_default": DEFAULTS[Role.STAFF][code],
            }
            for code, text in CATALOG.items()
        ]
        return Response(rows)


class ChamberCreateView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(request=s.ChamberSerializer, responses={201: s.ChamberSerializer})
    @transaction.atomic
    def post(self, request):
        user = request.user
        if user.account_type != AccountType.ADVOCATE:
            raise PermissionDenied("Only advocate accounts can create a chamber.", code="not_advocate")
        if current_membership(user) is not None:
            raise ValidationError(
                {"non_field_errors": ["You already belong to a chamber."]}, code="already_member"
            )
        serializer = s.ChamberSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        chamber = serializer.save(owner=user)
        Membership.objects.create(chamber=chamber, user=user, role=Role.OWNER)
        audit.record("chamber.create", request=request, chamber=chamber, obj=chamber)
        return Response(s.ChamberSerializer(chamber).data, status=status.HTTP_201_CREATED)


class CurrentChamberView(generics.RetrieveUpdateAPIView):
    serializer_class = s.ChamberSerializer
    http_method_names = ["get", "patch"]

    def get_permissions(self):
        if self.request.method == "PATCH":
            return [IsAuthenticated(), IsChamberOwner()]
        return [IsAuthenticated(), IsActiveChamberMember()]

    def get_object(self):
        return self.request.membership.chamber

    def perform_update(self, serializer):
        chamber = serializer.save()
        audit.record(
            "chamber.update",
            request=self.request,
            chamber=chamber,
            obj=chamber,
            metadata={"fields": sorted(serializer.validated_data.keys())},
        )


class MemberListView(generics.ListAPIView):
    """Everyone in the chamber can see who is in it; permission details are shown too (not secret)."""

    serializer_class = s.MemberSerializer
    permission_classes = [IsAuthenticated, IsActiveChamberMember]
    pagination_class = None

    def get_queryset(self):
        return (
            Membership.objects.filter(chamber=self.request.membership.chamber)
            .exclude(status=Membership.Status.REMOVED)
            .select_related("user")
            .order_by("role", "user__full_name")
        )


def _chamber_member(request, public_id) -> Membership:
    membership = get_object_or_404(
        Membership.objects.select_related("user").exclude(status=Membership.Status.REMOVED),
        public_id=public_id,
        chamber=request.membership.chamber,
    )
    if membership.is_owner:
        raise PermissionDenied("The chamber owner cannot be changed here.", code="owner_immutable")
    return membership


class MemberDetailView(APIView):
    permission_classes = [IsAuthenticated, IsChamberOwner]

    @extend_schema(request=s.MemberUpdateSerializer, responses=s.MemberSerializer)
    @transaction.atomic
    def patch(self, request, public_id):
        member = _chamber_member(request, public_id)
        serializer = s.MemberUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        chamber = request.membership.chamber
        if "permissions" in data:
            before = normalise(member.role, member.permissions)
            member.permissions = normalise(member.role, {**member.permissions, **data["permissions"]})
            changes = {k: v for k, v in member.permissions.items() if before.get(k) != v}
            member.save(update_fields=["permissions", "updated_at"])
            audit.record(
                "member.permissions_change",
                request=request,
                chamber=chamber,
                obj=member,
                metadata={"changes": changes},
            )
        if "status" in data and data["status"] != member.status:
            member.status = data["status"]
            member.save(update_fields=["status", "updated_at"])
            action = "member.suspend" if member.status == Membership.Status.SUSPENDED else "member.reactivate"
            audit.record(action, request=request, chamber=chamber, obj=member)
        return Response(s.MemberSerializer(member).data)


class MemberRemoveView(APIView):
    permission_classes = [IsAuthenticated, IsChamberOwner]

    @extend_schema(request=None, responses={204: None})
    @transaction.atomic
    def post(self, request, public_id):
        member = _chamber_member(request, public_id)
        member.status = Membership.Status.REMOVED
        member.save(update_fields=["status", "updated_at"])
        # Their work items are reassigned in later phases (cases: Phase 2, tasks: Phase 3).
        audit.record("member.remove", request=request, chamber=request.membership.chamber, obj=member)
        return Response(status=status.HTTP_204_NO_CONTENT)


class InviteListCreateView(APIView):
    permission_classes = [IsAuthenticated, IsChamberOwner]

    @extend_schema(responses=s.InviteSerializer(many=True))
    def get(self, request):
        invites = Invite.objects.filter(chamber=request.membership.chamber, status=Invite.Status.PENDING)
        return Response(s.InviteSerializer(invites.select_related("invited_by"), many=True).data)

    @extend_schema(request=s.InviteSerializer, responses={201: s.InviteSerializer})
    @transaction.atomic
    def post(self, request):
        chamber = request.membership.chamber
        serializer = s.InviteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        email = serializer.validated_data["email"]
        already = Membership.objects.filter(chamber=chamber, user__email=email).exclude(
            status=Membership.Status.REMOVED
        )
        if already.exists():
            raise ValidationError(
                {"email": ["This person is already in your chamber."]}, code="already_member"
            )
        Invite.objects.filter(
            chamber=chamber, email=email, status=Invite.Status.PENDING, expires_at__lte=timezone.now()
        ).update(status=Invite.Status.REVOKED)
        if Invite.objects.filter(chamber=chamber, email=email, status=Invite.Status.PENDING).exists():
            raise ValidationError(
                {"email": ["An invitation is already pending for this email."]}, code="invite_exists"
            )
        token = secrets.token_urlsafe(32)
        role = serializer.validated_data["role"]
        if role == Role.JUNIOR:  # pending junior invitations count too
            pending = Invite.objects.filter(
                chamber=chamber, role=Role.JUNIOR, status=Invite.Status.PENDING, expires_at__gt=timezone.now()
            ).count()
            limits.check(chamber, "juniors", adding=1 + pending)
        invite = Invite.objects.create(
            chamber=chamber,
            email=email,
            role=role,
            full_name=serializer.validated_data.get("full_name", "").strip(),
            permissions=normalise(role, serializer.validated_data.get("permissions")),
            token_hash=_hash(token),
            invited_by=request.user,
            expires_at=timezone.now() + timedelta(days=settings.CHAMBER_INVITE_MAX_AGE_DAYS),
        )
        audit.record(
            "invite.create",
            request=request,
            chamber=chamber,
            obj=invite,
            metadata={"role": role, "email": email},
        )
        language = request.user.preferred_language
        link = f"{settings.FRONTEND_URL}/invite/accept?token={token}"
        transaction.on_commit(
            lambda: email_adapter.send(
                email,
                "chamber_invite",
                language,
                chamber=chamber.name,
                inviter=request.user.full_name,
                role=ROLE_LABELS.get(language, ROLE_LABELS["en"])[role],
                link=link,
            )
        )
        return Response(s.InviteSerializer(invite).data, status=status.HTTP_201_CREATED)


class InviteRevokeView(APIView):
    permission_classes = [IsAuthenticated, IsChamberOwner]

    @extend_schema(request=None, responses={204: None})
    def post(self, request, public_id):
        invite = get_object_or_404(
            Invite, public_id=public_id, chamber=request.membership.chamber, status=Invite.Status.PENDING
        )
        invite.status = Invite.Status.REVOKED
        invite.save(update_fields=["status", "updated_at"])
        audit.record("invite.revoke", request=request, chamber=invite.chamber, obj=invite)
        return Response(status=status.HTTP_204_NO_CONTENT)


def _pending_invite(token: str) -> Invite:
    invite = Invite.objects.select_related("chamber", "invited_by").filter(token_hash=_hash(token)).first()
    if invite is None or invite.status != Invite.Status.PENDING or invite.expires_at <= timezone.now():
        raise ValidationError(
            {"token": ["This invitation is invalid, expired or already used."]}, code="invalid_token"
        )
    return invite


class InviteLookupView(APIView):
    """Show who invited whom, so the invitee can decide. Requires the secret token."""

    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "auth"

    @extend_schema(request=TokenSerializer, responses={200: None})
    def post(self, request):
        serializer = TokenSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        invite = _pending_invite(serializer.validated_data["token"])
        return Response(
            {
                "chamber_name": invite.chamber.name,
                "invited_by_name": invite.invited_by.full_name,
                "email": invite.email,
                "full_name": invite.full_name,
                "role": invite.role,
                "account_exists": User.objects.filter(email=invite.email).exists(),
            }
        )


class InviteAcceptView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "auth"

    @extend_schema(request=s.InviteAcceptSerializer, responses={200: MeSerializer})
    @transaction.atomic
    def post(self, request):
        serializer = s.InviteAcceptSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        invite = _pending_invite(data["token"])
        invite = Invite.objects.select_for_update().get(pk=invite.pk)
        if request.user.is_authenticated:
            user = request.user
            if user.email != invite.email:
                raise PermissionDenied(
                    "This invitation was sent to a different email address.", code="invite_email_mismatch"
                )
            if user.account_type not in (AccountType.ADVOCATE, AccountType.JUNIOR, AccountType.STAFF):
                raise PermissionDenied(
                    "This account type cannot join a chamber.", code="account_type_not_allowed"
                )
            created = False
        else:
            if User.objects.filter(email=invite.email).exists():
                raise PermissionDenied(
                    "You already have an account. Please log in first, then accept.", code="login_required"
                )
            full_name = (data.get("full_name") or invite.full_name or "").strip()
            if len(full_name) < 2:
                raise ValidationError({"full_name": ["Please enter your full name."]})
            password = data.get("password") or ""
            probe = User(email=invite.email, full_name=full_name)
            try:
                validate_new_password(password, probe)
            except ValidationError as exc:
                raise ValidationError({"password": exc.detail}) from exc
            user = User.objects.create_user(
                email=invite.email,
                password=password,
                full_name=full_name,
                account_type=invite.role,
                preferred_language=request.data.get("preferred_language", "en")
                if request.data.get("preferred_language") in ("en", "mr", "hi")
                else "en",
                email_verified_at=timezone.now(),  # the emailed token proves the address
            )
            if invite.role == Role.JUNIOR:
                AdvocateProfile.objects.create(user=user)
            created = True
        if current_membership(user) is not None:
            raise ValidationError(
                {"non_field_errors": ["You already belong to a chamber."]}, code="already_member"
            )
        if invite.role == Role.JUNIOR:
            limits.check(invite.chamber, "juniors")  # the plan may have changed since the invitation
        try:
            with transaction.atomic():
                Membership.objects.create(
                    chamber=invite.chamber,
                    user=user,
                    role=invite.role,
                    permissions=normalise(invite.role, invite.permissions),
                    invited_by=invite.invited_by,
                )
        except IntegrityError as exc:
            raise ValidationError(
                {"non_field_errors": ["You already belong to a chamber."]}, code="already_member"
            ) from exc
        invite.status = Invite.Status.ACCEPTED
        invite.accepted_by = user
        invite.accepted_at = timezone.now()
        invite.save(update_fields=["status", "accepted_by", "accepted_at", "updated_at"])
        audit.record(
            "invite.accept",
            request=request,
            actor=user,
            chamber=invite.chamber,
            obj=invite,
            metadata={"new_account": created},
        )
        if created:
            login(request, user, backend="django.contrib.auth.backends.ModelBackend")
        return Response(MeSerializer(user).data)


class ChamberAuditView(generics.ListAPIView):
    serializer_class = s.AuditEventSerializer
    permission_classes = [IsAuthenticated, IsChamberOwner]

    @extend_schema(
        parameters=[
            OpenApiParameter("action", str, description="Filter by action prefix"),
            OpenApiParameter("member", str, description="Only what this chamber member did"),
        ]
    )
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    def get_queryset(self):
        qs = AuditEvent.objects.filter(chamber=self.request.membership.chamber).select_related("actor")
        action = self.request.query_params.get("action", "").strip()
        if action:
            qs = qs.filter(action__startswith=action)
        member = self.request.query_params.get("member", "").strip()
        if member:
            membership = get_object_or_404(
                Membership, public_id=member, chamber=self.request.membership.chamber
            )
            qs = qs.filter(actor=membership.user)
        return qs
