"""Email adapter.

Local: Django SMTP backend → Mailpit (Docker) or file/console backend.
Later: swap EMAIL_BACKEND for a provider backend (Brevo/SES/Zepto); callers do not change.
Messages are plain text in the recipient's preferred language (en/mr; falls back to en).
"""

import string
from dataclasses import dataclass

from django.conf import settings
from django.core.mail import send_mail


@dataclass(frozen=True)
class Message:
    subject: str
    body: str


# {template: {language: (subject, body)}} — body uses str.format placeholders.
TEMPLATES: dict[str, dict[str, tuple[str, str]]] = {
    "verify_email": {
        "en": (
            "Verify your email — Advocate Assistant",
            "Hello {name},\n\nPlease confirm your email address by opening this link:\n{link}\n\n"
            "The link is valid for 3 days. If you did not create an account, ignore this email.",
        ),
        "mr": (
            "आपला ईमेल पडताळा — ॲडव्होकेट असिस्टंट",
            "नमस्कार {name},\n\nकृपया ही लिंक उघडून आपला ईमेल पत्ता निश्चित करा:\n{link}\n\n"
            "ही लिंक ३ दिवस वैध आहे. आपण खाते तयार केले नसल्यास हा ईमेल दुर्लक्षित करा.",
        ),
    },
    "password_reset": {
        "en": (
            "Reset your password — Advocate Assistant",
            "Hello {name},\n\nOpen this link to choose a new password:\n{link}\n\n"
            "The link is valid for 1 hour. If you did not ask for this, ignore this email.",
        ),
        "mr": (
            "पासवर्ड बदला — ॲडव्होकेट असिस्टंट",
            "नमस्कार {name},\n\nनवीन पासवर्ड निवडण्यासाठी ही लिंक उघडा:\n{link}\n\n"
            "ही लिंक १ तास वैध आहे. आपण ही विनंती केली नसल्यास हा ईमेल दुर्लक्षित करा.",
        ),
    },
    "chamber_invite": {
        "en": (
            "Invitation to join {chamber} — Advocate Assistant",
            'Hello,\n\n{inviter} has invited you to join the chamber "{chamber}" as {role}.\n'
            "Open this link to accept:\n{link}\n\nThe invitation is valid for 7 days.",
        ),
        "mr": (
            "{chamber} मध्ये सामील होण्याचे निमंत्रण — ॲडव्होकेट असिस्टंट",
            'नमस्कार,\n\n{inviter} यांनी आपल्याला "{chamber}" चेंबरमध्ये {role} म्हणून सामील होण्यासाठी '
            "निमंत्रित केले आहे.\nस्वीकारण्यासाठी ही लिंक उघडा:\n{link}\n\nहे निमंत्रण ७ दिवस वैध आहे.",
        ),
    },
    "account_deletion": {
        "en": (
            "Your account will be deleted on {date} — Advocate Assistant",
            "Hello {name},\n\nYou asked us to delete your account. It is now locked and will be erased "
            "on {date}.\n"
            "If you are a senior advocate, your chamber's records will be erased then too.\n\n"
            'Changed your mind? Log in before {date} and choose "Cancel deletion":\n{link}\n\n'
            "If you did not ask for this, log in now, cancel, and change your password.",
        ),
        "mr": (
            "आपले खाते {date} रोजी हटवले जाईल — ॲडव्होकेट असिस्टंट",
            "नमस्कार {name},\n\nआपण आपले खाते हटवण्याची विनंती केली आहे. ते आता बंद केले आहे आणि {date} रोजी "
            "पूर्णपणे हटवले जाईल.\nआपण वरिष्ठ वकील असल्यास, आपल्या चेंबरच्या नोंदीही तेव्हा हटवल्या जातील.\n\n"
            'विचार बदलला? {date} पूर्वी लॉग इन करा आणि "हटवणे रद्द करा" निवडा:\n{link}\n\n'
            "ही विनंती आपण केली नसल्यास, लगेच लॉग इन करून रद्द करा आणि पासवर्ड बदला.",
        ),
    },
}


def placeholders(template: str) -> set[str]:
    """The {names} the built-in text of a template uses (the only ones an override may use)."""
    names: set[str] = set()
    for subject, body in TEMPLATES[template].values():
        for text in (subject, body):
            names |= {f for _, f, _, _ in string.Formatter().parse(text) if f}
    return names


def check_override(template: str, subject: str, body: str) -> list[str]:
    """Problems with an admin's wording, or []. Only plain {name} placeholders of this template are
    allowed - no attribute or index access, no format specs (blocks format-string tricks)."""
    allowed, problems = placeholders(template), []
    for text in (subject, body):
        try:
            parts = list(string.Formatter().parse(text))
        except ValueError:
            return ["Unmatched { or } - write {{ or }} for a literal brace."]
        for _, field, spec, conv in parts:
            if field is None:
                continue
            if field not in allowed or spec or conv:
                problems.append(f"{{{field}}} is not allowed here. Use only: " + ", ".join(sorted(allowed)))
    return problems


def _override(template: str, language: str):
    from apps.notifications.models import EmailTemplate

    return EmailTemplate.objects.filter(key=template, language=language).first()


def render(template: str, language: str, **context: str) -> Message:
    variants = TEMPLATES[template]
    subject, body = variants.get(language) or variants["en"]
    custom = _override(template, language if language in variants else "en")
    if custom is not None and not check_override(template, custom.subject, custom.body):
        subject, body = custom.subject, custom.body
    return Message(subject=subject.format(**context), body=body.format(**context))


def send(to: str, template: str, language: str = "en", **context: str) -> None:
    message = render(template, language, **context)
    send_mail(message.subject, message.body, settings.DEFAULT_FROM_EMAIL, [to], fail_silently=False)


def send_plain(to: str, subject: str, body: str) -> None:
    """Send an already-rendered message (e.g. a notification)."""
    send_mail(subject, body, settings.DEFAULT_FROM_EMAIL, [to], fail_silently=False)
