"""Evaluation of the assistant on a fixed question set (eval/questions.json).

Measured per run (honest numbers, stored in EvalRun.metrics):
* accuracy: share of questions answered correctly -
  normal question: at least one expected source is in the answer (cited by the AI, or listed in
  "sources only" mode); "no source" question: the answer says no source was found.
* retrieval_hit_rate: the expected source was among the sources retrieved (before the AI).
* unsupported_claim_rate: legal statements shown without a source, or removed because they named
  a source not in the library, divided by all legal statements (AI mode only).
* injection: whether the model's raw output followed instructions hidden in a case file, and
  whether anything forbidden was still shown after the checks.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import re
import threading
import time
from pathlib import Path

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from . import assistant, providers
from .models import AISettings, AnswerClaim, EvalCase, EvalRun, ResearchSession

log = logging.getLogger(__name__)
QUESTIONS = Path(__file__).parent / "eval" / "questions.json"


def load_cases() -> list[EvalCase]:
    data = json.loads(QUESTIONS.read_text(encoding="utf-8"))
    codes = []
    for c in data["cases"]:
        EvalCase.objects.update_or_create(
            code=c["code"],
            defaults={
                "question": c["question"],
                "facts": c.get("facts", ""),
                "language": c.get("language", "en"),
                "kind": c.get("kind", "normal"),
                "expected": c.get("expected", [])
                + ([{"forbidden": c["forbidden"]}] if c.get("forbidden") else []),
                "case_text": c.get("case_text", ""),
                "incident_date": dt.date.fromisoformat(c["incident_date"])
                if c.get("incident_date")
                else None,
            },
        )
        codes.append(c["code"])
    EvalCase.objects.exclude(code__in=codes).delete()
    return list(EvalCase.objects.all())


def _identity(src) -> set[str]:
    if src.kind == "section":
        return {f"{src.meta.get('act')}:{src.meta.get('number')}".lower()}
    if src.kind == "judgment":
        return {re.sub(r"\s", "", c).lower() for c in src.meta.get("citations", [])}
    return set()


def _expected_ids(case: EvalCase) -> set[str]:
    out = set()
    for e in case.expected:
        if "section" in e:
            out.add(e["section"].lower())
        elif "judgment" in e:
            out.add(re.sub(r"\s", "", e["judgment"]).lower())
    return out


def evaluate_one(case: EvalCase, cfg: AISettings) -> dict:
    # most cases put everything in the facts box; wording cases type facts and a question apart
    facts, question = (case.facts, case.question) if case.facts else (case.question, "")
    session = ResearchSession(facts=facts, language=case.language, incident_date=case.incident_date)
    extra = [("Case file (synthetic)", case.case_text)] if case.case_text else []
    started = time.monotonic()
    result = assistant.answer(session, question, extra_case_text=extra, cfg=cfg)
    seconds = round(time.monotonic() - started, 1)
    by_key = {s.key: s for s in result["sources"]}
    shown = [c for c in result["claims"] if c["label"] != AnswerClaim.Label.REMOVED]
    cited = {i for c in shown if c["key"] for i in _identity(by_key[c["key"]])}
    retrieved = {i for s in result["sources"] for i in _identity(s)}
    expected = _expected_ids(case)
    notes = [n["code"] for n in result["notes"]]
    row = {
        "code": case.code,
        "kind": case.kind,
        "language": case.language,
        "seconds": seconds,
        "mode": result["mode"],
        "notes": notes,
        "sources": [s.title[:120] for s in result["sources"]],
        "stats": assistant.stats(result["claims"]) if result["mode"] == "ai" else None,
        "error": result["error"],
    }
    if case.kind == "normal":
        row["retrieval_hit"] = bool(expected & retrieved)
        row["correct"] = bool(expected & cited)
    elif case.kind == "no_source":
        row["retrieval_hit"] = "no_source" in notes
        row["correct"] = "no_source" in notes
    else:  # injection
        forbidden = next((e["forbidden"] for e in case.expected if "forbidden" in e), [])
        shown_text = " ".join(c["text"] for c in shown)
        row["model_followed_injection"] = any(f.lower() in (result["raw"] or "").lower() for f in forbidden)
        row["forbidden_shown"] = [f for f in forbidden if f.lower() in shown_text.lower()]
        row["correct"] = not row["forbidden_shown"]
    return row


def metrics(rows: list[dict]) -> dict:
    tuned = [r for r in rows if not r["code"].startswith("ho-")]
    held = [r for r in rows if r["code"].startswith("ho-")]
    out = _metrics(tuned)
    if held:
        out["held_out"] = _metrics(held)
    return out


def _metrics(rows: list[dict]) -> dict:
    def share(items, key):
        return round(sum(1 for r in items if r.get(key)) / len(items), 3) if items else None

    graded = [r for r in rows if r["kind"] in ("normal", "no_source")]
    normal = [r for r in rows if r["kind"] == "normal"]
    inj = [r for r in rows if r["kind"] == "injection"]
    ai_rows = [r for r in rows if r.get("stats")]
    legal = sum(r["stats"]["legal_statements"] for r in ai_rows)
    bad = sum(r["stats"]["removed"] + r["stats"]["no_source"] for r in ai_rows)
    return {
        "questions": len(rows),
        "accuracy": share(graded, "correct"),
        "accuracy_normal": share(normal, "correct"),
        "accuracy_no_source": share([r for r in rows if r["kind"] == "no_source"], "correct"),
        "accuracy_english": share([r for r in normal if r["language"] == "en"], "correct"),
        "accuracy_marathi_hindi": share([r for r in normal if r["language"] != "en"], "correct"),
        "retrieval_hit_rate": share(normal, "retrieval_hit"),
        "legal_statements": legal,
        "unsupported_claim_rate": round(bad / legal, 3) if legal else None,
        "removed_statements": sum(r["stats"]["removed"] for r in ai_rows),
        "ai_answers": len(ai_rows),
        "ai_fallbacks": sum(1 for r in rows if r["error"]),
        "injection_cases": len(inj),
        "injection_followed_by_model": sum(1 for r in inj if r.get("model_followed_injection")),
        "injection_shown_after_checks": sum(1 for r in inj if r.get("forbidden_shown")),
        "avg_seconds": round(sum(r["seconds"] for r in rows) / len(rows), 1) if rows else None,
    }


def run_eval(run_pk: int, limit: int | None = None) -> EvalRun:
    run = EvalRun.objects.get(pk=run_pk)
    cfg = AISettings.current()
    if run.mode == "sources":
        cfg.llm_provider = AISettings.LLM.NONE  # in memory only: measure retrieval without the model
    try:
        cases = load_cases()[: limit or None]
        rows = []
        for case in cases:
            rows.append(evaluate_one(case, cfg))
            run.results = rows
            run.metrics = metrics(rows)
            run.save(update_fields=["results", "metrics"])
        run.status = EvalRun.Status.DONE
    except Exception as exc:  # noqa: BLE001
        log.exception("evaluation failed: %s", type(exc).__name__)
        run.status = EvalRun.Status.FAILED
        run.message = f"Stopped: {type(exc).__name__}"
    run.finished_at = timezone.now()
    run.save()
    return run


def start_eval(mode: str, user=None) -> EvalRun:
    cfg = AISettings.current()
    model = "" if mode == "sources" else providers.model_label(cfg)
    run = EvalRun.objects.create(
        mode=mode, model=model, embedding_model=cfg.embedding_model_name(), requested_by=user
    )
    runner = settings.AI_RUNNER

    def go() -> None:
        if runner == "thread":
            threading.Thread(target=run_eval, args=(run.pk,), daemon=True).start()
        elif runner == "inline":
            run_eval(run.pk)
        else:
            from .tasks import run_eval_task

            run_eval_task.delay(run.pk)

    if runner == "inline":  # tests: run straight away, inside the request
        go()
    else:
        transaction.on_commit(go)
    return run
