"""Drafts (rich-text, on the Phase 3 review engine), export, templates, presets, letterhead."""

from __future__ import annotations

import re
import secrets

from django.db import transaction
from django.db.models import Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers, status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit import service as audit
from apps.cases.access import get_visible_case, visible_cases
from apps.chambers.permissions import IsActiveChamberMember
from apps.core import files
from apps.documents.models import DownloadItem
from apps.reviews import services as review_services
from apps.reviews.models import VersionedRecord, WorkingCopy
from apps.reviews.rules import can_review
from apps.reviews.serializers import RecordSerializer

from . import fill, render
from .models import ApprovalStatus, CourtPreset, Draft, Letterhead, Template

MEMBER = [IsAuthenticated, IsActiveChamberMember]
LANGUAGES = ("en", "mr", "hi")
PAGE_LABEL = {"en": "Page {page} of {pages}", "mr": "पान {page} / {pages}", "hi": "पृष्ठ {page} / {pages}"}
MAX_DOC_NODES = 2000


# --- rich-text document <-> versioned blocks ---------------------------------------------------
def _new_id() -> str:
    return "b" + secrets.token_hex(6)


def doc_to_blocks(doc) -> dict:
    """Each top-level node becomes one block; its id is kept in the node's `blockId` attribute."""
    if not isinstance(doc, dict) or doc.get("type") != "doc" or not isinstance(doc.get("content", []), list):
        raise ValidationError({"content": ["Expected a rich-text document."]}, code="invalid_content")
    nodes = doc.get("content") or []
    if len(nodes) > MAX_DOC_NODES:
        raise ValidationError({"content": ["The document is too long."]}, code="invalid_content")
    seen: set[str] = set()
    blocks = []
    for node in nodes:
        if not isinstance(node, dict):
            raise ValidationError({"content": ["Expected a rich-text document."]}, code="invalid_content")
        node = dict(node)
        attrs = dict(node.get("attrs") or {})
        block_id = attrs.get("blockId")
        if not isinstance(block_id, str) or block_id in seen or not block_id:
            block_id = _new_id()
        seen.add(block_id)
        attrs["blockId"] = block_id
        node["attrs"] = attrs
        blocks.append({"id": block_id, "node": node})
    return review_services.clean_content({"blocks": blocks})


def text_to_doc(text: str) -> dict:
    """Plain text -> document: blank lines separate paragraphs; single line breaks are kept."""
    nodes = []
    for chunk in re.split(r"\n\s*\n", text.replace("\r\n", "\n")):
        lines = [ln.strip() for ln in chunk.split("\n")]
        content: list[dict] = []
        for i, line in enumerate(lines):
            if i:
                content.append({"type": "hardBreak"})
            if line:
                content.append({"type": "text", "text": line})
        if any(n["type"] == "text" for n in content):
            nodes.append({"type": "paragraph", "content": content})
    return {"type": "doc", "content": nodes}


def blocks_to_doc(content: dict) -> dict:
    return render.blocks_to_doc(content)


# --- serializers --------------------------------------------------------------------------------
class PresetSerializer(serializers.ModelSerializer):
    is_builtin = serializers.SerializerMethodField()
    approved_by_name = serializers.CharField(source="approved_by.full_name", default="", read_only=True)

    class Meta:
        model = CourtPreset
        fields = [
            "public_id",
            "code",
            "name_en",
            "name_mr",
            "paper",
            "margin_top_mm",
            "margin_right_mm",
            "margin_bottom_mm",
            "margin_left_mm",
            "font_family",
            "font_size_pt",
            "line_spacing",
            "blocks",
            "approval_status",
            "approved_by_name",
            "approved_at",
            "is_builtin",
        ]
        read_only_fields = [
            "public_id",
            "code",
            "approval_status",
            "approved_by_name",
            "approved_at",
            "is_builtin",
        ]

    def get_is_builtin(self, p) -> bool:
        return p.chamber_id is None

    def validate(self, attrs):
        for f in ("margin_top_mm", "margin_right_mm", "margin_bottom_mm", "margin_left_mm"):
            if f in attrs and not 5 <= attrs[f] <= 60:
                raise serializers.ValidationError({f: ["Margins must be between 5 and 60 mm."]})
        if "font_size_pt" in attrs and not 8 <= attrs["font_size_pt"] <= 20:
            raise serializers.ValidationError({"font_size_pt": ["Font size must be between 8 and 20."]})
        if "line_spacing" in attrs and not 1 <= attrs["line_spacing"] <= 3:
            raise serializers.ValidationError({"line_spacing": ["Line spacing must be between 1 and 3."]})
        blocks = attrs.get("blocks")
        if blocks is not None:
            ok = isinstance(blocks, dict) and all(
                k in ("cause_title", "verification", "signature")
                and isinstance(v, dict)
                and all(lang in LANGUAGES and isinstance(t, str) and len(t) <= 2000 for lang, t in v.items())
                for k, v in blocks.items()
            )
            if not ok:
                raise serializers.ValidationError({"blocks": ["Unexpected block format."]})
        return attrs


