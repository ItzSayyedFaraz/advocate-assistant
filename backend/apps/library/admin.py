from django.contrib import admin

from .models import Act, IngestRun, Judgment, SectionMapping, Source


@admin.register(Source)
class SourceAdmin(admin.ModelAdmin):
    list_display = ("code", "name", "licence")


@admin.register(IngestRun)
class IngestRunAdmin(admin.ModelAdmin):
    list_display = ("created_at", "source", "kind", "status", "added", "updated", "skipped", "failed")
    list_filter = ("status", "kind", "source")
    readonly_fields = [f.name for f in IngestRun._meta.fields]


@admin.register(Judgment)
class JudgmentAdmin(admin.ModelAdmin):
    list_display = ("case_name", "court_name", "decision_date", "neutral_citation", "version", "added_at")
    list_filter = ("court_level", "text_status")
    search_fields = ("case_name", "neutral_citation", "cnr", "case_number")
    readonly_fields = (
        "source",
        "source_key",
        "source_url",
        "licence",
        "retrieved_at",
        "version",
        "content_hash",
    )
    exclude = ("search_text",)


@admin.register(Act)
class ActAdmin(admin.ModelAdmin):
    list_display = ("short_title", "code", "status", "text_as_on", "version", "retrieved_at")


@admin.register(SectionMapping)
class SectionMappingAdmin(admin.ModelAdmin):
    list_display = ("old_section", "new_section", "relation", "source_name")
    list_filter = ("relation",)
    raw_id_fields = ("old_section", "new_section")
