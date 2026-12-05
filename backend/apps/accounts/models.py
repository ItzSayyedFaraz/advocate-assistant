"""Accounts: users, account types, email verification, 2FA, advocate profiles.

Advocate profiles hold FACTUAL fields only (PROMPT.md A6.3): there are deliberately
no rating, review, badge, success-rate or self-declared experience fields.
Experience is derived from enrolment_date.
"""

import datetime as dt

from django.contrib.auth.models import AbstractUser, BaseUserManager
from django.core.validators import RegexValidator
from django.db import models
from django.utils import timezone
from django.utils.crypto import salted_hmac

from apps.core.models import Court, PracticeArea, PublicIdModel, TimeStampedModel


class AccountType(models.TextChoices):
    CLIENT = "client", "Client"
    ADVOCATE = "advocate", "Advocate"
    JUNIOR = "junior", "Junior advocate"
    STAFF = "staff", "Staff"
    ADMIN = "admin", "Platform admin"
    MODERATOR = "moderator", "Moderator"


SELF_SIGNUP_TYPES = {AccountType.CLIENT, AccountType.ADVOCATE}
# Account types allowed to turn on two-factor authentication.
TWO_FACTOR_TYPES = {
    AccountType.ADVOCATE,
    AccountType.JUNIOR,
    AccountType.STAFF,
    AccountType.ADMIN,
    AccountType.MODERATOR,
}


class Language(models.TextChoices):
    EN = "en", "English"
    MR = "mr", "मराठी"
    HI = "hi", "हिन्दी"


class UserManager(BaseUserManager):
    use_in_migrations = True

    def _create_user(self, email, password, **extra):
        if not email:
            raise ValueError("Email is required")
        user = self.model(email=self.normalize_email(email).lower(), **extra)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_user(self, email, password=None, **extra):
        extra.setdefault("is_staff", False)
        extra.setdefault("is_superuser", False)
        return self._create_user(email, password, **extra)

    def create_superuser(self, email, password=None, **extra):
        extra.update(is_staff=True, is_superuser=True, account_type=AccountType.ADMIN)
        extra.setdefault("email_verified_at", timezone.now())
        return self._create_user(email, password, **extra)


class User(PublicIdModel, AbstractUser):
    username = None
    first_name = None
    last_name = None
    email = models.EmailField("email address", unique=True)
    full_name = models.CharField(max_length=150, default="")
    account_type = models.CharField(max_length=20, choices=AccountType.choices, default=AccountType.CLIENT)
    preferred_language = models.CharField(max_length=5, choices=Language.choices, default=Language.EN)
    email_verified_at = models.DateTimeField(null=True, blank=True)
    # Two-factor (TOTP). The secret is encrypted (apps.core.crypto).
    totp_secret_encrypted = models.TextField(blank=True)
    totp_enabled = models.BooleanField(default=False)
    # Incrementing this invalidates every existing session ("log out everywhere").
    session_epoch = models.PositiveIntegerField(default=0)
    # "Delete my account" (Phase 11, D-136): set while the 30-day grace period runs; erased_at once done.
    deletion_due_at = models.DateTimeField(null=True, blank=True)
    erased_at = models.DateTimeField(null=True, blank=True)

    USERNAME_FIELD = "email"
    EMAIL_FIELD = "email"
    REQUIRED_FIELDS = ["full_name"]

    objects = UserManager()

    class Meta:
        db_table = "accounts_user"

    def __str__(self) -> str:
        return self.email

    @property
    def is_email_verified(self) -> bool:
        return self.email_verified_at is not None

    def _get_session_auth_hash(self, secret=None):
        key_salt = "apps.accounts.User.get_session_auth_hash"
        return salted_hmac(
            key_salt, f"{self.password}:{self.session_epoch}", secret=secret, algorithm="sha256"
        ).hexdigest()


