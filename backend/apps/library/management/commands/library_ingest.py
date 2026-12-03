"""Import public legal data into the research library (runs in the foreground).

Examples:
  manage.py library_ingest judgments --source sc --year 2023 --limit 500
  manage.py library_ingest judgments --source hc --year 2024 --court 27_1 --bench hcaurdb --limit 500
  manage.py library_ingest act --code bns                       # India Code URL known
  manage.py library_ingest act --code ipc --pdf A1860-45.pdf --url https://www.indiacode.nic.in/...
  manage.py library_ingest mapping --csv ipc_bns.csv --source-name "..." --source-url https://...
  manage.py library_ingest embed
"""

from __future__ import annotations

from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from apps.library import services, sources
from apps.library.models import IngestRun


class Command(BaseCommand):
    help = "Import judgments, bare acts or an old/new code mapping into the research library."

    def add_arguments(self, parser):
        sub = parser.add_subparsers(dest="what", required=True)
        j = sub.add_parser("judgments")
        j.add_argument("--source", choices=["sc", "hc"], required=True)
        j.add_argument("--year", type=int, required=True)
        j.add_argument("--court", default="27_1", help="High Court code, e.g. 27_1 = Bombay")
        j.add_argument("--bench", default="", help="High Court bench code, e.g. hcaurdb")
        j.add_argument("--limit", type=int, default=100)
        j.add_argument("--no-embed", action="store_true")
        a = sub.add_parser("act")
        a.add_argument("--code", choices=sorted(sources.ACTS), required=True)
        a.add_argument("--pdf", help="A PDF downloaded from India Code (when the site is slow).")
        a.add_argument("--url", help="The India Code page/PDF URL the file came from.")
        m = sub.add_parser("mapping")
        m.add_argument("--csv", required=True)
        m.add_argument("--source-name", required=True)
        m.add_argument("--source-url", default="")
        sub.add_parser("embed")

    def handle(self, *args, **o):
        what = o["what"]
        if what == "mapping":
            result = services.import_mapping(
                Path(o["csv"]).read_text(encoding="utf-8"), o["source_name"], o["source_url"]
            )
            self.stdout.write(f"added {result['added']}, updated {result['updated']}")
            for p in result["problems"]:
                self.stdout.write(f"  {p}")
            return
        if what == "embed":
            run = services.start_run(IngestRun.Kind.EMBEDDINGS, "manual", {})
        elif what == "judgments":
            if o["source"] == "hc" and not o["bench"]:
                raise CommandError("--bench is required for High Court imports.")
            params = {"year": o["year"], "limit": o["limit"], "embed": not o["no_embed"]}
            if o["source"] == "hc":
                params |= {"court": o["court"], "bench": o["bench"]}
            code = "sc-open-data" if o["source"] == "sc" else "hc-open-data"
            run = services.start_run(IngestRun.Kind.JUDGMENTS, code, params)
        else:
            info = sources.ACTS[o["code"]]
            url = o["url"] or info.get("url")
            if not url:
                raise CommandError("No confirmed India Code URL for this act yet: pass --pdf and --url.")
            params = {"code": o["code"], "url": url}
            if o["pdf"]:
                params["pdf_path"] = str(Path(o["pdf"]).resolve())
            run = services.start_run(IngestRun.Kind.ACT, "india-code", params)
        if run.status == IngestRun.Status.QUEUED:  # celery/thread runner: run here instead
            services.run_ingest(run.pk)
        run.refresh_from_db()
        self.stdout.write(
            f"{run.status}: added {run.added}, updated {run.updated}, skipped {run.skipped}, "
            f"failed {run.failed}. {run.message}"
        )
        if run.status == IngestRun.Status.FAILED:
            raise CommandError(run.message or "Import failed.")
