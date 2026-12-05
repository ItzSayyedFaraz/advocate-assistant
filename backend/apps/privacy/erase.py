"""Delete my account: request, cancel, and the erasure that runs when the 30 days are over (D-136).

A user row is never deleted, because other people's records point at it (a junior's commits in a
chamber, a client's messages in an advocate's chat). It is **anonymised** instead: name becomes
"Former member", the email is replaced, the password and two-factor secrets are removed, and the
person's own private records are deleted. A chamber owner's whole chamber is erased: every case,
client, document (with its files), note, fee record, task, draft and AI session. The chamber row
itself stays as an empty "Closed chamber" so invoices (kept for tax law) and the audit log (kept
180 days) still point at something; the retention job removes those later (D-137).
"""

from __future__ import annotations

import datetime as dt
import logging
import uuid

from django.apps import apps
from django.conf import settings
from django.contrib.auth import update_session_auth_hash
from django.db import transaction
from django.db.models import ProtectedError, Q
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.audit import service as audit
from apps.core.adapters import email as email_adapter
from apps.core.storage import get_storage
from apps.notifications.service import notify

from .models import DataExport, DeletionRequest

log = logging.getLogger(__name__)

GRACE = dt.timedelta(days=30)
EXPORT_FRESH = dt.timedelta(days=7)
FORMER = "Former member"
# Kept when a chamber is erased: invoices (tax law) and what they point at; the audit log (180 days).
KEEP_ON_CHAMBER_ERASE = {
    "subscriptions.Subscription",
    "subscriptions.Invoice",
    "subscriptions.PaymentEvent",
    "audit.AuditEvent",
    "privacy.DataExport",
    "privacy.DeletionRequest",
}


def owned_chamber(user):
    from apps.chambers.models import Membership

    m = (
        Membership.objects.select_related("chamber")
        .filter(user=user, role="owner", chamber__erased_at__isnull=True)
        .exclude(status=Membership.Status.REMOVED)
        .first()
    )
    return m.chamber if m else None


def fresh_chamber_export(user, chamber) -> bool:
    return DataExport.objects.filter(
        user=user,
        chamber=chamber,
        scope=DataExport.Scope.CHAMBER,
        status=DataExport.Status.DONE,
        finished_at__gte=timezone.now() - EXPORT_FRESH,
    ).exists()


def requirements(user) -> dict:
    chamber = owned_chamber(user)
    return {
        "is_owner": chamber is not None,
        "chamber_export_ready": bool(chamber and fresh_chamber_export(user, chamber)),
        "other_members": chamber.memberships.exclude(user=user).exclude(status="removed").count()
        if chamber
        else 0,
        "is_platform_admin": bool(user.is_staff),
        "grace_days": GRACE.days,
    }


def _site_link(path: str) -> str:
    return f"{settings.FRONTEND_URL}{path}"


