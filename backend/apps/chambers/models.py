"""Chambers, memberships (owner / junior / staff) and invitations.

Tenancy rule: a user has at most ONE active-or-suspended membership (DECISIONS D-021).
Role and permissions are read only from the membership row on the server.
"""

from django.conf import settings
from django.db import models
from django.db.models import Q

from apps.core.models import PublicIdModel, TimeStampedModel


class Role(models.TextChoices):
    OWNER = "owner", "Senior advocate (owner)"
    JUNIOR = "junior", "Junior advocate"
    STAFF = "staff", "Staff"


class Chamber(PublicIdModel, TimeStampedModel):
    name = models.CharField(max_length=200)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="owned_chambers"
    )
    address = models.TextField(blank=True)
    city = models.CharField(max_length=100, blank=True)
    phone = models.CharField(max_length=20, blank=True)
    email = models.EmailField(blank=True)
    # Set when the owner asks to delete their account: the chamber is locked, then erased (D-136).
    closing_due_at = models.DateTimeField(null=True, blank=True)
    erased_at = models.DateTimeField(null=True, blank=True)

    def __str__(self) -> str:
        return self.name


class Membership(PublicIdModel, TimeStampedModel):
    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        SUSPENDED = "suspended", "Suspended"
        REMOVED = "removed", "Removed"

    chamber = models.ForeignKey(Chamber, on_delete=models.CASCADE, related_name="memberships")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="memberships")
    role = models.CharField(max_length=20, choices=Role.choices)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.ACTIVE)
    permissions = models.JSONField(default=dict, blank=True)  # {code: bool}, see permissions.CATALOG
    invited_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["user"], condition=~Q(status="removed"), name="one_current_membership_per_user"
            ),
            models.UniqueConstraint(
                fields=["chamber"], condition=Q(role="owner"), name="one_owner_per_chamber"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.user} in {self.chamber} ({self.role})"

    @property
    def is_owner(self) -> bool:
        return self.role == Role.OWNER


class Invite(PublicIdModel, TimeStampedModel):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        ACCEPTED = "accepted", "Accepted"
        REVOKED = "revoked", "Revoked"

    chamber = models.ForeignKey(Chamber, on_delete=models.CASCADE, related_name="invites")
    email = models.EmailField()
    full_name = models.CharField(max_length=150, blank=True)
    role = models.CharField(
        max_length=20, choices=[(Role.JUNIOR, Role.JUNIOR.label), (Role.STAFF, Role.STAFF.label)]
    )
    permissions = models.JSONField(default=dict, blank=True)
    token_hash = models.CharField(max_length=64, unique=True)  # sha256 of the emailed token
    expires_at = models.DateTimeField()
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    invited_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    accepted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    accepted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["chamber", "email"],
                condition=Q(status="pending"),
                name="one_pending_invite_per_email",
            )
        ]