class TemplateSerializer(serializers.ModelSerializer):
    is_builtin = serializers.SerializerMethodField()
    approved_by_name = serializers.CharField(source="approved_by.full_name", default="", read_only=True)
    placeholders = serializers.SerializerMethodField()

    class Meta:
        model = Template
        fields = [
            "public_id",
            "category",
            "language",
            "title",
            "description",
            "approval_status",
            "approved_by_name",
            "approved_at",
            "is_builtin",
            "placeholders",
            "created_at",
            "updated_at",
        ]

    def get_is_builtin(self, t) -> bool:
        return t.chamber_id is None

    def get_placeholders(self, t) -> list[str]:
        found: set[str] = set()

        def walk(node):
            if isinstance(node, dict):
                if node.get("type") == "text":
                    found.update(fill.PLACEHOLDER.findall(node.get("text", "")))
                for c in node.get("content") or []:
                    walk(c)

        walk(t.body)
        return sorted(found)


class DraftSerializer(serializers.ModelSerializer):
    case = serializers.SerializerMethodField()
    preset = serializers.SerializerMethodField()
    template = serializers.SerializerMethodField()
    record = serializers.UUIDField(source="record.public_id", read_only=True)
    created_by_name = serializers.CharField(source="created_by.full_name", read_only=True)
    main_message = serializers.CharField(source="record.main_commit.message", read_only=True)

    class Meta:
        model = Draft
        fields = [
            "public_id",
            "title",
            "language",
            "case",
            "record",
            "preset",
            "template",
            "page_setup",
            "created_by_name",
            "main_message",
            "created_at",
            "updated_at",
        ]

    def get_case(self, d) -> dict:
        return {"public_id": str(d.case.public_id), "title": d.case.title}

    def get_preset(self, d) -> dict | None:
        if not d.preset_id:
            return None
        return {
            "public_id": str(d.preset.public_id),
            "name_en": d.preset.name_en,
            "name_mr": d.preset.name_mr,
            "approval_status": d.preset.approval_status,
        }

    def get_template(self, d) -> dict | None:
        if not d.template_id:
            return None
        return {
            "public_id": str(d.template.public_id),
            "title": d.template.title,
            "approval_status": d.template.approval_status,
        }


class LetterheadSerializer(serializers.ModelSerializer):
    class Meta:
        model = Letterhead
        fields = ["heading", "subheading", "address", "contact"]


# --- helpers ------------------------------------------------------------------------------------
def visible_drafts(membership):
    return Draft.objects.filter(case__in=visible_cases(membership)).select_related(
        "case", "record", "record__main_commit", "preset", "template", "created_by"
    )


def get_draft(membership, public_id) -> Draft:
    return get_object_or_404(visible_drafts(membership), public_id=public_id)


def presets_for(chamber):
    return CourtPreset.objects.filter(Q(chamber__isnull=True) | Q(chamber=chamber))


def templates_for(chamber):
    return Template.objects.filter(Q(chamber__isnull=True) | Q(chamber=chamber), is_active=True)


def _owner_only(request):
    if not request.membership.is_owner:
        raise PermissionDenied("Only the senior advocate can do this.", code="owner_only")


