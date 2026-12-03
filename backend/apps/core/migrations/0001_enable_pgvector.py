"""Enable the pgvector extension on PostgreSQL (no-op on other databases)."""

from django.db import migrations


def enable_vector(apps, schema_editor):
    if schema_editor.connection.vendor == "postgresql":
        schema_editor.execute("CREATE EXTENSION IF NOT EXISTS vector")


class Migration(migrations.Migration):
    initial = True
    dependencies: list = []
    operations = [migrations.RunPython(enable_vector, migrations.RunPython.noop)]
