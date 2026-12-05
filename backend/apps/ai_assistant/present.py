"""Builds what the browser sees. Every cited source is fetched again from the database here, just
before display: a source that was deleted is shown as missing, one whose text changed is marked,
and case-file text is shown only while the viewer may still see that case."""

from __future__ import annotations

from apps.library.models import DocumentParagraph, JudgmentParagraph, Section

from . import retrieval
from .models import AnswerClaim, ResearchMessage, ResearchSession

PART_ORDER = ["facts", "missing", "issues", "sections", "judgments", "counter", "next"]


def _attribution(obj) -> dict:
    src = obj.source
    return {
        "name": src.name,
        "licence": obj.licence or src.licence,
        "attribution": src.attribution,
        "url": obj.source_url,
    }


class Resolver:
    """Looks sources up in bulk; case files only for a case the viewer can see."""

    def __init__(self, session: ResearchSession, viewer_can_see_case: bool):
        self.session = session
        self.case_ok = viewer_can_see_case
        self.cache: dict[tuple, dict] = {}

    def load(self, refs: list[tuple[str, int, int | None, str]]) -> None:
        want: dict[str, set[int]] = {"section": set(), "judgment": set(), "document": set(), "case": set()}
        for kind, pk, _, _ in refs:
            if pk:
                want[kind].add(pk)
        sections = Section.objects.select_related("act__source").in_bulk(want["section"])
        jparas = JudgmentParagraph.objects.select_related("judgment__source").in_bulk(want["judgment"])
        dparas = DocumentParagraph.objects.select_related("document__source").in_bulk(want["document"])
        versions = {}
        if want["case"] and self.case_ok and self.session.case_id:
            from apps.documents.models import DocumentVersion

            versions = (
                DocumentVersion.objects.select_related("document")
                .filter(document__case_id=self.session.case_id, document__chamber_id=self.session.chamber_id)
                .in_bulk(want["case"])
            )
        for kind, pk, chunk, digest in refs:
            self.cache[(kind, pk, chunk)] = self._one(
                kind, pk, chunk, digest, sections, jparas, dparas, versions
            )

    def _one(self, kind, pk, chunk, digest, sections, jparas, dparas, versions) -> dict:
        if kind == "section" and (s := sections.get(pk)):
            text = s.text
            out = {
                "kind": "section",
                "act": {"code": s.act.code, "short_title": s.act.short_title, "status": s.act.status},
                "number": s.number,
                "heading": s.heading,
                "text": text,
                "attribution": _attribution(s.act),
            }
        elif kind == "judgment" and (p := jparas.get(pk)):
            from apps.library.views import judgment_summary

            text = p.text
            out = {
                "kind": "judgment",
                "judgment": judgment_summary(p.judgment),
                "paragraph": p.number,
                "label": p.label,
                "page": p.page,
                "text": text,
                "attribution": _attribution(p.judgment),
            }
        elif kind == "document" and (p := dparas.get(pk)):
            text = p.text
            out = {
                "kind": "document",
                "document": {
                    "public_id": str(p.document.public_id),
                    "title": p.document.title,
                    "doc_type": p.document.doc_type,
                    "authority": p.document.authority,
                },
                "paragraph": p.number,
                "text": text,
                "attribution": _attribution(p.document),
            }
        elif kind == "case":
            if not self.case_ok:
                return {"kind": "case", "hidden": True}
            v = versions.get(pk)
            pieces = retrieval.chunks(v.text_content) if v else []
            if v is None or chunk is None or chunk >= len(pieces):
                return {"kind": "case", "missing": True}
            text = pieces[chunk]
            out = {
                "kind": "case",
                "document": {"public_id": str(v.document.public_id), "title": v.document.title},
                "version": v.number,
                "part": chunk + 1,
                "text": text,
            }
        else:
            return {"kind": kind, "missing": True}
        out["changed"] = bool(digest) and retrieval.text_hash(text) != digest
        return out

    def get(self, kind, pk, chunk) -> dict:
        return self.cache.get((kind, pk, chunk)) or {"kind": kind, "missing": True}