# --- drafts -------------------------------------------------------------------------------------
class CaseDraftsView(APIView):
    permission_classes = MEMBER

    @extend_schema(responses=DraftSerializer(many=True))
    def get(self, request, public_id):
        case = get_visible_case(request.membership, public_id)
        return Response(DraftSerializer(visible_drafts(request.membership).filter(case=case), many=True).data)

    @extend_schema(request=None, responses={201: DraftSerializer})
    @transaction.atomic
    def post(self, request, public_id):
        membership = request.membership
        case = get_visible_case(membership, public_id)
        title = str(request.data.get("title", "")).strip()[:200]
        if not title:
            raise ValidationError({"title": ["Give the draft a title."]})
        language = request.data.get("language") or "mr"
        if language not in LANGUAGES:
            raise ValidationError({"language": ["Unknown language."]})
        template = preset = None
        if request.data.get("template"):
            template = get_object_or_404(templates_for(case.chamber), public_id=request.data["template"])
            language = template.language
        if request.data.get("preset"):
            preset = get_object_or_404(presets_for(case.chamber), public_id=request.data["preset"])
        missing: list[str] = []
        doc = {"type": "doc", "content": []}
        if template is not None:
            doc, missing = fill.fill_doc(template.body, fill.case_values(case, request.user, language))
        elif request.data.get("text"):  # e.g. a new draft from dictation
            doc = text_to_doc(str(request.data["text"])[:200_000])
        content = doc_to_blocks(doc)
        record, copy = review_services.create_record(
            request, case, title, content, kind=VersionedRecord.Kind.DRAFT
        )
        draft = Draft.objects.create(
            chamber=case.chamber,
            case=case,
            record=record,
            title=title,
            language=language,
            preset=preset,
            template=template,
            page_setup=render.setup_from_preset(preset),
            created_by=request.user,
        )
        audit.record(
            "draft.create",
            request=request,
            chamber=case.chamber,
            obj=draft,
            metadata={"template": str(template.public_id) if template else ""},
        )
        data = DraftSerializer(draft).data
        data["missing_placeholders"] = missing
        data["my_copy"] = str(copy.public_id) if copy else None
        return Response(data, status=status.HTTP_201_CREATED)


class DraftDetailView(APIView):
    permission_classes = MEMBER

    @extend_schema(responses=DraftSerializer)
    def get(self, request, public_id):
        membership = request.membership
        draft = get_draft(membership, public_id)
        data = DraftSerializer(draft).data
        record = draft.record
        data["official"] = RecordSerializer(record).data["main"]
        data["official_doc"] = blocks_to_doc(record.main_commit.content)
        mine = record.working_copies.filter(owner=membership, status__in=["open", "submitted"]).first()
        data["my_copy"] = str(mine.public_id) if mine else None
        data["can_change_main"] = review_services.may_change_main(membership)
        data["can_review"] = can_review(membership)
        from apps.reviews.serializers import CommitBriefSerializer

        data["history"] = CommitBriefSerializer(
            record.commits.filter(working_copy__isnull=True)
            .select_related("author", "approved_by")
            .order_by("-created_at"),
            many=True,
        ).data
        return Response(data)

    @extend_schema(request=None, responses=DraftSerializer)
    def patch(self, request, public_id):
        draft = get_draft(request.membership, public_id)
        fields = []
        if "title" in request.data:
            title = str(request.data["title"]).strip()[:200]
            if not title:
                raise ValidationError({"title": ["Give the draft a title."]})
            draft.title = draft.record.title = title
            draft.record.save(update_fields=["title", "updated_at"])
            fields.append("title")
        if "preset" in request.data:
            preset = (
                get_object_or_404(presets_for(draft.chamber), public_id=request.data["preset"])
                if request.data["preset"]
                else None
            )
            draft.preset = preset
            if request.data.get("apply_preset"):
                keep = {
                    k: draft.page_setup.get(k) for k in ("header", "footer", "page_numbers", "letterhead")
                }
                draft.page_setup = {
                    **render.setup_from_preset(preset),
                    **{k: v for k, v in keep.items() if v is not None},
                }
            fields.append("preset")
        if "page_setup" in request.data:
            draft.page_setup = render.clean_setup(request.data["page_setup"], base=draft.page_setup or None)
            fields.append("page_setup")
        if fields:
            draft.save()
            audit.record(
                "draft.update", request=request, chamber=draft.chamber, obj=draft, metadata={"fields": fields}
            )
        return Response(DraftSerializer(draft).data)