@transaction.atomic
def request_deletion(user, *, request=None) -> DeletionRequest:
    """Checks (password, 2FA, export) are done by the view. Locks the account and chamber now."""
    from apps.accounts.models import AdvocateProfile, User
    from apps.subscriptions import billing
    from apps.subscriptions.models import Subscription

    user = User.objects.select_for_update().get(pk=user.pk)
    if user.deletion_due_at or user.erased_at:
        raise ValidationError(
            {"non_field_errors": ["Deletion has already been requested."]}, code="deletion_pending"
        )
    if user.is_staff:
        raise ValidationError(
            {"non_field_errors": ["Platform admin accounts are closed by another admin."]},
            code="admin_cannot_self_delete",
        )
    chamber = owned_chamber(user)
    if chamber is not None and not fresh_chamber_export(user, chamber):
        raise ValidationError(
            {"non_field_errors": ["Download a full chamber export first (made in the last 7 days)."]},
            code="export_required",
        )
    due = timezone.now() + GRACE
    profile = AdvocateProfile.objects.filter(user=user).first()
    req = DeletionRequest.objects.create(
        user=user, chamber=chamber, due_at=due, was_listed=bool(profile and profile.listed_in_directory)
    )
    if profile and profile.listed_in_directory:
        profile.listed_in_directory = False
        profile.save(update_fields=["listed_in_directory"])
    user.deletion_due_at = due
    user.session_epoch += 1  # every other device is logged out
    user.save(update_fields=["deletion_due_at", "session_epoch"])
    if request is not None:
        update_session_auth_hash(request, user)  # this browser stays logged in to see / cancel
    if chamber is not None:
        chamber.closing_due_at = due
        chamber.save(update_fields=["closing_due_at"])
        for sub in Subscription.objects.filter(chamber=chamber, status__in=Subscription.OPEN):
            if sub.status in Subscription.LIVE and sub.cancel_at_period_end:
                continue
            try:
                billing.cancel(sub, user=user, request=request)
            except ValidationError:
                pass
        for m in chamber.memberships.exclude(user=user).exclude(status="removed").select_related("user"):
            notify(
                user=m.user, chamber=None, kind="chamber_closing",
                title=f"{chamber.name} is closing",
                body=f"The senior advocate has asked to delete their account. The chamber's records will be erased on {due:%d-%m-%Y}. Your access has ended.",
                link="/app", dedupe_key=f"chamber-closing:{req.public_id}:{m.user_id}",
            )  # fmt: skip
    audit.record("account.deletion_requested", request=request, actor=user, chamber=chamber, obj=user,
                 metadata={"due": due.date().isoformat()})  # fmt: skip
    lang = user.preferred_language
    to, name, date = user.email, user.full_name, timezone.localtime(due).strftime("%d-%m-%Y")
    transaction.on_commit(
        lambda: email_adapter.send(
            to, "account_deletion", lang, name=name, date=date, link=_site_link("/login")
        )
    )
    return req


@transaction.atomic
def cancel_deletion(user, *, request=None) -> None:
    from apps.accounts.models import AdvocateProfile, User

    user = User.objects.select_for_update().get(pk=user.pk)
    req = (
        DeletionRequest.objects.select_for_update()
        .filter(user=user, status=DeletionRequest.Status.PENDING)
        .first()
    )
    if req is None or user.erased_at:
        raise ValidationError({"non_field_errors": ["There is no deletion to cancel."]}, code="no_deletion")
    req.status, req.cancelled_at = DeletionRequest.Status.CANCELLED, timezone.now()
    req.save(update_fields=["status", "cancelled_at"])
    user.deletion_due_at = None
    user.save(update_fields=["deletion_due_at"])
    if req.was_listed:
        AdvocateProfile.objects.filter(user=user).update(listed_in_directory=True)
    if req.chamber_id:
        type(req.chamber).objects.filter(pk=req.chamber_id).update(closing_due_at=None)
    audit.record("account.deletion_cancelled", request=request, actor=user, chamber=req.chamber, obj=user)


# ------------------------------------------------------------------------------------ erasure


def _delete_files(keys: list[str]) -> None:
    storage = get_storage()
    for key in keys:
        try:
            storage.delete(key)
        except Exception:  # a missing file must not stop the erasure; never log the key's content
            log.warning("could not delete a stored file during erasure")


def _chamber_files(chamber) -> list[str]:
    from apps.documents.models import DocumentVersion
    from apps.hearings.models import Hearing
    from apps.utilities.models import ToolJob

    keys = list(
        DocumentVersion.objects.filter(document__chamber=chamber).values_list("storage_key", flat=True)
    )
    keys += list(
        Hearing.objects.filter(chamber=chamber)
        .exclude(order_copy_key="")
        .values_list("order_copy_key", flat=True)
    )
    for job in ToolJob.objects.filter(chamber=chamber):
        keys += [k for k in (job.result_key, *[i.storage_key for i in job.inputs.all()]) if k]
    return keys