def _claim_ref(c: AnswerClaim) -> tuple[str, int, int | None] | None:
    if c.section_id:
        return ("section", c.section_id, None)
    if c.judgment_paragraph_id:
        return ("judgment", c.judgment_paragraph_id, None)
    if c.document_paragraph_id:
        return ("document", c.document_paragraph_id, None)
    if c.case_document_version_id:
        return ("case", c.case_document_version_id, c.case_chunk)
    return None


def message_json(msg: ResearchMessage, resolver: Resolver, user=None) -> dict:
    claims = list(msg.claims.all())
    sources = (msg.answer or {}).get("sources", [])
    refs = [(s["kind"], s["pk"], s.get("chunk"), s.get("hash", "")) for s in sources]
    for c in claims:
        r = _claim_ref(c)
        if r:
            refs.append((*r, c.source_hash))
    resolver.load(refs)
    parts: dict[str, list[dict]] = {p: [] for p in PART_ORDER}
    groups: dict[tuple[str, int], dict] = {}
    cited = set()
    for c in claims:
        if c.label == AnswerClaim.Label.REMOVED:
            continue  # never shown; counted in stats
        r = _claim_ref(c)
        group = groups.get((c.part, c.position))
        if group is None:
            group = {"text": c.text, "label": c.label, "sources": [], "part": c.part, "position": c.position}
            groups[(c.part, c.position)] = group
            parts.setdefault(c.part, []).append(group)
        if r:
            cited.add(r)
            src = resolver.get(*r)
            group["sources"].append(src)
            if src.get("missing"):
                group["label"] = "source_missing"
        elif c.label == AnswerClaim.Label.VERIFIED:  # its source was deleted from the library since
            group["label"] = "source_missing"
            group["sources"].append({"kind": "unknown", "missing": True})
    other = []
    for s in sources:
        r = (s["kind"], s["pk"], s.get("chunk"))
        if r not in cited:
            src = resolver.get(*r)
            if not src.get("missing") and not src.get("hidden"):
                other.append({**src, "title": s.get("title", "")})
    notes = [dict(n) for n in (msg.answer or {}).get("notes", [])]
    for n in notes:
        if n.get("code") == "old_code_period":  # cite the repeal-and-savings section it rests on
            for s in sources:
                sec = resolver.get("section", s["pk"], None) if s["kind"] == "section" else {}
                if sec.get("number") == "358" and sec.get("act", {}).get("code") == "bns":
                    n["source"] = sec
                    break
    stats = (msg.answer or {}).get("stats", {})
    return {
        "public_id": str(msg.public_id),
        "question": msg.question,
        "status": msg.status,
        "mode": msg.mode,
        "model": msg.model,
        "error": msg.error,
        "created_at": msg.created_at.isoformat(),
        "finished_at": msg.finished_at.isoformat() if msg.finished_at else None,
        "seconds": msg.seconds,
        "parts": parts,
        "other_sources": other,
        "notes": notes,
        "removed_count": stats.get("removed", 0),
        "my_feedback": [
            feedback_json(f) for f in msg.feedback.all() if user is not None and f.user_id == user.pk
        ],
    }


def feedback_json(f) -> dict:
    return {
        "public_id": str(f.public_id),
        "kind": f.kind,
        "part": f.part,
        "position": f.position,
        "missing_act": f.missing_act,
        "missing_section": f.missing_section,
        "note": f.note,
        "shared": f.shared,
    }


def session_summary(s: ResearchSession, user) -> dict:
    return {
        "public_id": str(s.public_id),
        "title": s.title,
        "case": {"public_id": str(s.case.public_id), "title": s.case.title} if s.case_id else None,
        "saved_to_case": s.saved_to_case_at is not None,
        "language": s.language,
        "mine": s.user_id == user.pk,
        "author": s.user.full_name,
        "created_at": s.created_at.isoformat(),
        "updated_at": s.updated_at.isoformat(),
    }


def session_json(s: ResearchSession, user, can_see_case: bool) -> dict:
    resolver = Resolver(s, can_see_case)
    return {
        **session_summary(s, user),
        "facts": s.facts,
        "court": s.court,
        "state": s.state,
        "incident_date": s.incident_date.isoformat() if s.incident_date else None,
        "case_documents": s.case_documents,
        "saved_to_case_at": s.saved_to_case_at.isoformat() if s.saved_to_case_at else None,
        "messages": [
            message_json(m, resolver, user) for m in s.messages.prefetch_related("claims", "feedback")
        ],
    }