class DraftCopyDocView(APIView):
    """The editor's starting point: my working copy as a rich-text document (autosave if newer)."""

    permission_classes = MEMBER

    @extend_schema(request=None, responses={200: None})
    @transaction.atomic
    def post(self, request, public_id):
        draft = get_draft(request.membership, public_id)
        copy = review_services.start_working_copy(draft.record, request.membership)
        data = {
            "copy": str(copy.public_id),
            "status": copy.status,
            "head": str(copy.head_commit.public_id),
            "head_message": copy.head_commit.message,
            "doc": blocks_to_doc(copy.head_commit.content),
            "autosave_doc": blocks_to_doc(copy.autosave) if copy.autosave else None,
            "autosaved_at": copy.autosaved_at,
            "is_behind": review_services.is_behind(copy),
        }
        open_review = copy.reviews.exclude(status__in=["approved", "rejected", "withdrawn"]).first()
        data["open_review"] = str(open_review.public_id) if open_review else None
        return Response(data)


class CopyDocSaveView(APIView):
    """Save (commit) or autosave a rich-text document into my working copy."""

    permission_classes = MEMBER

    @extend_schema(request=None, responses={200: None})
    def post(self, request, public_id):
        from apps.reviews.views import get_copy

        copy = get_copy(request.membership, public_id)
        content = doc_to_blocks(request.data.get("doc"))
        if request.data.get("autosave"):
            copy = review_services.autosave_copy(copy, request.user, content)
            return Response({"autosaved_at": copy.autosaved_at})
        message = str(request.data.get("message", "")).strip()[:200]
        if not message:
            raise ValidationError({"message": ["Write a short message about what you changed."]})
        with transaction.atomic():
            commit = review_services.commit_to_copy(copy, request.user, message, content)
        return Response({"commit": str(commit.public_id), "doc": blocks_to_doc(commit.content)}, status=201)


class DraftFillView(APIView):
    """'Fill from case' on an open document: replace {{placeholders}} with this case's data."""

    permission_classes = MEMBER

    @extend_schema(request=None, responses={200: None})
    def post(self, request, public_id):
        draft = get_draft(request.membership, public_id)
        doc = request.data.get("doc")
        doc_to_blocks(doc)  # validates
        filled, missing = fill.fill_doc(doc, fill.case_values(draft.case, request.user, draft.language))
        return Response({"doc": filled, "missing_placeholders": missing})


class DraftPresetBlocksView(APIView):
    """Cause title, verification and signature blocks of the draft's preset, filled for this case."""

    permission_classes = MEMBER

    @extend_schema(responses={200: None})
    def get(self, request, public_id):
        draft = get_draft(request.membership, public_id)
        if not draft.preset_id:
            return Response({"blocks": {}, "missing_placeholders": []})
        values = fill.case_values(draft.case, request.user, draft.language)
        missing: set[str] = set()
        out = {}
        for name, by_lang in (draft.preset.blocks or {}).items():
            text = by_lang.get(draft.language) or by_lang.get("en", "")
            out[name] = fill.fill_text(text, values, missing)
        return Response(
            {
                "blocks": out,
                "missing_placeholders": sorted(missing),
                "approval_status": draft.preset.approval_status,
            }
        )


def _export_source(request, draft: Draft):
    """official (default) or my/allowed working copy."""
    source = (
        request.query_params.get("source") or request.data.get("source") if hasattr(request, "data") else None
    )
    source = source or "official"
    if source == "official":
        return draft.record.main_commit.content, "official"
    copy = get_object_or_404(WorkingCopy, public_id=source, record=draft.record)
    if copy.owner_id != request.membership.pk and not can_review(request.membership):
        raise PermissionDenied("You cannot export someone else's working copy.")
    return copy.head_commit.content, "copy"


