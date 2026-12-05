"""Build "export my data" ZIP files (D-135).

The ZIP holds readable JSON (one file per kind of record) plus the stored files themselves. It is
built in a temporary file, saved to private storage under a random name, and downloaded only by the
person who asked for it, within 7 days.

Never exported: password hashes, two-factor secrets and recovery codes, internal storage keys,
search vectors. Other people appear by name only (no email or phone) in a personal export.
"""

from __future__ import annotations

import datetime as dt
import json
import re
import secrets
import tempfile
import uuid
import zipfile
from collections.abc import Iterable
from decimal import Decimal

from django.apps import apps
from django.conf import settings
from django.db import models
from django.utils import timezone

from apps.core.storage import get_storage

SECRET_FIELDS = {
    "password",
    "totp_secret_encrypted",
    "code_hash",
    "session_epoch",
    "storage_key",
    "certificate_key",
    "attachment_key",
    "order_copy_key",
    "result_key",
    "file_key",
    "search_vector",
    "embedding",
    "sha256",
    "dedupe_key",
}
# Never part of a chamber export: platform records, or copies kept for the platform's own duties.
CHAMBER_EXCLUDE = {
    "subscriptions.PaymentEvent",
    "subscriptions.UsageCounter",
    "adminconsole.SupportAccessGrant",
    "privacy.DataExport",
    "privacy.DeletionRequest",
}
README = """Advocate Assistant - data export
================================

Made on: {made}
Contents: {scope}

Each .json file holds one kind of record. Dates are in ISO format (YYYY-MM-DD, times with the
time zone). People are shown by name. Files you uploaded are in the "files" folder.

Not included: passwords, two-factor secrets, internal file names, and search indexes.
This file is confidential. Keep it safe; it may contain client information.
"""


def _plain(value):
    if isinstance(value, dt.datetime | dt.date | dt.time):
        return value.isoformat()
    if isinstance(value, Decimal | uuid.UUID):
        return str(value)
    if isinstance(value, bytes | memoryview):
        return None
    return value


def _label(obj, *, emails: bool) -> str | None:
    if obj is None:
        return None
    if obj._meta.label == settings.AUTH_USER_MODEL:
        return f"{obj.full_name} <{obj.email}>" if emails else obj.full_name
    if hasattr(obj, "public_id"):
        return str(obj.public_id)
    return str(obj)


def rows(qs: Iterable[models.Model], *, emails: bool = True, exclude: set[str] = frozenset()) -> list[dict]:
    out = []
    for obj in qs:
        item = {}
        for f in obj._meta.concrete_fields:
            if f.name in SECRET_FIELDS or f.name in exclude or f.name == "id":
                continue
            if "Vector" in type(f).__name__:
                continue
            if f.is_relation:
                item[f.name] = _label(getattr(obj, f.name), emails=emails)
            else:
                item[f.name] = _plain(getattr(obj, f.attname))
        out.append(item)
    return out


def _safe(name: str) -> str:
    name = re.sub(r"[^\w\-. ()ऀ-ॿ]+", "_", name or "").strip(" ._")
    return (name or "file")[:120]


class ZipBuilder:
    def __init__(self, scope: str):
        self.tmp = tempfile.TemporaryFile()
        self.zip = zipfile.ZipFile(self.tmp, "w", compression=zipfile.ZIP_DEFLATED)
        self.files = 0
        self.names: set[str] = set()
        self.zip.writestr("README.txt", README.format(made=timezone.now().isoformat(), scope=scope))

    def json(self, name: str, data) -> None:
        self.zip.writestr(f"{name}.json", json.dumps(data, ensure_ascii=False, indent=1, default=str))

    def file(self, path: str, key: str) -> None:
        if not key:
            return
        base, n = path, 1
        while path in self.names:
            n += 1
            stem, dot, ext = base.rpartition(".")
            path = f"{stem} ({n}).{ext}" if dot else f"{base} ({n})"
        self.names.add(path)
        try:
            with get_storage().open(key) as src, self.zip.open(f"files/{path}", "w", force_zip64=True) as dst:
                while chunk := src.read(1024 * 1024):
                    dst.write(chunk)
            self.files += 1
        except FileNotFoundError:
            self.zip.writestr(f"files/{path}.missing.txt", "This file was not found in storage.")

    def save(self) -> tuple[str, int]:
        self.zip.close()
        size = self.tmp.tell()
        self.tmp.seek(0)
        key = f"exports/{secrets.token_hex(16)}.zip"

        def chunks():
            while chunk := self.tmp.read(1024 * 1024):
                yield chunk

        get_storage().save(key, chunks(), "application/zip")
        self.tmp.close()
        return key, size


# ------------------------------------------------------------------------------------ personal


