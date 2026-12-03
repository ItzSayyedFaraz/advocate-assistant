"""Research library API. Readable by advocates, juniors and chamber staff; folders, bookmarks,
notes and followed topics are private to their owner (others get 404)."""

from __future__ import annotations

from django.db.models import Count, Max
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers, status
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.accounts.models import AccountType
from apps.core import signed_links

from . import search
from .models import (
    Act,
    Bookmark,
    Document,
    Folder,
    IngestRun,
    Judgment,
    JudgmentParagraph,
    Section,
    Source,
    TopicFollow,
)

RESEARCHERS = {AccountType.ADVOCATE, AccountType.JUNIOR, AccountType.STAFF, AccountType.ADMIN}


class IsResearcher(BasePermission):
    message = "The research library is for advocates and their chamber staff."

    def has_permission(self, request, view):
        return bool(
            request.user and request.user.is_authenticated and request.user.account_type in RESEARCHERS
        )


class IsPlatformAdmin(BasePermission):
    def has_permission(self, request, view):
        return bool(
            request.user and request.user.is_authenticated and request.user.account_type == AccountType.ADMIN
        )


def source_json(s: Source) -> dict:
    return {"code": s.code, "name": s.name, "url": s.url, "licence": s.licence, "attribution": s.attribution}


def judgment_summary(j: Judgment) -> dict:
    return {
        "public_id": str(j.public_id),
        "case_name": j.case_name,
        "case_number": j.case_number,
        "court_level": j.court_level,
        "court_name": j.court_name,
        "bench": j.bench,
        "neutral_citation": j.neutral_citation,
        "reported_citation": j.reported_citation,
        "cnr": j.cnr,
        "judges": j.judges,
        "decision_date": j.decision_date.isoformat() if j.decision_date else None,
        "added_at": j.added_at.isoformat(),
        "disposal": j.disposal,
        "text_status": j.text_status,
        "country": j.country,
        "state": j.state,
        "language": j.language,
    }


def section_summary(s: Section) -> dict:
    return {
        "act": {"code": s.act.code, "short_title": s.act.short_title, "status": s.act.status},
        "number": s.number,
        "heading": s.heading,
        "chapter": s.chapter,
    }


def provenance(obj) -> dict:
    return {
        "source": source_json(obj.source),
        "source_url": obj.source_url,
        "licence": obj.licence,
        "retrieved_at": obj.retrieved_at.isoformat(),
        "version": obj.version,
        "added_at": obj.added_at.isoformat(),
    }


def _page(request) -> int:
    try:
        return max(1, min(int(request.query_params.get("page", 1)), 500))
    except ValueError:
        return 1


SEARCH_PARAMS = [
    OpenApiParameter("q", str),
    OpenApiParameter("type", str, enum=["judgments", "acts", "documents"]),
    OpenApiParameter("mode", str, enum=["keyword", "phrase", "semantic"]),
    *(
        OpenApiParameter(n, str)
        for n in (
            "court_level",
            "court",
            "judge",
            "case_name",
            "citation",
            "from",
            "to",
            "added_after",
            "act",
            "section",
            "country",
            "state",
            "language",
            "level",
            "doc_type",
            "authority",
        )
    ),
    OpenApiParameter("page", int),
]


