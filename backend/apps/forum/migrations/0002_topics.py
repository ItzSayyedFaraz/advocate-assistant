"""Starter forum topics (English and Marathi names). Admins can add or switch off topics later."""

from django.db import migrations

TOPICS = [
    ("news", "Legal news & judgments", "कायदेविषयक बातम्या व निकाल"),
    ("criminal", "Criminal law", "फौजदारी कायदा"),
    ("civil", "Civil law", "दिवाणी कायदा"),
    ("family", "Family law", "कौटुंबिक कायदा"),
    ("property", "Property & land", "मालमत्ता व जमीन"),
    ("constitutional", "Constitutional law", "घटनात्मक कायदा"),
    ("consumer", "Consumer law", "ग्राहक संरक्षण कायदा"),
    ("labour", "Labour & service", "कामगार व सेवा"),
    ("tax", "Tax", "कर"),
    ("cyber", "Cyber & technology", "सायबर व तंत्रज्ञान"),
    ("practice", "Practice & procedure", "वकिली व कार्यपद्धती"),
    ("general", "General", "सामान्य"),
]


def add(apps, schema_editor):
    Topic = apps.get_model("forum", "Topic")
    for i, (slug, en, mr) in enumerate(TOPICS):
        Topic.objects.update_or_create(slug=slug, defaults={"name_en": en, "name_mr": mr, "order": i})


def remove(apps, schema_editor):
    apps.get_model("forum", "Topic").objects.filter(slug__in=[t[0] for t in TOPICS]).delete()


class Migration(migrations.Migration):
    dependencies = [("forum", "0001_initial")]
    operations = [migrations.RunPython(add, remove)]
