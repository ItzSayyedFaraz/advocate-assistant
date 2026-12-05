"""Make a backup: `python manage.py backup --dir /backups --keep 14` (D-138).

Also: `--verify <folder>` checks a backup's checksums; `--new-key` prints a fresh encryption key.
"""

from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from apps.core import backup


class Command(BaseCommand):
    help = "Back up the database and private files (encrypted when BACKUP_ENCRYPTION_KEY is set)."

    def add_arguments(self, parser):
        parser.add_argument("--dir", default="backups", help="Folder that holds the backups.")
        parser.add_argument(
            "--keep", type=int, default=14, help="How many backups to keep (older ones are removed)."
        )
        parser.add_argument("--verify", metavar="FOLDER", help="Only check an existing backup's checksums.")
        parser.add_argument(
            "--new-key", action="store_true", help="Print a new random encryption key and stop."
        )

    def handle(self, *args, **opts):
        if opts["new_key"]:
            self.stdout.write(backup.new_key())
            return
        try:
            if opts["verify"]:
                m = backup.verify(Path(opts["verify"]))
                self.stdout.write(self.style.SUCCESS(f"OK: {len(m['files'])} files, made {m['created_at']}"))
                return
            folder = backup.create(Path(opts["dir"]))
            m = backup.verify(folder)
            removed = backup.prune(Path(opts["dir"]), opts["keep"])
        except backup.BackupError as exc:
            raise CommandError(str(exc)) from exc
        note = "" if m["encrypted"] else " (NOT encrypted: set BACKUP_ENCRYPTION_KEY)"
        self.stdout.write(self.style.SUCCESS(f"Backup made: {folder}{note}; removed {len(removed)} old"))
