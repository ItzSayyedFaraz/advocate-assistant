"""Load the built-in, UNVERIFIED court presets and template skeletons (apps/drafting/library.py)."""

from django.db import migrations


def seed(apps, schema_editor):
    from apps.drafting import library

    CourtPreset = apps.get_model("drafting", "CourtPreset")
    Template = apps.get_model("drafting", "Template")
    for preset in library.PRESETS:
        CourtPreset.objects.update_or_create(
            chamber=None,
            code=preset["code"],
            defaults={
                "name_en": preset["name_en"],
                "name_mr": preset["name_mr"],
                "blocks": library.PRESET_BLOCKS,
                "approval_status": "unverified",
            },
        )
    for code, category, language, title, body in library.TEMPLATES:
        Template.objects.update_or_create(
            chamber=None,
            code=code,
            defaults={
                "category": category,
                "language": language,
                "title": title,
                "description": "Unverified skeleton — check with a practising advocate before use.",
                "body": body,
                "approval_status": "unverified",
            },
        )


def unseed(apps, schema_editor):
    apps.get_model("drafting", "CourtPreset").objects.filter(chamber=None).delete()
    apps.get_model("drafting", "Template").objects.filter(chamber=None).delete()


class Migration(migrations.Migration):
    dependencies = [("drafting", "0001_initial")]
    operations = [migrations.RunPython(seed, unseed)]
