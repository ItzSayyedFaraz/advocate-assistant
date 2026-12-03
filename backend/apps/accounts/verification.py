from django.db import transaction
from django.utils import timezone

from apps.audit import service as audit

from .models import VerificationRequest, VerificationStatus


@transaction.atomic
def decide_verification(
    vr: VerificationRequest, *, approve: bool, reviewer, reason: str, request=None
) -> None:
    now = timezone.now()
    vr.status = VerificationRequest.Status.VERIFIED if approve else VerificationRequest.Status.REJECTED
    vr.reviewed_by = reviewer
    vr.reviewed_at = now
    vr.reason = reason
    vr.save(update_fields=["status", "reviewed_by", "reviewed_at", "reason", "updated_at"])
    profile = vr.profile
    # Only verify if the profile still shows the same enrolment details that were checked.
    same_details = (profile.enrolment_number, profile.enrolment_date) == (
        vr.enrolment_number,
        vr.enrolment_date,
    )
    if approve and same_details:
        profile.verification_status = VerificationStatus.VERIFIED
        profile.verified_at = now
    else:
        profile.verification_status = (
            VerificationStatus.REJECTED if not approve else VerificationStatus.UNVERIFIED
        )
        profile.verified_at = None
    profile.save(update_fields=["verification_status", "verified_at", "updated_at"])
    audit.record(
        "verification.decided",
        request=request,
        actor=reviewer,
        obj=vr,
        metadata={"decision": vr.status, "applied": approve and same_details},
    )
