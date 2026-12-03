"""Neutral directory order (A6.5).

Filters first; then advocates in the client's chosen district come first (our stand-in for
"distance" - we store no map coordinates); then a stable random rotation that changes daily.
The rotation key is a hash of (day, advocate id) only. Nothing about subscription plans, fees,
payment, sign-up date or activity is used - and this module must never import billing code
(a test checks this).
"""

import datetime as dt
import hashlib

from django.utils import timezone


def rotation_key(public_id, day: dt.date | None = None) -> str:
    day = day or timezone.localdate()
    return hashlib.sha256(f"{day.isoformat()}:{public_id}".encode()).hexdigest()


def neutral_order(profiles, *, near_district: str = "", day: dt.date | None = None) -> list:
    """`profiles`: AdvocateProfile objects (with .user and .district). Returns a new list."""
    near = (near_district or "").strip().lower()

    def key(p):
        same_district = bool(near) and (p.district or "").strip().lower() == near
        return (0 if same_district else 1, rotation_key(p.user.public_id, day))

    return sorted(profiles, key=key)
