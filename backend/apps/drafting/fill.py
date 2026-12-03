"""'Fill from case': replace {{placeholders}} in a template with real case data.

Only stored data is used. A placeholder with no value is left visible as {{name}} and
reported, so nothing is ever invented (A1).
"""

from __future__ import annotations

import copy
import re

from django.utils import timezone

from apps.core.formatting import format_date

PLACEHOLDER = re.compile(r"\{\{\s*([a-z_]+)\s*\}\}")

# name -> (English label, Marathi label); shown in the template help.
PLACEHOLDERS: dict[str, tuple[str, str]] = {
    "case_title": ("Case title", "प्रकरणाचे नाव"),
    "case_number": ("Court case number", "न्यायालयीन प्रकरण क्रमांक"),
    "cnr": ("CNR number", "सीएनआर क्रमांक"),
    "court": ("Court", "न्यायालय"),
    "case_type": ("Case type", "प्रकरणाचा प्रकार"),
    "client_name": ("Client (first)", "पक्षकार (पहिले)"),
    "client_names": ("All clients", "सर्व पक्षकार"),
    "client_address": ("Client address (first client)", "पक्षकाराचा पत्ता"),
    "opposite_party": ("Opposite party", "विरुद्ध पक्ष"),
    "opposite_advocate": ("Opposite advocate", "विरुद्ध पक्षाचे वकील"),
    "advocate_name": ("Advocate name", "वकिलांचे नाव"),
    "enrolment_number": ("Enrolment number", "सनद क्रमांक"),
    "advocate_address": ("Advocate office address", "वकिलांच्या कार्यालयाचा पत्ता"),
    "advocate_phone": ("Advocate phone", "वकिलांचा फोन"),
    "chamber_name": ("Chamber name", "कार्यालयाचे नाव"),
    "filing_date": ("Filing date", "दाखल दिनांक"),
    "next_hearing_date": ("Next hearing date", "पुढील सुनावणी दिनांक"),
    "today": ("Today's date", "आजचा दिनांक"),
}


def case_values(case, user, language: str) -> dict[str, str]:
    """Values for one case, in the draft's language where we have both."""
    mr = language == "mr"
    clients = [cc.client for cc in case.caseclient_set.select_related("client").order_by("id")]
    profile = getattr(user, "advocate_profile", None)
    court = case.court
    values = {
        "case_title": case.title,
        "case_number": case.court_case_number,
        "cnr": case.cnr,
        "court": ((court.name_mr if mr else court.name_en) if court else case.court_other),
        "case_type": (case.case_type.name_mr if mr else case.case_type.name_en) if case.case_type_id else "",
        "client_name": clients[0].name if clients else "",
        "client_names": ", ".join(c.name for c in clients),
        "client_address": ", ".join(x for x in [clients[0].address, clients[0].city] if x) if clients else "",
        "opposite_party": case.opposite_party,
        "opposite_advocate": case.opposite_advocate,
        "advocate_name": user.full_name,
        "enrolment_number": profile.enrolment_number if profile else "",
        "advocate_address": ", ".join(x for x in [profile.office_address, profile.city] if x)
        if profile
        else "",
        "advocate_phone": profile.contact_phone if profile else "",
        "chamber_name": case.chamber.name,
        "filing_date": format_date(case.filing_date) if case.filing_date else "",
        "next_hearing_date": format_date(case.next_hearing_date) if case.next_hearing_date else "",
        "today": format_date(timezone.localdate()),
    }
    return {k: (v or "").strip() for k, v in values.items()}


def fill_text(text: str, values: dict[str, str], missing: set[str]) -> str:
    def sub(m: re.Match) -> str:
        name = m.group(1)
        value = values.get(name, "")
        if not value:
            missing.add(name)
            return m.group(0)
        return value

    return PLACEHOLDER.sub(sub, text)


def fill_doc(doc: dict, values: dict[str, str]) -> tuple[dict, list[str]]:
    """Return a filled copy of a rich-text document and the placeholders left unfilled."""
    missing: set[str] = set()
    out = copy.deepcopy(doc)

    def walk(node):
        if isinstance(node, dict):
            if node.get("type") == "text" and isinstance(node.get("text"), str):
                node["text"] = fill_text(node["text"], values, missing)
            for child in node.get("content") or []:
                walk(child)

    walk(out)
    return out, sorted(missing)
