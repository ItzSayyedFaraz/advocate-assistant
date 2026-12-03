"""PostgreSQL only: full-text GIN indexes and pgvector columns + HNSW indexes.

The expressions match what `SearchVector(field, config="simple")` produces, so the planner can
use the GIN index. Vector size comes from EMBEDDING_DIMS (changing it needs a new migration and
re-embedding). SQLite (laptop tests) uses the fallbacks in apps/library/search.py.
"""

from django.conf import settings
from django.db import migrations

TEXT_TABLES = {
    "library_judgmentparagraph": "text",
    "library_section": "text",
}


def forwards(apps, schema_editor):
    if schema_editor.connection.vendor != "postgresql":
        return
    dims = int(settings.EMBEDDING_DIMS)
    schema_editor.execute("CREATE EXTENSION IF NOT EXISTS vector")
    for table, column in TEXT_TABLES.items():
        schema_editor.execute(
            f"CREATE INDEX IF NOT EXISTS {table}_fts ON {table} "
            f"USING gin (to_tsvector('simple'::regconfig, COALESCE({column}, '')))"
        )
        schema_editor.execute(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS vec vector({dims})")
        schema_editor.execute(
            f"CREATE INDEX IF NOT EXISTS {table}_vec ON {table} USING hnsw (vec vector_cosine_ops)"
        )


def backwards(apps, schema_editor):
    if schema_editor.connection.vendor != "postgresql":
        return
    for table in TEXT_TABLES:
        schema_editor.execute(f"DROP INDEX IF EXISTS {table}_fts")
        schema_editor.execute(f"DROP INDEX IF EXISTS {table}_vec")
        schema_editor.execute(f"ALTER TABLE {table} DROP COLUMN IF EXISTS vec")


class Migration(migrations.Migration):
    dependencies = [("library", "0001_initial")]
    operations = [migrations.RunPython(forwards, backwards)]
