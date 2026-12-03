"""Client message templates (English/Marathi) and click-to-send links.

Click-to-send costs nothing: the link opens WhatsApp or the SMS app on the advocate's
own phone with the text filled in; the advocate presses send.
"""

import re
from decimal import Decimal
from urllib.parse import quote

from apps.core.formatting import format_date, format_inr

from .models import MessageTemplate, TemplateKind

DEFAULTS: dict[str, dict[str, str]] = {
    TemplateKind.HEARING_DATE: {
        "en": "Dear {client}, your case {case_title}{case_number} is listed before {court} on {date}{purpose}. "
        "Please contact us if you have any questions. – {advocate}, {chamber}",
        "mr": "नमस्कार {client}, आपले प्रकरण {case_title}{case_number} {court} येथे दिनांक {date} रोजी "
        "{purpose}नेमलेले आहे. काही शंका असल्यास संपर्क साधावा. – {advocate}, {chamber}",
    },
    TemplateKind.PAYMENT_DUE: {
        "en": "Dear {client}, as per our records {amount} is outstanding towards professional fees{case_title_part}. "
        "Kindly pay at your convenience. – {advocate}, {chamber}",
        "mr": "नमस्कार {client}, आमच्या नोंदीनुसार {case_title_part}व्यावसायिक फीपोटी {amount} रक्कम बाकी आहे. "
        "सोयीनुसार भरणा करावा. – {advocate}, {chamber}",
    },
}

PLACEHOLDERS = {
    TemplateKind.HEARING_DATE: [
        "client",
        "case_title",
        "case_number",
        "court",
        "date",
        "purpose",
        "advocate",
        "chamber",
    ],
    TemplateKind.PAYMENT_DUE: ["client", "amount", "case_title_part", "advocate", "chamber"],
}


class SafeDict(dict):
    def __missing__(self, key):
        return ""


def template_body(chamber, kind: str, language: str) -> str:
    custom = MessageTemplate.objects.filter(chamber=chamber, kind=kind, language=language).first()
    return custom.body if custom else DEFAULTS[kind].get(language, DEFAULTS[kind]["en"])


def render(body: str, **context: str) -> str:
    return body.format_map(SafeDict(context)).strip()


def hearing_context(hearing, client, language: str, advocate_name: str) -> dict[str, str]:
    case = hearing.case
    court = case.court
    court_name = (court.name_mr if language == "mr" else court.name_en) if court else case.court_other
    purpose = hearing.purpose
    return {
        "client": client.name,
        "case_title": case.title,
        "case_number": f" ({case.court_case_number})" if case.court_case_number else "",
        "court": court_name or "",
        "date": format_date(hearing.hearing_date),
        "purpose": (f" for {purpose}" if language == "en" else f"{purpose} साठी ") if purpose else "",
        "advocate": advocate_name,
        "chamber": case.chamber.name,
    }


def payment_context(client, amount: Decimal, case, language: str, advocate_name: str) -> dict[str, str]:
    title_part = ""
    if case is not None:
        title_part = f" for {case.title}" if language == "en" else f"{case.title} प्रकरणाच्या "
    return {
        "client": client.name,
        "amount": format_inr(amount),
        "case_title_part": title_part,
        "advocate": advocate_name,
        "chamber": client.chamber.name,
    }


def normalise_indian_phone(raw: str) -> str | None:
    """Return digits with country code (e.g. 919876543210) or None if it does not look valid."""
    digits = re.sub(r"\D", "", raw or "")
    if len(digits) == 10 and digits[0] in "6789":
        digits = "91" + digits
    elif len(digits) == 11 and digits.startswith("0"):
        digits = "91" + digits[1:]
    if len(digits) < 11 or len(digits) > 15:
        return None
    return digits


def whatsapp_link(phone_digits: str, text: str) -> str:
    return f"https://wa.me/{phone_digits}?text={quote(text)}"


def sms_link(phone_digits: str, text: str) -> str:
    return f"sms:+{phone_digits}?body={quote(text)}"
