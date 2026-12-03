"""Seed practice areas and courts (Maharashtra first). Editable later via admin.

Court names are generic official-style names; they are reference data, not claims
about any specific court's procedure. Verify/extend before public launch (DECISIONS D-027).
"""

from django.db import migrations

PRACTICE_AREAS = [
    ("civil", "Civil", "दिवाणी"),
    ("criminal", "Criminal", "फौजदारी"),
    ("family", "Family / matrimonial", "कौटुंबिक / वैवाहिक"),
    ("property", "Property", "मालमत्ता"),
    ("consumer", "Consumer", "ग्राहक"),
    ("labour", "Labour & employment", "कामगार व रोजगार"),
    ("cheque-bounce", "Cheque bounce (NI Act)", "धनादेश अनादर (NI कायदा)"),
    ("motor-accident", "Motor accident claims", "मोटार अपघात दावे"),
    ("revenue", "Revenue / land records", "महसूल / जमीन अभिलेख"),
    ("service", "Service matters", "सेवाविषयक प्रकरणे"),
    ("constitutional", "Constitutional / writ", "घटनात्मक / रिट"),
    ("cooperative", "Co-operative societies", "सहकारी संस्था"),
    ("banking", "Banking & recovery", "बँकिंग व वसुली"),
    ("tax", "Tax", "कर"),
    ("corporate", "Corporate & commercial", "कंपनी व व्यापारी"),
    ("arbitration", "Arbitration", "लवाद"),
    ("cyber", "Cyber law", "सायबर कायदा"),
    ("intellectual-property", "Intellectual property", "बौद्धिक संपदा"),
    ("other", "Other", "इतर"),
]

DISTRICTS = [
    ("thane", "Thane", "ठाणे"), ("palghar", "Palghar", "पालघर"), ("raigad", "Raigad", "रायगड"),
    ("ratnagiri", "Ratnagiri", "रत्नागिरी"), ("sindhudurg", "Sindhudurg", "सिंधुदुर्ग"),
    ("pune", "Pune", "पुणे"), ("satara", "Satara", "सातारा"), ("sangli", "Sangli", "सांगली"),
    ("kolhapur", "Kolhapur", "कोल्हापूर"), ("solapur", "Solapur", "सोलापूर"), ("nashik", "Nashik", "नाशिक"),
    ("ahilyanagar", "Ahilyanagar", "अहिल्यानगर"), ("dhule", "Dhule", "धुळे"),
    ("nandurbar", "Nandurbar", "नंदुरबार"), ("jalgaon", "Jalgaon", "जळगाव"),
    ("chhatrapati-sambhajinagar", "Chhatrapati Sambhajinagar", "छत्रपती संभाजीनगर"),
    ("jalna", "Jalna", "जालना"), ("beed", "Beed", "बीड"), ("dharashiv", "Dharashiv", "धाराशिव"),
    ("latur", "Latur", "लातूर"), ("nanded", "Nanded", "नांदेड"), ("parbhani", "Parbhani", "परभणी"),
    ("hingoli", "Hingoli", "हिंगोली"), ("amravati", "Amravati", "अमरावती"), ("akola", "Akola", "अकोला"),
    ("washim", "Washim", "वाशिम"), ("buldhana", "Buldhana", "बुलढाणा"), ("yavatmal", "Yavatmal", "यवतमाळ"),
    ("nagpur", "Nagpur", "नागपूर"), ("wardha", "Wardha", "वर्धा"), ("bhandara", "Bhandara", "भंडारा"),
    ("gondia", "Gondia", "गोंदिया"), ("chandrapur", "Chandrapur", "चंद्रपूर"),
    ("gadchiroli", "Gadchiroli", "गडचिरोली"),
]

MH = "Maharashtra"


def courts():
    yield ("supreme-court", "Supreme Court of India", "भारताचे सर्वोच्च न्यायालय", "supreme", "", "")
    yield ("bombay-hc", "Bombay High Court (Mumbai)", "मुंबई उच्च न्यायालय (मुंबई)", "high", MH, "Mumbai")
    yield ("bombay-hc-nagpur", "Bombay High Court – Nagpur Bench", "मुंबई उच्च न्यायालय – नागपूर खंडपीठ",
           "high", MH, "Nagpur")
    yield ("bombay-hc-aurangabad", "Bombay High Court – Aurangabad Bench",
           "मुंबई उच्च न्यायालय – औरंगाबाद खंडपीठ", "high", MH, "Chhatrapati Sambhajinagar")
    yield ("bombay-hc-goa", "Bombay High Court – Goa Bench", "मुंबई उच्च न्यायालय – गोवा खंडपीठ", "high", "Goa", "")
    yield ("mumbai-city-civil-sessions", "City Civil and Sessions Court, Greater Mumbai",
           "शहर दिवाणी व सत्र न्यायालय, बृहन्मुंबई", "district", MH, "Mumbai")
    for code, en, mr in DISTRICTS:
        yield (f"district-{code}", f"District and Sessions Court, {en}", f"जिल्हा व सत्र न्यायालय, {mr}",
               "district", MH, en)


def seed(apps, schema_editor):
    PracticeArea = apps.get_model("core", "PracticeArea")
    Court = apps.get_model("core", "Court")
    for i, (code, en, mr) in enumerate(PRACTICE_AREAS):
        PracticeArea.objects.update_or_create(code=code, defaults={"name_en": en, "name_mr": mr, "sort_order": i})
    for code, en, mr, level, state, district in courts():
        Court.objects.update_or_create(
            code=code, defaults={"name_en": en, "name_mr": mr, "level": level, "state": state, "district": district}
        )


class Migration(migrations.Migration):
    dependencies = [("core", "0002_reference_data")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
