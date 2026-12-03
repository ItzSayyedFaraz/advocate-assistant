"""Email adapter.

Local: Django SMTP backend → Mailpit (Docker) or file/console backend.
Later: swap EMAIL_BACKEND for a provider backend (Brevo/SES/Zepto); callers do not change.
Messages are plain text in the recipient's preferred language (en/mr; falls back to en).
"""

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
}


def render(template: str, language: str, **context: str) -> Message:
    variants = TEMPLATES[template]
    subject, body = variants.get(language) or variants["en"]
    return Message(subject=subject.format(**context), body=body.format(**context))


def send(to: str, template: str, language: str = "en", **context: str) -> None:
    message = render(template, language, **context)
    send_mail(message.subject, message.body, settings.DEFAULT_FROM_EMAIL, [to], fail_silently=False)


def send_plain(to: str, subject: str, body: str) -> None:
    """Send an already-rendered message (e.g. a notification)."""
    send_mail(subject, body, settings.DEFAULT_FROM_EMAIL, [to], fail_silently=False)
