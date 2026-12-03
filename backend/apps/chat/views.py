"""Chat threads (participants only), attachments, search, read status; the client dashboard."""

from __future__ import annotations

from django.conf import settings
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.appointments.models import Appointment
from apps.appointments.views import AppointmentSerializer, mine
from apps.audit import service as audit
from apps.core import files, signed_links
from apps.documents.views import DOC_TYPES, clean_name

from . import services
from .models import Message, Thread

MAX_ATTACHMENT = 10 * 1024 * 1024


def message_json(m: Message, me, other_read_at) -> dict:
    return {
        "public_id": str(m.public_id),
        "sender": {"public_id": str(m.sender.public_id), "full_name": m.sender.full_name},
        "mine": m.sender_id == me.pk,
        "body": m.body,
        "attachment": {"name": m.attachment_name, "mime": m.attachment_mime, "size": m.attachment_size}
        if m.attachment_key
        else None,
        "created_at": m.created_at.isoformat(),
        "read": bool(other_read_at and other_read_at >= m.created_at) if m.sender_id == me.pk else True,
    }


def thread_json(t: Thread, me) -> dict:
    a = t.appointment
    other = a.client if a.advocate_id == me.pk else a.advocate
    last = t.messages.order_by("-created_at").first()
    return {
        "public_id": str(t.public_id),
        "appointment": {"public_id": str(a.public_id), "start": a.start.isoformat(), "status": a.status},
        "other": {"public_id": str(other.public_id), "full_name": other.full_name},
        "unread": getattr(t, "unread", 0),
        "last_message_at": t.last_message_at.isoformat() if t.last_message_at else None,
        "last_message": (last.body[:80] if last.body else f"📎 {last.attachment_name}") if last else "",
        "can_write": services.can_write(t),
    }


def my_thread(request, public_id) -> Thread:
    return get_object_or_404(services.threads_of(request.user), public_id=public_id)


class ThreadsView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses={200: None})
    def get(self, request):
        threads = services.threads_of(request.user).exclude(appointment__status=Appointment.Status.HELD)[:100]
        return Response([thread_json(t, request.user) for t in threads])


class MessagesView(APIView):
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    @extend_schema(
        parameters=[
            OpenApiParameter("q", str, description="Search this conversation"),
            OpenApiParameter("after", str),
        ],
        responses={200: None},
    )
    def get(self, request, public_id):
        thread = my_thread(request, public_id)
        qs = thread.messages.select_related("sender")
        q = request.query_params.get("q", "").strip()
        if q:
            qs = qs.filter(Q(body__icontains=q) | Q(attachment_name__icontains=q))
        after = parse_datetime(request.query_params.get("after", "") or "")
        if after:
            qs = qs.filter(created_at__gt=after)
        other = thread.participants.exclude(user=request.user).first()
        other_read = other.last_read_at if other else None
        out = [message_json(m, request.user, other_read) for m in qs.order_by("-created_at")[:500]][::-1]
        if not q:
            services.mark_read(thread, request.user)
        return Response({"thread": thread_json(thread, request.user), "messages": out})

    @extend_schema(
        request={
            "multipart/form-data": {
                "type": "object",
                "properties": {"body": {"type": "string"}, "file": {"type": "string", "format": "binary"}},
            }
        },
        responses={201: None},
    )
    def post(self, request, public_id):
        thread = my_thread(request, public_id)
        if not services.can_write(thread):
            raise ValidationError({"body": ["This conversation is closed."]}, code="thread_closed")
        body = str(request.data.get("body", "")).strip()[:5000]
        upload = request.FILES.get("file")
        attachment = None
        if upload is not None:
            mime = files.validate_upload(upload, DOC_TYPES, MAX_ATTACHMENT)
            attachment = {
                "attachment_key": files.store_private(upload, mime, f"chat/{thread.pk}"),
                "attachment_name": clean_name(upload.name) or "file",
                "attachment_mime": mime,
                "attachment_size": upload.size,
            }
        if not body and attachment is None:
            raise ValidationError({"body": ["Write a message or attach a file."]})
        message = services.post(thread, request.user, body, attachment)
        audit.record("chat.message", request=request, obj=thread, metadata={"attachment": bool(attachment)})
        return Response(message_json(message, request.user, None), status=status.HTTP_201_CREATED)


class AttachmentLinkView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses={200: None})
    def get(self, request, public_id):
        message = get_object_or_404(
            Message.objects.filter(thread__participants__user=request.user).exclude(attachment_key=""),
            public_id=public_id,
        )
        disposition = (
            "inline"
            if request.query_params.get("inline") == "true" and message.attachment_mime != files.DOCX
            else "attachment"
        )
        return Response(
            {
                "url": signed_links.make("chat", message.public_id, request.user, disposition),
                "expires_in": settings.SIGNED_LINK_MAX_AGE,
            }
        )


class ClientDashboardView(APIView):
    """Upcoming/past appointments, conversations with unread counts, files advocates sent me."""

    permission_classes = [IsAuthenticated]

    @extend_schema(responses={200: None})
    def get(self, request):
        me = request.user
        now = timezone.now()
        appts = mine(me).filter(client=me).exclude(status=Appointment.Status.HELD)
        upcoming = appts.filter(end__gte=now, status__in=["requested", "proposed", "accepted"]).order_by(
            "start"
        )[:20]
        past = appts.filter(Q(end__lt=now) | Q(status__in=["declined", "cancelled", "expired"])).order_by(
            "-start"
        )[:10]
        threads = list(services.threads_of(me).exclude(appointment__status=Appointment.Status.HELD)[:50])
        shared = (
            Message.objects.filter(thread__participants__user=me)
            .exclude(sender=me)
            .exclude(attachment_key="")
            .select_related("sender")
            .order_by("-created_at")[:30]
        )
        ctx = {"request": request}
        return Response(
            {
                "upcoming": AppointmentSerializer(upcoming, many=True, context=ctx).data,
                "past": AppointmentSerializer(past, many=True, context=ctx).data,
                "unread_messages": sum(getattr(t, "unread", 0) for t in threads),
                "threads": [thread_json(t, me) for t in threads[:10]],
                "shared_files": [
                    {
                        "message": str(m.public_id),
                        "name": m.attachment_name,
                        "mime": m.attachment_mime,
                        "size": m.attachment_size,
                        "from": m.sender.full_name,
                        "created_at": m.created_at.isoformat(),
                    }
                    for m in shared
                ],
            }
        )


def participant_can_read(user, message_public_id) -> Message:
    return get_object_or_404(
        Message.objects.filter(thread__participants__user=user).exclude(attachment_key=""),
        public_id=message_public_id,
    )
