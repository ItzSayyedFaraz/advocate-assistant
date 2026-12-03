"""Prepare a client message: click-to-send link + log entry + case timeline + audit."""

from rest_framework.exceptions import ValidationError

from apps.audit import service as audit
from apps.cases.timeline import add_event

from . import templates
from .models import ClientMessageLog, TemplateKind


def _approved(user) -> dict:
    return {"approved_by": user.pk} if user is not None else {}


def log_and_link(
    request, *, case, client, text, kind, channel, language, hearing=None, actor=None, approved_by=None
) -> dict:
    actor = actor or request.user
    link = None
    if channel != "copy":
        phone = templates.normalise_indian_phone(
            (client.whatsapp_phone or client.phone) if channel == "whatsapp_link" else client.phone
        )
        if phone is None:
            raise ValidationError({"client": ["This client has no valid mobile number."]}, code="no_phone")
        link = (templates.whatsapp_link if channel == "whatsapp_link" else templates.sms_link)(phone, text)
    entry = ClientMessageLog.objects.create(
        chamber=client.chamber,
        client=client,
        case=case,
        hearing=hearing,
        kind=kind,
        channel=channel,
        language=language,
        text=text,
        sent_by=actor,
    )
    if case is not None:
        add_event(
            case,
            "client_message_sent" if kind == TemplateKind.HEARING_DATE else "payment_reminder_sent",
            actor=actor,
            client=client.name,
            channel=channel,
            language=language,
        )
    audit.record(
        "client_message.prepare",
        request=request,
        actor=actor,
        chamber=client.chamber,
        obj=entry,
        metadata={"kind": kind, "channel": channel, **_approved(approved_by)},
    )
    return {"text": text, "link": link, "log_id": str(entry.public_id)}
