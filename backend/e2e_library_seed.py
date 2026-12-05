"""Synthetic research-library rows for the Playwright run only (fresh e2e database).

Made-up parties and a made-up act, marked as entered by an administrator - never real law.
"""

from django.utils import timezone

from apps.accounts.models import AccountType, User
from apps.library import services, sources
from apps.library.models import Act, Section, SectionMapping
from tests.test_library import mini_pdf

E2E_ADMIN = "library.admin@e2e.test"
E2E_PASSWORD = "Synthetic-Pass-2024!"  # noqa: S105 - throwaway e2e database only


def seed() -> None:
    User.objects.create_user(
        email=E2E_ADMIN, password=E2E_PASSWORD, full_name="Library Admin (synthetic)",
        account_type=AccountType.ADMIN, email_verified_at=timezone.now(),
    )  # fmt: skip
    for key, name, cite, date, para in (
        (
            "e2e/1",
            "ASHA DEMO versus RAMESH SAMPLE",
            "2099INSC1",
            "05-07-2023",
            "The question is whether the oral tenancy was proved before the Rent Tribunal.",
        ),
        (
            "e2e/2",
            "STATE OF NOWHERE versus K. EXAMPLE",
            "2099INSC2",
            "10-08-2023",
            "The applicant seeks anticipatory bail in a synthetic matter.",
        ),
    ):
        rec = sources.JudgmentRecord(
            source_code="manual",
            source_key=key,
            source_url="https://example.invalid/e2e.pdf",
            court_level="supreme",
            court_name="Supreme Court of India",
            case_name=name,
            neutral_citation=cite,
            judges=["A. JUSTICE ONE"],
            decision_date=timezone.datetime.strptime(date, "%d-%m-%Y").date(),
            pdf=mini_pdf(["1. Heard counsel for both sides.", f"2. {para}", "3. The appeal is disposed of."]),
        )
        services.store_judgment(rec)
    src = services.source("manual")
    acts = {}
    for code, title, status, rows in (
        (
            "e2e-old",
            "The Synthetic Old Code, 1900",
            "repealed",
            [("10", "Old cruelty rule", "Synthetic old text.")],
        ),
        (
            "e2e-new",
            "The Synthetic New Code, 2023",
            "in_force",
            [
                ("5", "Cruelty rule", "Whoever is cruel shall be punished (synthetic text)."),
                ("6", "Cruelty defined", "Cruelty means synthetic conduct."),
            ],
        ),
    ):
        act = Act.objects.create(
            code=code,
            short_title=title,
            year=2023,
            status=status,
            source=src,
            source_key=code,
            source_url="https://example.invalid/act",
            licence="-",
            retrieved_at=timezone.now(),
            content_hash=code,
        )
        for i, (num, heading, text) in enumerate(rows, start=1):
            Section.objects.create(act=act, number=num, order=i, heading=heading, text=text)
        acts[code] = act
    SectionMapping.objects.create(
        old_section=acts["e2e-old"].sections.get(number="10"),
        new_section=acts["e2e-new"].sections.get(number="5"),
        relation="same",
        source_name="Synthetic e2e table",
    )
    services.embed_pending()
    seed_forum()
    seed_platform_admin()


PLATFORM_ADMIN = "platform.admin@e2e.test"


def seed_platform_admin() -> None:
    """A staff admin for the admin console (Phase 10); 2FA is not required in e2e settings."""
    User.objects.create_user(
        email=PLATFORM_ADMIN, password=E2E_PASSWORD, full_name="Priya Platform (synthetic)",
        account_type=AccountType.ADMIN, email_verified_at=timezone.now(), is_staff=True,
    )  # fmt: skip


FORUM_USERS = (
    ("forum.asha@e2e.test", "Asha Forum (synthetic)", AccountType.ADVOCATE),
    ("forum.bhim@e2e.test", "Bhim Forum (synthetic)", AccountType.ADVOCATE),
    ("forum.mod@e2e.test", "Mona Moderator (synthetic)", AccountType.MODERATOR),
)


def seed_forum() -> None:
    """Two advocates the platform has verified (admin review is a Phase 10 screen) and a moderator."""
    from apps.accounts.models import AdvocateProfile, VerificationStatus

    for email, name, kind in FORUM_USERS:
        user = User.objects.create_user(
            email=email,
            password=E2E_PASSWORD,
            full_name=name,
            account_type=kind,
            email_verified_at=timezone.now(),
        )
        if kind == AccountType.ADVOCATE:
            AdvocateProfile.objects.create(
                user=user, verification_status=VerificationStatus.VERIFIED, verified_at=timezone.now()
            )
