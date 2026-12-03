"""The single way to write audit events."""

from typing import Any

from django.db import models

from .models import AuditEvent

SENSITIVE_KEYS = {"password", "token", "secret", "code", "otp", "otp_code", "new_password", "old_password"}


def _client_ip(request) -> str | None:
    if request is None:
        return None
    return request.META.get("REMOTE_ADDR") or None


def record(
    action: str,
    *,
    request=None,
    actor=None,
    chamber=None,
    obj: models.Model | None = None,
    metadata: dict[str, Any] | None = None,
) -> AuditEvent:
    if actor is None and request is not None and getattr(request, "user", None) is not None:
        actor = request.user if request.user.is_authenticated else None
    clean = {k: v for k, v in (metadata or {}).items() if k.lower() not in SENSITIVE_KEYS}
    object_id = ""
    if obj is not None:
        object_id = str(getattr(obj, "public_id", None) or obj.pk)
    return AuditEvent.objects.create(
        action=action,
        actor=actor,
        chamber=chamber,
        object_type=obj._meta.label if obj is not None else "",
        object_id=object_id,
        ip_address=_client_ip(request),
        user_agent=(request.META.get("HTTP_USER_AGENT", "")[:300] if request is not None else ""),
        metadata=clean,
    )