def _render(request, draft: Draft, fmt: str) -> tuple[bytes, str, str]:
    content, source = _export_source(request, draft)
    doc = blocks_to_doc(content)
    setup = render.clean_setup(draft.page_setup or {}, base=render.setup_from_preset(draft.preset))
    letterhead = Letterhead.objects.filter(user=request.user).first()
    safe_title = "".join(ch for ch in draft.title if ch not in '\\/:*?"<>|').strip() or "draft"
    if fmt == "docx":
        data = render.to_docx(doc, setup, title=draft.title, language=draft.language, letterhead=letterhead)
        return data, files.DOCX, f"{safe_title}.docx"
    data = render.to_pdf(
        doc,
        setup,
        title=draft.title,
        letterhead=letterhead,
        page_label=PAGE_LABEL.get(draft.language, PAGE_LABEL["en"]),
    )
    return data, "application/pdf", f"{safe_title}.pdf"


class DraftExportView(APIView):
    permission_classes = MEMBER

    @extend_schema(
        parameters=[
            OpenApiParameter("fmt", str, enum=["pdf", "docx"]),
            OpenApiParameter("source", str),
            OpenApiParameter("inline", bool),
        ],
        responses={(200, "application/octet-stream"): bytes},
    )
    def get(self, request, public_id):
        draft = get_draft(request.membership, public_id)
        fmt = request.query_params.get("fmt", "pdf")  # not "format": DRF reserves it
        if fmt not in ("pdf", "docx"):
            raise ValidationError({"fmt": ["Choose pdf or docx."]})
        data, mime, filename = _render(request, draft, fmt)
        audit.record(
            "draft.export", request=request, chamber=draft.chamber, obj=draft, metadata={"format": fmt}
        )
        response = HttpResponse(data, content_type=mime)
        inline = fmt == "pdf" and request.query_params.get("inline") == "true"
        from urllib.parse import quote

        response["Content-Disposition"] = (
            f'{"inline" if inline else "attachment"}; filename="draft.{fmt}"; '
            f"filename*=UTF-8''{quote(filename)}"
        )
        response["Cache-Control"] = "private, no-store"
        response["X-Content-Type-Options"] = "nosniff"
        return response


class DraftSaveToDownloadsView(APIView):
    permission_classes = MEMBER

    @extend_schema(request=None, responses={201: None})
    def post(self, request, public_id):
        draft = get_draft(request.membership, public_id)
        fmt = request.data.get("fmt", "pdf")
        if fmt not in ("pdf", "docx"):
            raise ValidationError({"fmt": ["Choose pdf or docx."]})
        data, mime, filename = _render(request, draft, fmt)
        kind = (
            DownloadItem.Kind.VAKALATNAMA
            if draft.template_id and draft.template.category == Template.Category.VAKALATNAMA
            else DownloadItem.Kind.EXPORT
        )
        item = DownloadItem.objects.create(
            owner=request.user,
            title=f"{draft.title} ({draft.case.title})"[:200],
            kind=kind,
            storage_key=files.store_bytes(data, mime, f"downloads/{request.user.pk}"),
            mime=mime,
            size=len(data),
            original_name=filename,
        )
        audit.record(
            "download.add", request=request, chamber=draft.chamber, obj=item, metadata={"kind": kind}
        )
        return Response(
            {"public_id": str(item.public_id), "title": item.title}, status=status.HTTP_201_CREATED
        )


class DraftSaveAsTemplateView(APIView):
    """Save the official version as one of the chamber's own templates."""

    permission_classes = MEMBER

    @extend_schema(request=None, responses={201: TemplateSerializer})
    def post(self, request, public_id):
        draft = get_draft(request.membership, public_id)
        title = str(request.data.get("title", "")).strip()[:200] or draft.title
        category = request.data.get("category", Template.Category.OTHER)
        if category not in Template.Category.values:
            raise ValidationError({"category": ["Unknown category."]})
        template = Template.objects.create(
            chamber=draft.chamber,
            category=category,
            language=draft.language,
            title=title,
            description=str(request.data.get("description", ""))[:300],
            body=blocks_to_doc(draft.record.main_commit.content),
            created_by=request.user,
            approval_status=ApprovalStatus.UNVERIFIED,
        )
        audit.record("template.create", request=request, chamber=draft.chamber, obj=template)
        return Response(TemplateSerializer(template).data, status=status.HTTP_201_CREATED)


