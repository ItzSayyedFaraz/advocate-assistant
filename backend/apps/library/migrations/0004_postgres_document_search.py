"""PostgreSQL only: full-text GIN index and pgvector column for uploaded-document paragraphs
(same as 0002 for judgments and sections)."""

from django.conf import settings
from django.db import migrations

TABLE = "library_documentparagraph"


def forwards(apps, schema_editor):
    if schema_editor.connection.vendor != "postgresql":
        return
    dims = int(settings.EMBEDDING_DIMS)
    schema_editor.execute(
        f"CREATE INDEX IF NOT EXISTS {TABLE}_fts ON {TABLE} "
        "USING gin (to_tsvector('simple'::regconfig, COALESCE(text, '')))"
    )
    schema_editor.execute(f"ALTER TABLE {TABLE} ADD COLUMN IF NOT EXISTS vec vector({dims})")
    schema_editor.execute(f"CREATE INDEX IF NOT EXISTS {TABLE}_vec ON {TABLE} USING hnsw (vec vector_cosine_ops)")


def backwards(apps, schema_editor):
    if schema_editor.connection.vendor != "postgresql":
        return
    schema_editor.execute(f"DROP INDEX IF EXISTS {TABLE}_fts")
    schema_editor.execute(f"DROP INDEX IF EXISTS {TABLE}_vec")
    schema_editor.execute(f"ALTER TABLE {TABLE} DROP COLUMN IF EXISTS vec")


class Migration(migrations.Migration):
    dependencies = [("library", "0003_document_documentparagraph_feed_librarysettings_and_more")]
    operations = [migrations.RunPython(forwards, backwards)]