def erase_chamber(chamber, *, now=None) -> None:
    """Delete every record of the chamber (and their files), keep an empty "Closed chamber" row."""
    from apps.chambers.models import Chamber
    from apps.subscriptions import billing
    from apps.subscriptions.models import BillingProfile, Subscription

    now = now or timezone.now()
    keys = _chamber_files(chamber)
    for sub in Subscription.objects.filter(chamber=chamber, status__in=Subscription.OPEN):
        if sub.status != Subscription.Status.CREATED:
            billing._cancel_quietly(sub.provider_subscription_id, at_cycle_end=False)
        sub.status = (
            Subscription.Status.CANCELLED
            if sub.status != Subscription.Status.CREATED
            else Subscription.Status.ABANDONED
        )
        sub.ended_at = now
        sub.save(update_fields=["status", "ended_at", "updated_at"])
    BillingProfile.objects.filter(chamber=chamber).delete()
    # Clear every optional PROTECT link held by the chamber's records (commit chains, a document's
    # current version, a case's billing client), so the records can then be deleted in some order.
    from django.db.models import PROTECT

    from .export import _chamber_models

    for model, lookup in _chamber_models():
        for f in model._meta.concrete_fields:
            if (
                f.many_to_one
                and f.null
                and f.remote_field.on_delete is PROTECT
                and f.related_model._meta.label != settings.AUTH_USER_MODEL
            ):
                model._default_manager.filter(**{lookup: chamber}).exclude(**{f.attname: None}).update(
                    **{f.attname: None}
                )

    models_ = []
    for model in apps.get_models():
        if model._meta.label in KEEP_ON_CHAMBER_ERASE or model is Chamber:
            continue
        f = next((f for f in model._meta.concrete_fields if f.name == "chamber" and f.is_relation), None)
        if f is not None and f.related_model is Chamber:
            models_.append(model)
    pending = models_
    for _ in range(len(models_) + 1):  # delete in whatever order the PROTECT links allow
        stuck = []
        for model in pending:
            try:
                with transaction.atomic():
                    model._default_manager.filter(chamber=chamber).delete()
            except ProtectedError:
                stuck.append(model)
        if not stuck:
            break
        pending = stuck
    else:
        raise RuntimeError(f"could not erase chamber records: {[m._meta.label for m in pending]}")
    Chamber.objects.filter(pk=chamber.pk).update(
        name="Closed chamber", address="", city="", phone="", email="", closing_due_at=None, erased_at=now
    )
    transaction.on_commit(lambda: _delete_files(keys))


def erase_user(user, *, now=None) -> None:
    """Anonymise the account and delete the person's own private records."""
    from apps.accounts.models import AdvocateProfile, RecoveryCode, User, VerificationRequest
    from apps.adminconsole.models import SupportTicket
    from apps.ai_assistant.models import ResearchSession
    from apps.appointments.models import Appointment, AvailabilityException, AvailabilityRule
    from apps.chambers.models import Invite, Membership
    from apps.directory.models import ProblemDescription
    from apps.documents.models import DownloadItem
    from apps.drafting.models import Letterhead
    from apps.forum.models import Bookmark, Follow
    from apps.library.models import Bookmark as LibraryBookmark
    from apps.library.models import Folder, TopicFollow
    from apps.notifications.models import Notification, NotificationPreference
    from apps.utilities.models import ToolJob

    now = now or timezone.now()
    keys = list(
        VerificationRequest.objects.filter(profile__user=user).values_list("certificate_key", flat=True)
    )
    keys += list(DownloadItem.objects.filter(owner=user).values_list("storage_key", flat=True))
    for job in ToolJob.objects.filter(owner=user):
        keys += [k for k in (job.result_key, *[i.storage_key for i in job.inputs.all()]) if k]
    keys += list(
        DataExport.objects.filter(user=user).exclude(storage_key="").values_list("storage_key", flat=True)
    )

    AdvocateProfile.objects.filter(user=user).delete()
    RecoveryCode.objects.filter(user=user).delete()
    NotificationPreference.objects.filter(user=user).delete()
    Notification.objects.filter(user=user).delete()
    DownloadItem.objects.filter(owner=user).delete()
    Letterhead.objects.filter(user=user).delete()
    ToolJob.objects.filter(owner=user).delete()
    ProblemDescription.objects.filter(client=user).delete()
    AvailabilityRule.objects.filter(advocate=user).delete()
    AvailabilityException.objects.filter(advocate=user).delete()
    Folder.objects.filter(owner=user).delete()
    LibraryBookmark.objects.filter(owner=user).delete()
    TopicFollow.objects.filter(owner=user).delete()
    Follow.objects.filter(Q(user=user) | Q(advocate=user)).delete()
    Bookmark.objects.filter(user=user).delete()
    SupportTicket.objects.filter(user=user).delete()
    # private research; research saved to a case belongs to the case and stays with the chamber
    ResearchSession.objects.filter(user=user, saved_to_case_at__isnull=True).delete()
    DataExport.objects.filter(user=user).delete()
    Invite.objects.filter(invited_by=user).delete()
    Membership.objects.filter(user=user).delete()
    open_ = [
        Appointment.Status.HELD,
        Appointment.Status.REQUESTED,
        Appointment.Status.PROPOSED,
        Appointment.Status.ACCEPTED,
    ]
    Appointment.objects.filter(Q(client=user) | Q(advocate=user), status__in=open_).update(
        status=Appointment.Status.CANCELLED
    )

    u = User.objects.select_for_update().get(pk=user.pk)
    u.email = f"erased-{uuid.uuid4().hex}@erased.invalid"
    u.full_name = FORMER
    u.set_unusable_password()
    u.totp_secret_encrypted, u.totp_enabled = "", False
    u.is_active = u.is_staff = u.is_superuser = False
    u.email_verified_at = None
    u.deletion_due_at, u.erased_at = None, now
    u.session_epoch += 1
    u.save()
    transaction.on_commit(lambda: _delete_files(keys))


