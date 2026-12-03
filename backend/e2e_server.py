"""Start a fresh Django server for Playwright: new SQLite DB, empty email folder, migrate, run.

The server runs in THIS process (no exec/subprocess), so when Playwright stops this
process the server stops too — also on Windows, where os.exec* would leave an orphan.
"""

import os
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
os.chdir(HERE)
sys.path.insert(0, str(HERE))
os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings.e2e"
port = sys.argv[1] if len(sys.argv) > 1 else "8001"

(HERE / "e2e.sqlite3").unlink(missing_ok=True)
for folder in (".e2e_emails", ".e2e_private_media"):
    shutil.rmtree(HERE / folder, ignore_errors=True)
(HERE / ".e2e_emails").mkdir()

from django.core.management import execute_from_command_line  # noqa: E402

execute_from_command_line(["manage.py", "migrate", "--noinput", "-v", "0"])

import e2e_library_seed  # noqa: E402 - needs Django set up by the command above

e2e_library_seed.seed()
execute_from_command_line(["manage.py", "runserver", f"127.0.0.1:{port}", "--noreload"])
