"""Built-in case types and stage lists (chamber = NULL). Chambers can make their own copies."""

from django.db import migrations

CASE_TYPES = [
    ("civil-suit", "Civil suit", "दिवाणी दावा", "civil", [
        ("Filing", "दाखल"), ("Notice / summons", "नोटीस / समन्स"), ("Written statement", "लेखी कैफियत"),
        ("Issues", "मुद्दे निश्चिती"), ("Evidence", "पुरावा"), ("Arguments", "युक्तिवाद"), ("Judgment", "निकाल"),
        ("Decree / execution", "हुकूमनामा / अंमलबजावणी")]),
    ("criminal-case", "Criminal case", "फौजदारी प्रकरण", "criminal", [
        ("FIR / complaint", "FIR / फिर्याद"), ("Investigation", "तपास"), ("Charge-sheet", "दोषारोपपत्र"),
        ("Charge", "दोषारोप निश्चिती"), ("Evidence", "पुरावा"), ("Arguments", "युक्तिवाद"), ("Judgment", "निकाल")]),
    ("bail", "Bail application", "जामीन अर्ज", "criminal", [
        ("Filing", "दाखल"), ("Say / reply", "म्हणणे"), ("Arguments", "युक्तिवाद"), ("Order", "आदेश")]),
    ("cheque-bounce", "Cheque bounce (NI Act s.138)", "धनादेश अनादर (NI कायदा कलम १३८)", "criminal", [
        ("Complaint filed", "फिर्याद दाखल"), ("Verification", "पडताळणी"), ("Process / summons", "प्रोसेस / समन्स"),
        ("Plea", "जबाब"), ("Evidence", "पुरावा"), ("Arguments", "युक्तिवाद"), ("Judgment", "निकाल")]),
    ("family", "Family / matrimonial", "कौटुंबिक / वैवाहिक", "family", [
        ("Filing", "दाखल"), ("Notice", "नोटीस"), ("Counselling / mediation", "समुपदेशन / मध्यस्थी"),
        ("Written statement", "लेखी कैफियत"), ("Evidence", "पुरावा"), ("Arguments", "युक्तिवाद"), ("Judgment", "निकाल")]),
    ("consumer", "Consumer complaint", "ग्राहक तक्रार", "consumer", [
        ("Filing", "दाखल"), ("Admission", "दाखल करून घेणे"), ("Notice", "नोटीस"), ("Reply", "उत्तर"),
        ("Evidence (affidavits)", "पुरावा (प्रतिज्ञापत्रे)"), ("Arguments", "युक्तिवाद"), ("Order", "आदेश")]),
    ("writ", "Writ petition", "रिट याचिका", "writ", [
        ("Filing", "दाखल"), ("Admission", "दाखल करून घेणे"), ("Reply / affidavit", "उत्तर / प्रतिज्ञापत्र"),
        ("Final hearing", "अंतिम सुनावणी"), ("Judgment", "निकाल")]),
    ("labour", "Labour / industrial dispute", "कामगार / औद्योगिक विवाद", "labour", [
        ("Filing", "दाखल"), ("Notice", "नोटीस"), ("Written statement", "लेखी कैफियत"), ("Evidence", "पुरावा"),
        ("Arguments", "युक्तिवाद"), ("Award / order", "निवाडा / आदेश")]),
    ("other", "Other", "इतर", "other", [
        ("Filing", "दाखल"), ("In progress", "सुरू"), ("Final order", "अंतिम आदेश")]),
]


def seed(apps, schema_editor):
    CaseType = apps.get_model("cases", "CaseType")
    Stage = apps.get_model("cases", "Stage")
    for code, en, mr, category, stages in CASE_TYPES:
        ct, _ = CaseType.objects.update_or_create(
            chamber=None, code=code, defaults={"name_en": en, "name_mr": mr, "category": category}
        )
        if not ct.stages.exists():
            Stage.objects.bulk_create(
                Stage(case_type=ct, order=i, name_en=s_en, name_mr=s_mr) for i, (s_en, s_mr) in enumerate(stages, 1)
            )


class Migration(migrations.Migration):
    dependencies = [("cases", "0003_initial")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