def personal(builder: ZipBuilder, user) -> None:
    from apps.accounts.models import AdvocateProfile, VerificationRequest
    from apps.adminconsole.models import SupportTicket, TicketMessage
    from apps.ai_assistant.models import ResearchMessage, ResearchSession
    from apps.appointments.models import Appointment
    from apps.audit.models import AuditEvent
    from apps.chambers.models import Membership
    from apps.chat.models import Message
    from apps.directory.models import ProblemDescription
    from apps.documents.models import DownloadItem
    from apps.forum.models import Bookmark, Comment, Discussion, Follow, Stance
    from apps.library.models import Bookmark as LibraryBookmark
    from apps.library.models import Folder, TopicFollow
    from apps.notifications.models import Notification, NotificationPreference

    b, e = builder, False  # other people by name only
    b.json("account", rows([user]))
    profile = AdvocateProfile.objects.filter(user=user).first()
    if profile:
        b.json("advocate_profile", rows([profile]))
        reqs = VerificationRequest.objects.filter(profile=profile)
        b.json("verification_requests", rows(reqs, emails=e))
        for r in reqs:
            b.file(f"verification/{r.created_at:%Y-%m-%d}-certificate", r.certificate_key)
    b.json("chamber_memberships", rows(Membership.objects.filter(user=user), emails=e))
    b.json("notification_settings", rows(NotificationPreference.objects.filter(user=user)))
    b.json("notifications", rows(Notification.objects.filter(user=user), emails=e))
    appts = Appointment.objects.filter(models.Q(client=user) | models.Q(advocate=user))
    b.json("appointments", rows(appts, emails=e))
    b.json("problem_descriptions", rows(ProblemDescription.objects.filter(client=user), emails=e))
    b.json(
        "chat_messages", rows(Message.objects.filter(thread__participants__user=user).distinct(), emails=e)
    )
    b.json("forum_discussions", rows(Discussion.objects.filter(author=user), emails=e))
    b.json("forum_comments", rows(Comment.objects.filter(author=user), emails=e))
    b.json("forum_stances", rows(Stance.objects.filter(author=user), emails=e))
    b.json("forum_follows_and_bookmarks", rows(Follow.objects.filter(user=user), emails=e)
           + rows(Bookmark.objects.filter(user=user), emails=e))  # fmt: skip
    sessions = ResearchSession.objects.filter(user=user)
    b.json("ai_research_sessions", rows(sessions, emails=e))
    b.json("ai_research_answers", rows(ResearchMessage.objects.filter(session__in=sessions), emails=e))
    b.json("library_folders_bookmarks_follows", rows(Folder.objects.filter(owner=user))
           + rows(LibraryBookmark.objects.filter(owner=user)) + rows(TopicFollow.objects.filter(owner=user)))  # fmt: skip
    tickets = SupportTicket.objects.filter(user=user)
    b.json("support_requests", rows(tickets, emails=e))
    b.json("support_messages", rows(TicketMessage.objects.filter(ticket__in=tickets), emails=e))
    downloads = DownloadItem.objects.filter(owner=user)
    b.json("my_downloads", rows(downloads, emails=e))
    for d in downloads:
        b.file(f"my-downloads/{_safe(d.original_name or d.title)}", d.storage_key)
    b.json("my_activity_log", rows(AuditEvent.objects.filter(actor=user).order_by("created_at"), emails=e))


# ------------------------------------------------------------------------------------ chamber


def _chamber_models():
    """(model, lookup) for every model holding a chamber's records: a direct `chamber` link, or one
    step away through a model that has it (e.g. document versions through documents)."""
    from apps.chambers.models import Chamber

    direct, found = [], []
    for model in apps.get_models():
        f = next((f for f in model._meta.concrete_fields if f.name == "chamber" and f.is_relation), None)
        if f is not None and f.related_model is Chamber:
            direct.append(model)
    for model in apps.get_models():
        if model._meta.label in CHAMBER_EXCLUDE or model is Chamber:
            continue
        if model in direct:
            found.append((model, "chamber"))
            continue
        for f in model._meta.concrete_fields:
            if f.is_relation and f.many_to_one and f.related_model in direct and f.related_model is not model:
                found.append((model, f"{f.name}__chamber"))
                break
    return found


def chamber(builder: ZipBuilder, chamber_obj) -> None:
    from apps.cases.models import Case
    from apps.documents.models import DocumentVersion
    from apps.hearings.models import Hearing

    builder.json("chamber", rows([chamber_obj]))
    for model, lookup in sorted(_chamber_models(), key=lambda m: m[0]._meta.label):
        qs = model._default_manager.filter(**{lookup: chamber_obj})
        data = rows(qs.iterator(chunk_size=500))
        if data:
            builder.json(f"records/{model._meta.app_label}.{model._meta.model_name}", data)

    refs = dict(Case.objects.filter(chamber=chamber_obj).values_list("pk", "internal_ref"))
    versions = DocumentVersion.objects.filter(document__chamber=chamber_obj).select_related("document")
    for v in versions.iterator(chunk_size=200):
        folder = _safe(refs.get(v.document.case_id, "case"))
        name = _safe(v.original_name or v.document.title)
        builder.file(f"cases/{folder}/{_safe(v.document.title)}/v{v.number}-{name}", v.storage_key)
    hearings = Hearing.objects.filter(chamber=chamber_obj).exclude(order_copy_key="")
    for h in hearings.iterator(chunk_size=200):
        builder.file(
            f"cases/{_safe(refs.get(h.case_id, 'case'))}/orders/{h.hearing_date:%Y-%m-%d}-order",
            h.order_copy_key,
        )


def build(export) -> None:
    """Fill and store one DataExport (called from the Celery task)."""
    builder = ZipBuilder("whole chamber" if export.scope == export.Scope.CHAMBER else "your own data")
    if export.scope == export.Scope.CHAMBER:
        chamber(builder, export.chamber)
    else:
        personal(builder, export.user)
    export.storage_key, export.size = builder.save()
    export.file_count = builder.files