# --- templates ----------------------------------------------------------------------------------
class TemplateListView(APIView):
    permission_classes = MEMBER

    @extend_schema(
        parameters=[OpenApiParameter("category", str), OpenApiParameter("language", str)],
        responses=TemplateSerializer(many=True),
    )
    def get(self, request):
        qs = templates_for(request.membership.chamber).select_related("approved_by")
        if request.query_params.get("category"):
            qs = qs.filter(category=request.query_params["category"])
        if request.query_params.get("language"):
            qs = qs.filter(language=request.query_params["language"])
        return Response(TemplateSerializer(qs, many=True).data)


class TemplatePlaceholdersView(APIView):
    permission_classes = MEMBER

    @extend_schema(responses={200: None})
    def get(self, request):
        return Response(
            [{"name": k, "label_en": en, "label_mr": mr} for k, (en, mr) in fill.PLACEHOLDERS.items()]
        )


class TemplateDetailView(APIView):
    permission_classes = MEMBER

    def _get(self, request, public_id) -> Template:
        return get_object_or_404(templates_for(request.membership.chamber), public_id=public_id)

    @extend_schema(responses=TemplateSerializer)
    def get(self, request, public_id):
        template = self._get(request, public_id)
        data = TemplateSerializer(template).data
        data["body"] = template.body
        return Response(data)

    @extend_schema(request=None, responses=TemplateSerializer)
    def patch(self, request, public_id):
        template = self._get(request, public_id)
        if template.chamber_id is None:
            raise PermissionDenied(
                "Built-in templates cannot be changed. Save a copy instead.", code="builtin"
            )
        if not (request.membership.is_owner or template.created_by_id == request.user.id):
            raise PermissionDenied("Only the senior advocate or its author can change this template.")
        for field in ("title", "description"):
            if field in request.data:
                setattr(template, field, str(request.data[field]).strip()[: 200 if field == "title" else 300])
        if "category" in request.data:
            if request.data["category"] not in Template.Category.values:
                raise ValidationError({"category": ["Unknown category."]})
            template.category = request.data["category"]
        if not template.title:
            raise ValidationError({"title": ["Give the template a title."]})
        template.save()
        return Response(TemplateSerializer(template).data)

    @extend_schema(responses={204: None})
    def delete(self, request, public_id):
        template = self._get(request, public_id)
        if template.chamber_id is None:
            raise PermissionDenied("Built-in templates cannot be removed.", code="builtin")
        if not (request.membership.is_owner or template.created_by_id == request.user.id):
            raise PermissionDenied("Only the senior advocate or its author can remove this template.")
        template.is_active = False
        template.save(update_fields=["is_active", "updated_at"])
        audit.record("template.remove", request=request, chamber=template.chamber, obj=template)
        return Response(status=status.HTTP_204_NO_CONTENT)


class TemplateApproveView(APIView):
    """Senior marks a template as checked. A built-in one is first copied into the chamber."""

    permission_classes = MEMBER

    @extend_schema(request=None, responses=TemplateSerializer)
    def post(self, request, public_id):
        _owner_only(request)
        template = get_object_or_404(templates_for(request.membership.chamber), public_id=public_id)
        if template.chamber_id is None:
            template = Template.objects.create(
                chamber=request.membership.chamber,
                code=template.code,
                category=template.category,
                language=template.language,
                title=template.title,
                description="",
                body=template.body,
                created_by=request.user,
            )
        template.approval_status = ApprovalStatus.APPROVED
        template.approved_by, template.approved_at = request.user, timezone.now()
        template.save()
        audit.record("template.approve", request=request, chamber=template.chamber, obj=template)
        return Response(TemplateSerializer(template).data)


