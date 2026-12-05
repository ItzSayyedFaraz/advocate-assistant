"""Starting plans. Prices and limits are SAMPLES for test mode: the platform owner sets the real
ones in the admin console (Plans) before launch (docs/STATUS.md, D-128)."""

from decimal import Decimal

from django.db import migrations

PLANS = [
    # code, kind, order, names, descriptions, monthly, yearly, limits
    ("free", "base", 0, "Free", "विनामूल्य", "For trying the assistant alone.", "एकट्याने वापरून पाहण्यासाठी.",
     "0", "0", {"active_cases": 20, "juniors": 0, "storage_mb": 500, "ai_queries_month": 20, "ocr_pages_month": 50}),
    ("solo", "base", 1, "Solo", "सोलो", "One advocate with one junior.", "एक वकील आणि एक कनिष्ठ.",
     "499", "4990", {"active_cases": 200, "juniors": 1, "storage_mb": 5000, "ai_queries_month": 100, "ocr_pages_month": 300}),
    ("pro", "base", 2, "Pro", "प्रो", "A busy practice with a small team.", "लहान टीमसह व्यस्त प्रॅक्टिस.",
     "999", "9990", {"active_cases": None, "juniors": 3, "storage_mb": 20000, "ai_queries_month": 300, "ocr_pages_month": 1000}),
    ("chamber", "base", 3, "Chamber", "चेंबर", "A chamber with several juniors.", "अनेक कनिष्ठांसह चेंबर.",
     "2499", "24990", {"active_cases": None, "juniors": 15, "storage_mb": 100000, "ai_queries_month": 1000, "ocr_pages_month": 3000}),
    ("ai_addon", "addon", 10, "AI add-on", "AI जोड", "More AI questions and OCR pages each month.",
     "दर महिन्याला अधिक AI प्रश्न आणि OCR पाने.",
     "499", "4990", {"ai_queries_month": 500, "ocr_pages_month": 1000}),
]


def seed(apps, schema_editor):
    Plan = apps.get_model("subscriptions", "Plan")
    for code, kind, order, n_en, n_mr, d_en, d_mr, monthly, yearly, limits in PLANS:
        Plan.objects.update_or_create(
            code=code,
            defaults={
                "kind": kind, "sort_order": order, "name_en": n_en, "name_mr": n_mr,
                "description_en": d_en, "description_mr": d_mr, "price_monthly": Decimal(monthly),
                "price_yearly": Decimal(yearly), "gst_rate": Decimal("18.00"), "limits": limits,
            },
        )


class Migration(migrations.Migration):
    dependencies = [("subscriptions", "0001_initial")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
