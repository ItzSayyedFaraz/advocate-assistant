"""Postgres only: forbid overlapping active appointments for one advocate (btree_gist exclusion).

SQLite (laptop tests) relies on the unique (advocate, start) constraint plus the service check.
"""

from django.db import migrations

ACTIVE = "('held', 'requested', 'proposed', 'accepted')"
TABLE = "appointments_appointment"


def forwards(apps, schema_editor):
    if schema_editor.connection.vendor != "postgresql":
        return
    schema_editor.execute("CREATE EXTENSION IF NOT EXISTS btree_gist")
    schema_editor.execute(
        f'ALTER TABLE {TABLE} ADD CONSTRAINT appointment_no_overlap EXCLUDE USING gist '
        f'(advocate_id WITH =, tstzrange("start", "end") WITH &&) WHERE (status IN {ACTIVE})'
    )


def backwards(apps, schema_editor):
    if schema_editor.connection.vendor != "postgresql":
        return
    schema_editor.execute(f"ALTER TABLE {TABLE} DROP CONSTRAINT IF EXISTS appointment_no_overlap")


class Migration(migrations.Migration):
    dependencies = [("appointments", "0001_initial")]
    operations = [migrations.RunPython(forwards, backwards)]