@transaction.atomic
def erase(req: DeletionRequest, *, now=None) -> None:
    now = now or timezone.now()
    req = DeletionRequest.objects.select_for_update().get(pk=req.pk)
    if req.status != DeletionRequest.Status.PENDING:
        return
    user = req.user
    if req.chamber_id and req.chamber.erased_at is None:
        erase_chamber(req.chamber, now=now)
    erase_user(user, now=now)
    req.status, req.completed_at = DeletionRequest.Status.DONE, now
    req.save(update_fields=["status", "completed_at"])
    audit.record(
        "account.erased", actor=None, chamber=req.chamber, obj=user, metadata={"request": str(req.public_id)}
    )


# ------------------------------------------------------------------------------------ retention

AUDIT_KEEP = dt.timedelta(days=180)
INVOICE_KEEP = dt.timedelta(days=8 * 366)
EXPORT_KEEP = dt.timedelta(days=7)


def housekeeping(now=None) -> dict:
    """Daily: erase accounts whose 30 days are over, remove old exports, apply retention (D-137)."""
    from apps.audit.models import AuditEvent
    from apps.subscriptions.models import Invoice, PaymentEvent, Subscription

    now = now or timezone.now()
    counts = {"erased": 0, "failed": 0, "exports": 0, "audit": 0, "invoices": 0}
    for req in DeletionRequest.objects.filter(status=DeletionRequest.Status.PENDING, due_at__lte=now):
        try:
            erase(req, now=now)
            counts["erased"] += 1
        except Exception:  # one failure must not block the others; it is retried tomorrow
            log.exception("erasure failed for deletion request %s", req.public_id)
            counts["failed"] += 1

    old = DataExport.objects.filter(
        Q(expires_at__lte=now) | Q(status=DataExport.Status.FAILED, created_at__lte=now - EXPORT_KEEP)
    )
    keys = [k for k in old.values_list("storage_key", flat=True) if k]
    counts["exports"] = old.delete()[0]
    transaction.on_commit(lambda: _delete_files(keys))

    cutoff = now - AUDIT_KEEP
    q = Q(chamber__erased_at__lte=cutoff) | Q(actor__erased_at__lte=cutoff, chamber__isnull=True)
    counts["audit"] = AuditEvent.objects.filter(q).delete()[0]  # queryset delete: retention, not edits

    gone = Invoice.objects.filter(chamber__erased_at__isnull=False, issued_at__lte=now - INVOICE_KEEP)
    sub_ids = list(gone.values_list("subscription_id", flat=True))
    counts["invoices"] = gone.delete()[0]
    old_subs = Subscription.objects.filter(pk__in=sub_ids, invoices__isnull=True)
    PaymentEvent.objects.filter(subscription__in=old_subs).delete()
    old_subs.delete()
    return counts
