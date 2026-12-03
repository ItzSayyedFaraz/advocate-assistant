"""Short-lived signed links for downloads and in-browser previews.

A link names one file version and is bound to the user it was made for; it expires after
SIGNED_LINK_MAX_AGE seconds (default 5 minutes). The download view still checks that the
user is logged in as that person and still allowed to see the file.
"""

from django.conf import settings
from django.core import signing

SALT = "advocate-assistant.signed-file-link"


def make(kind: str, public_id, user, disposition: str = "attachment") -> str:
    token = signing.dumps(
        {"k": kind, "id": str(public_id), "u": user.pk, "d": disposition}, salt=SALT, compress=True
    )
    return f"/api/v1/files/{token}/"


def read(token: str) -> dict | None:
    try:
        return signing.loads(token, salt=SALT, max_age=settings.SIGNED_LINK_MAX_AGE)
    except signing.BadSignature:  # includes SignatureExpired
        return None