# --- presets ------------------------------------------------------------------------------------
class PresetListView(APIView):
    permission_classes = MEMBER

    @extend_schema(responses=PresetSerializer(many=True))
    def get(self, request):
        return Response(PresetSerializer(presets_for(request.membership.chamber), many=True).data)


class PresetDetailView(APIView):
    permission_classes = MEMBER

    @extend_schema(request=PresetSerializer, responses=PresetSerializer)
    def patch(self, request, public_id):
        _owner_only(request)
        preset = get_object_or_404(CourtPreset, public_id=public_id, chamber=request.membership.chamber)
        serializer = PresetSerializer(preset, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        # any change makes it unverified again until the senior approves the new values
        serializer.save(approval_status=ApprovalStatus.UNVERIFIED, approved_by=None, approved_at=None)
        audit.record("preset.update", request=request, chamber=preset.chamber, obj=preset)
        return Response(serializer.data)


class PresetCopyView(APIView):
    """Make an editable chamber copy of a preset (built-in presets are read-only)."""

    permission_classes = MEMBER

    @extend_schema(request=None, responses={201: PresetSerializer})
    def post(self, request, public_id):
        _owner_only(request)
        source = get_object_or_404(presets_for(request.membership.chamber), public_id=public_id)
        chamber = request.membership.chamber
        code = source.code
        n = 1
        while CourtPreset.objects.filter(chamber=chamber, code=code).exists():
            n += 1
            code = f"{source.code}-{n}"
        copy = CourtPreset.objects.create(
            chamber=chamber,
            code=code,
            name_en=source.name_en,
            name_mr=source.name_mr,
            paper=source.paper,
            margin_top_mm=source.margin_top_mm,
            margin_right_mm=source.margin_right_mm,
            margin_bottom_mm=source.margin_bottom_mm,
            margin_left_mm=source.margin_left_mm,
            font_family=source.font_family,
            font_size_pt=source.font_size_pt,
            line_spacing=source.line_spacing,
            blocks=source.blocks,
            based_on=source,
        )
        audit.record("preset.copy", request=request, chamber=chamber, obj=copy)
        return Response(PresetSerializer(copy).data, status=status.HTTP_201_CREATED)


class PresetApproveView(APIView):
    permission_classes = MEMBER

    @extend_schema(request=None, responses=PresetSerializer)
    def post(self, request, public_id):
        _owner_only(request)
        preset = get_object_or_404(CourtPreset, public_id=public_id, chamber=request.membership.chamber)
        preset.approval_status = ApprovalStatus.APPROVED
        preset.approved_by, preset.approved_at = request.user, timezone.now()
        preset.save()
        audit.record("preset.approve", request=request, chamber=preset.chamber, obj=preset)
        return Response(PresetSerializer(preset).data)


# --- letterhead ---------------------------------------------------------------------------------
class LetterheadView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=LetterheadSerializer)
    def get(self, request):
        letterhead = Letterhead.objects.filter(user=request.user).first()
        if letterhead:
            return Response({**LetterheadSerializer(letterhead).data, "saved": True})
        profile = getattr(request.user, "advocate_profile", None)
        suggestion = {
            "heading": f"Adv. {request.user.full_name}",
            "subheading": " · ".join(
                x
                for x in [
                    profile.qualifications if profile else "",
                    f"Enrolment No. {profile.enrolment_number}"
                    if profile and profile.enrolment_number
                    else "",
                ]
                if x
            ),
            "address": ", ".join(x for x in [profile.office_address, profile.city] if x) if profile else "",
            "contact": " · ".join(x for x in [profile.contact_phone, profile.contact_email] if x)
            if profile
            else "",
        }
        return Response({**suggestion, "saved": False})

    @extend_schema(request=LetterheadSerializer, responses=LetterheadSerializer)
    def put(self, request):
        if request.user.account_type == "client":
            raise PermissionDenied("Letterheads are for advocates.")
        letterhead, _ = Letterhead.objects.get_or_create(user=request.user)
        serializer = LetterheadSerializer(letterhead, data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        audit.record("letterhead.update", request=request, obj=letterhead)
        return Response({**serializer.data, "saved": True})