class SearchView(APIView):
    permission_classes = [IsResearcher]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "library_search"

    @extend_schema(parameters=SEARCH_PARAMS, responses={200: None})
    def get(self, request):
        params = request.query_params
        mode = params.get("mode") or "keyword"
        if mode not in ("keyword", "phrase", "semantic"):
            raise ValidationError({"mode": ["Choose keyword, phrase or semantic."]})
        if mode == "semantic" and not (params.get("q") or "").strip():
            raise ValidationError({"q": ["Type what you are looking for."]})
        for name in ("from", "to", "added_after"):
            v = params.get(name)
            if v and not serializers.DateField().to_internal_value(v):
                raise ValidationError({name: ["Use YYYY-MM-DD."]})
        page = _page(request)
        if params.get("type") == "acts":
            hits, total = search.search_sections(params, page)
            results = [{**section_summary(h.obj), "snippet": h.snippet, "score": h.score} for h in hits]
        elif params.get("type") == "documents":
            hits, total = search.search_documents(params, page)
            results = [
                {
                    **document_summary(h.obj),
                    "paragraph": {"number": h.paragraph.number, "label": h.paragraph.label}
                    if h.paragraph
                    else None,
                    "snippet": h.snippet,
                    "score": h.score,
                }
                for h in hits
            ]
        else:
            hits, total = search.search_judgments(params, page)
            results = [
                {
                    **judgment_summary(h.obj),
                    "paragraph": {"number": h.paragraph.number, "label": h.paragraph.label}
                    if h.paragraph
                    else None,
                    "snippet": h.snippet,
                    "score": h.score,
                }
                for h in hits
            ]
        return Response({"count": total, "page": page, "page_size": search.PAGE_SIZE, "results": results})


def document_summary(d: Document) -> dict:
    return {
        "public_id": str(d.public_id),
        "title": d.title,
        "doc_type": d.doc_type,
        "authority": d.authority,
        "reference": d.reference,
        "issued_date": d.issued_date.isoformat() if d.issued_date else None,
        "language": d.language,
        "country": d.country,
        "state": d.state,
        "added_at": d.added_at.isoformat(),
        "text_status": d.text_status,
    }


class DocumentDetailView(APIView):
    permission_classes = [IsResearcher]

    @extend_schema(responses={200: None})
    def get(self, request, public_id):
        d = get_object_or_404(Document.objects.select_related("source"), public_id=public_id)
        return Response(
            {
                **document_summary(d),
                **provenance(d),
                "origin_note": d.origin_note,
                "page_count": d.page_count,
                "has_file": bool(d.file_key),
                "paragraphs": list(d.paragraphs.values("number", "label", "page", "text")),
                "bookmarks": my_bookmarks(request.user, document=d),
            }
        )


class DocumentFileView(APIView):
    """A short-lived signed link to the original uploaded PDF."""

    permission_classes = [IsResearcher]

    @extend_schema(request=None, responses={200: None})
    def post(self, request, public_id):
        d = get_object_or_404(Document, public_id=public_id)
        if not d.file_key:
            raise ValidationError({"detail": "No original file is stored for this document."})
        return Response(
            {"url": signed_links.make("library", d.public_id, request.user, disposition="inline")}
        )


def my_bookmarks(user, **target) -> list[dict]:
    return [bookmark_json(b) for b in Bookmark.objects.filter(owner=user, **target).select_related("folder")]


class JudgmentDetailView(APIView):
    permission_classes = [IsResearcher]

    @extend_schema(responses={200: None})
    def get(self, request, public_id):
        j = get_object_or_404(Judgment.objects.select_related("source"), public_id=public_id)
        paras = j.paragraphs.values("number", "label", "page", "text")
        return Response(
            {
                **judgment_summary(j),
                **provenance(j),
                "page_count": j.page_count,
                "paragraphs": list(paras),
                "bookmarks": my_bookmarks(request.user, judgment=j),
            }
        )


class ActListView(APIView):
    permission_classes = [IsResearcher]

    @extend_schema(responses={200: None}, operation_id="library_acts_list")
    def get(self, request):
        acts = Act.objects.select_related("source").annotate(n=Count("sections"))
        return Response(
            [
                {
                    "code": a.code,
                    "short_title": a.short_title,
                    "act_number": a.act_number,
                    "year": a.year,
                    "status": a.status,
                    "status_note": a.status_note,
                    "level": a.level,
                    "state": a.state,
                    "country": a.country,
                    "text_as_on": a.text_as_on,
                    "sections": a.n,
                    **provenance(a),
                }
                for a in acts
            ]
        )


