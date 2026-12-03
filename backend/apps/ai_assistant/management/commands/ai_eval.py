"""Run the assistant evaluation set and print the measured numbers.

python manage.py ai_eval --mode sources      # retrieval only (fast)
python manage.py ai_eval --mode ai           # with the AI chat model chosen in AI settings
"""

import json

from django.core.management.base import BaseCommand, CommandError

from apps.ai_assistant.evaluation import run_eval
from apps.ai_assistant.models import AISettings, EvalRun


class Command(BaseCommand):
    help = "Evaluate the AI assistant on eval/questions.json and store an EvalRun."

    def add_arguments(self, parser):
        parser.add_argument("--mode", choices=["sources", "ai"], default="sources")
        parser.add_argument("--limit", type=int, default=None)
        parser.add_argument("--only", default="", help="Comma-separated case codes (debugging).")

    def handle(self, *args, mode, limit, only, **opts):
        cfg = AISettings.current()
        if mode == "ai" and cfg.llm_provider == AISettings.LLM.NONE:
            raise CommandError("Switch on an AI chat model in AI settings first.")
        chat_model = cfg.ollama_chat_model if cfg.llm_provider == "ollama" else cfg.sarvam_model
        model = "" if mode == "sources" else f"{cfg.llm_provider}:{chat_model}"
        run = EvalRun.objects.create(mode=mode, model=model, embedding_model=cfg.embedding_model_name())
        if only:
            from apps.ai_assistant import evaluation

            evaluation.load_cases()
            original = evaluation.load_cases
            codes = set(only.split(","))
            evaluation.load_cases = lambda: [c for c in original() if c.code in codes]
        run = run_eval(run.pk, limit)
        for r in run.results:
            mark = "ok " if r.get("correct") else "MISS"
            notes = ", ".join(r["notes"])
            self.stdout.write(
                f"{mark} {r['code']:<42} {r['seconds']:>6}s {r['mode']:<7} {notes} {r.get('stats') or ''}"
            )
        self.stdout.write(json.dumps(run.metrics, indent=1))