class RecoveryCode(models.Model):
    """One-time 2FA recovery codes, stored hashed."""

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="recovery_codes")
    code_hash = models.CharField(max_length=128)
    used_at = models.DateTimeField(null=True, blank=True)

    def __str__(self) -> str:
        return f"Recovery code for {self.user_id}"


class VerificationStatus(models.TextChoices):
    UNVERIFIED = "unverified", "Not yet verified"
    PENDING = "pending", "Verification pending"
    VERIFIED = "verified", "Verified by platform"
    REJECTED = "rejected", "Verification rejected"


class ConsultationMode(models.TextChoices):
    ONLINE = "online", "Online"
    IN_PERSON = "in_person", "In person"


SPOKEN_LANGUAGES = ["mr", "hi", "en", "gu", "kn", "te", "ur", "kok", "ta", "bn", "pa", "ml", "or", "sd"]

phone_validator = RegexValidator(r"^\+?[0-9 \-]{7,20}$", "Enter a valid phone number.")


class AdvocateProfile(TimeStampedModel):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="advocate_profile")
    enrolment_number = models.CharField(max_length=50, blank=True)
    enrolment_date = models.DateField(null=True, blank=True)
    state_bar_council = models.CharField(max_length=120, blank=True)
    bar_association = models.CharField(max_length=200, blank=True)
    qualifications = models.CharField(max_length=300, blank=True)
    practice_areas = models.ManyToManyField(PracticeArea, blank=True)
    courts = models.ManyToManyField(Court, blank=True)
    other_courts = models.CharField(max_length=300, blank=True)
    languages = models.JSONField(default=list, blank=True)  # codes from SPOKEN_LANGUAGES
    office_address = models.TextField(blank=True)
    city = models.CharField(max_length=100, blank=True)
    district = models.CharField(max_length=100, blank=True)
    state = models.CharField(max_length=100, blank=True, default="Maharashtra")
    pincode = models.CharField(max_length=6, blank=True, validators=[RegexValidator(r"^[1-9][0-9]{5}$")])
    contact_phone = models.CharField(max_length=20, blank=True, validators=[phone_validator])
    contact_email = models.EmailField(blank=True)
    consultation_modes = models.JSONField(default=list, blank=True)  # ConsultationMode values
    # Information only — fees are paid directly to the advocate, never through the platform.
    consultation_fee = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    verification_status = models.CharField(
        max_length=20, choices=VerificationStatus.choices, default=VerificationStatus.UNVERIFIED
    )
    verified_at = models.DateTimeField(null=True, blank=True)
    # Public client directory is opt-in (owner decision D-084): off until the advocate chooses.
    listed_in_directory = models.BooleanField(default=False)
    listed_at = models.DateTimeField(null=True, blank=True)

    def __str__(self) -> str:
        return f"Advocate profile of {self.user.email}"

    def years_of_experience(self, today: dt.date | None = None) -> int | None:
        if not self.enrolment_date:
            return None
        today = today or timezone.localdate()
        years = today.year - self.enrolment_date.year
        if (today.month, today.day) < (self.enrolment_date.month, self.enrolment_date.day):
            years -= 1
        return max(years, 0)


class VerificationRequest(PublicIdModel, TimeStampedModel):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        VERIFIED = "verified", "Verified"
        REJECTED = "rejected", "Rejected"
        WITHDRAWN = "withdrawn", "Withdrawn"

    profile = models.ForeignKey(
        AdvocateProfile, on_delete=models.CASCADE, related_name="verification_requests"
    )
    certificate_key = models.CharField(max_length=200)  # private storage key, random name
    certificate_mime = models.CharField(max_length=50)
    certificate_size = models.PositiveIntegerField()
    enrolment_number = models.CharField(max_length=50)  # snapshot at submission
    enrolment_date = models.DateField()
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    reviewed_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    reviewed_at = models.DateTimeField(null=True, blank=True)
    reason = models.TextField(blank=True)

    class Meta:
        ordering = ["-created_at"]