class ActDetailView(APIView):
    permission_classes = [IsResearcher]

    @extend_schema(responses={200: None})
    def get(self, request, code):
        a = get_object_or_404(Act.objects.select_related("source"), code=code)
        return Response(
            {
                "code": a.code,
                "short_title": a.short_title,
                "act_number": a.act_number,
                "year": a.year,
                "status": a.status,
                "status_note": a.status_note,
                "level": a.level,
                "state": a.state,
                "country": a.country,
                "text_as_on": a.text_as_on,
                **provenance(a),
                "sections": list(a.sections.values("number", "heading", "chapter")),
            }
        )


def mapping_json(m, other: Section | None) -> dict:
    return {
        "relation": m.relation,
        "note": m.note,
        "source_name": m.source_name,
        "source_url": m.source_url,
        "section": section_summary(other) if other else None,
    }


class SectionDetailView(APIView):
    permission_classes = [IsResearcher]

    @extend_schema(responses={200: None})
    def get(self, request, code, number):
        s = get_object_or_404(
            Section.objects.select_related("act__source"), act__code=code, number__iexact=number
        )
        siblings = s.act.sections
        prev = siblings.filter(order__lt=s.order).order_by("-order").values_list("number", flat=True).first()
        nxt = siblings.filter(order__gt=s.order).order_by("order").values_list("number", flat=True).first()
        return Response(
            {
                **section_summary(s),
                "text": s.text,
                "act_detail": {
                    "text_as_on": s.act.text_as_on,
                    "status_note": s.act.status_note,
                    **provenance(s.act),
                },
                "previous": prev,
                "next": nxt,
                "old_equivalents": [
                    mapping_json(m, m.old_section) for m in s.maps_from.select_related("old_section__act")
                ],
                "new_equivalents": [
                    mapping_json(m, m.new_section) for m in s.maps_to.select_related("new_section__act")
                ],
                "bookmarks": my_bookmarks(request.user, section=s),
            }
        )


# ---------------------------------------------------------------- folders, bookmarks, follows


def folder_json(f: Folder) -> dict:
    return {"public_id": str(f.public_id), "name": f.name, "count": getattr(f, "n", None)}


def bookmark_json(b: Bookmark) -> dict:
    target: dict
    if b.judgment_id:
        j = b.judgment
        target = {"type": "judgment", "judgment": judgment_summary(j)}
        if b.paragraph_id:
            target["paragraph"] = {"number": b.paragraph.number, "label": b.paragraph.label,
                                   "text": b.paragraph.text[:400]}  # fmt: skip
    elif b.document_id:
        target = {"type": "document", "document": document_summary(b.document)}
    else:
        target = {"type": "section", "section": section_summary(b.section)}
    return {
        "public_id": str(b.public_id),
        "folder": folder_json(b.folder) if b.folder_id else None,
        "note": b.note,
        "created_at": b.created_at.isoformat(),
        **target,
    }


class ResearchFolderSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=120, trim_whitespace=True)


def _folder(user, public_id) -> Folder:
    return get_object_or_404(Folder, owner=user, public_id=public_id)


def _unique_folder(user, name, exclude=None):
    qs = Folder.objects.filter(owner=user, name__iexact=name)
    if exclude:
        qs = qs.exclude(pk=exclude.pk)
    if qs.exists():
        raise ValidationError({"name": ["You already have a folder with this name."]})


class FolderListView(APIView):
    permission_classes = [IsResearcher]

    @extend_schema(request=ResearchFolderSerializer, responses={200: None})
    def get(self, request):
        folders = Folder.objects.filter(owner=request.user).annotate(n=Count("bookmarks"))
        return Response([folder_json(f) for f in folders])

    @extend_schema(request=ResearchFolderSerializer, responses={201: None})
    def post(self, request):
        ser = ResearchFolderSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        _unique_folder(request.user, ser.validated_data["name"])
        f = Folder.objects.create(owner=request.user, name=ser.validated_data["name"])
        return Response(folder_json(f), status=status.HTTP_201_CREATED)


