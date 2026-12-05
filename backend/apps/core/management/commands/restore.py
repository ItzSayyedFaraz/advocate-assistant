"""Restore a backup: `python manage.py restore /backups/backup-20270101-021500 --yes` (D-138).

This REPLACES the database and the private files. Stop the web app and workers first, and make a
fresh backup of the current state if it might still be needed.
"""

from pathlib import Path

from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError

from apps.core import backup


class Command(BaseCommand):
    help = "Replace the database and private files with a backup (needs --yes)."

    def add_arguments(self, parser):
        parser.add_argument("folder")
        parser.add_argument("--yes", action="store_true", help="Confirm that current data will be replaced.")

    def handle(self, *args, **opts):
        if not opts["yes"]:
            raise CommandError("This replaces ALL current data. Run again with --yes to confirm.")
        try:
            m = backup.restore(Path(opts["folder"]))
        except backup.BackupError as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(
            self.style.SUCCESS(f"Restored backup made {m['created_at']} (app {m['app_version']}).")
        )
        self.stdout.write("Applying any newer migrations...")
        call_command("migrate", interactive=False, verbosity=1)