class FolderDetailView(APIView):
    permission_classes = [IsResearcher]

    @extend_schema(request=ResearchFolderSerializer, responses={200: None})
    def patch(self, request, public_id):
        f = _folder(request.user, public_id)
        ser = ResearchFolderSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        _unique_folder(request.user, ser.validated_data["name"], exclude=f)
        f.name = ser.validated_data["name"]
        f.save(update_fields=["name"])
        return Response(folder_json(f))

    @extend_schema(responses={204: None})
    def delete(self, request, public_id):
        _folder(request.user, public_id).delete()  # bookmarks stay, without a folder
        return Response(status=status.HTTP_204_NO_CONTENT)


class ResearchBookmarkSerializer(serializers.Serializer):
    judgment = serializers.UUIDField(required=False)
    paragraph = serializers.IntegerField(required=False, min_value=1)
    act = serializers.SlugField(required=False)
    document = serializers.UUIDField(required=False)
    section = serializers.CharField(required=False, max_length=20)
    folder = serializers.UUIDField(required=False, allow_null=True)
    note = serializers.CharField(required=False, allow_blank=True, max_length=5000)


class BookmarkListView(APIView):
    permission_classes = [IsResearcher]

    @extend_schema(parameters=[OpenApiParameter("folder", str)], responses={200: None})
    def get(self, request):
        qs = Bookmark.objects.filter(owner=request.user).select_related(
            "folder", "judgment", "paragraph", "section__act", "document"
        )
        folder = request.query_params.get("folder")
        if folder == "none":
            qs = qs.filter(folder__isnull=True)
        elif folder:
            qs = qs.filter(folder=_folder(request.user, folder))
        return Response([bookmark_json(b) for b in qs[:500]])

    @extend_schema(request=ResearchBookmarkSerializer, responses={201: None})
    def post(self, request):
        ser = ResearchBookmarkSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        target: dict = {}
        if d.get("judgment"):
            j = get_object_or_404(Judgment, public_id=d["judgment"])
            target["judgment"] = j
            if d.get("paragraph"):
                target["paragraph"] = get_object_or_404(JudgmentParagraph, judgment=j, number=d["paragraph"])
        elif d.get("act") and d.get("section"):
            target["section"] = get_object_or_404(Section, act__code=d["act"], number__iexact=d["section"])
        elif d.get("document"):
            target["document"] = get_object_or_404(Document, public_id=d["document"])
        else:
            raise ValidationError(
                {"detail": "Choose a judgment (and paragraph), an act section or a document."}
            )
        folder = _folder(request.user, d["folder"]) if d.get("folder") else None
        whole_judgment = "judgment" in target and "paragraph" not in target
        extra = {"paragraph__isnull": True} if whole_judgment else {}
        existing = Bookmark.objects.filter(owner=request.user, **target, **extra).first()
        if existing:
            existing.note = d.get("note", existing.note)
            existing.folder = folder or existing.folder
            existing.save()
            return Response(bookmark_json(existing), status=status.HTTP_200_OK)
        b = Bookmark.objects.create(owner=request.user, folder=folder, note=d.get("note", ""), **target)
        return Response(bookmark_json(b), status=status.HTTP_201_CREATED)


class BookmarkDetailView(APIView):
    permission_classes = [IsResearcher]

    def _get(self, request, public_id) -> Bookmark:
        return get_object_or_404(Bookmark, owner=request.user, public_id=public_id)

    @extend_schema(request=ResearchBookmarkSerializer, responses={200: None})
    def patch(self, request, public_id):
        b = self._get(request, public_id)
        ser = ResearchBookmarkSerializer(data=request.data, partial=True)
        ser.is_valid(raise_exception=True)
        if "note" in ser.validated_data:
            b.note = ser.validated_data["note"]
        if "folder" in ser.validated_data:
            fid = ser.validated_data["folder"]
            b.folder = _folder(request.user, fid) if fid else None
        b.save()
        return Response(bookmark_json(b))

    @extend_schema(responses={204: None})
    def delete(self, request, public_id):
        self._get(request, public_id).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class TopicFollowSerializer(serializers.Serializer):
    query = serializers.CharField(max_length=200, trim_whitespace=True)
    court_level = serializers.ChoiceField(choices=["", "supreme", "high"], required=False, default="")
    frequency = serializers.ChoiceField(choices=TopicFollow.Frequency.choices, default="weekly")
    email = serializers.BooleanField(default=True)


def follow_json(f: TopicFollow) -> dict:
    return {
        "public_id": str(f.public_id),
        "query": f.query,
        "court_level": f.court_level,
        "frequency": f.frequency,
        "email": f.email,
        "last_sent_at": f.last_sent_at.isoformat() if f.last_sent_at else None,
    }


MAX_FOLLOWS = 50


class FollowListView(APIView):
    permission_classes = [IsResearcher]

    @extend_schema(responses={200: None})
    def get(self, request):
        return Response([follow_json(f) for f in TopicFollow.objects.filter(owner=request.user)])

    @extend_schema(request=TopicFollowSerializer, responses={201: None})
    def post(self, request):
        ser = TopicFollowSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        if not search.terms(d["query"]):
            raise ValidationError({"query": ["Type a word or phrase to follow."]})
        if TopicFollow.objects.filter(owner=request.user).count() >= MAX_FOLLOWS:
            raise ValidationError({"detail": f"You can follow up to {MAX_FOLLOWS} topics."})
        f, created = TopicFollow.objects.get_or_create(
            owner=request.user,
            query=d["query"],
            court_level=d["court_level"],
            defaults={"frequency": d["frequency"], "email": d["email"]},
        )
        return Response(follow_json(f), status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)


class FollowDetailView(APIView):
    permission_classes = [IsResearcher]

    @extend_schema(request=TopicFollowSerializer, responses={200: None})
    def patch(self, request, public_id):
        f = get_object_or_404(TopicFollow, owner=request.user, public_id=public_id)
        ser = TopicFollowSerializer(data=request.data, partial=True)
        ser.is_valid(raise_exception=True)
        for k in ("frequency", "email"):
            if k in ser.validated_data:
                setattr(f, k, ser.validated_data[k])
        f.save()
        return Response(follow_json(f))

    @extend_schema(responses={204: None})
    def delete(self, request, public_id):
        get_object_or_404(TopicFollow, owner=request.user, public_id=public_id).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class AboutDataView(APIView):
    """What is in the library and where it came from (shown on the "About the data" page)."""

    permission_classes = [IsResearcher]

    @extend_schema(responses={200: None})
    def get(self, request):
        rows = []
        for s in Source.objects.all():
            judgments = Judgment.objects.filter(source=s).aggregate(n=Count("pk"), last=Max("added_at"))
            acts = Act.objects.filter(source=s).count()
            documents = Document.objects.filter(source=s).count()
            if judgments["n"] or acts or documents:
                rows.append({
                    **source_json(s), "judgments": judgments["n"], "acts": acts, "documents": documents,
                    "last_added": judgments["last"].isoformat() if judgments["last"] else None,
                })  # fmt: skip
        return Response({"sources": rows, "mappings": Section.objects.filter(maps_to__isnull=False).count()})


class IngestRunListView(APIView):
    permission_classes = [IsAuthenticated, IsPlatformAdmin]

    @extend_schema(responses={200: None})
    def get(self, request):
        runs = IngestRun.objects.select_related("source")[:50]
        return Response([
            {"public_id": str(r.public_id), "source": r.source.code, "kind": r.kind, "params": r.params,
             "status": r.status, "added": r.added, "updated": r.updated, "skipped": r.skipped,
             "failed": r.failed, "message": r.message, "created_at": r.created_at.isoformat(),
             "finished_at": r.finished_at.isoformat() if r.finished_at else None}
            for r in runs
        ])  # fmt: skip
