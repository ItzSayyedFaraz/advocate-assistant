"""Approval rules: which actions by which members need a senior's approval."""

from apps.chambers.models import Membership
from apps.chambers.permissions import has_perm

from .models import DEFAULT_RULES, ApprovalAction, ApprovalRule


def needs_approval(membership: Membership, action: str) -> bool:
    """The owner never needs approval. Others do when the rule is on and they are not exempt."""
    if membership.is_owner:
        return False
    rule = ApprovalRule.objects.filter(chamber_id=membership.chamber_id, action=action).first()
    requires = rule.requires_approval if rule else DEFAULT_RULES[ApprovalAction(action)]
    if not requires:
        return False
    return not (rule and rule.exempt_memberships.filter(pk=membership.pk).exists())


def can_review(membership: Membership) -> bool:
    """Owner, or a member the owner allowed (`reviews.approve`). Never for their own work."""
    return has_perm(membership, "reviews.approve")


def reviewers(chamber) -> list:
    """Users who should hear about new submissions."""
    members = Membership.objects.filter(chamber=chamber, status=Membership.Status.ACTIVE).select_related(
        "user"
    )
    return [m.user for m in members if can_review(m)]


def rules_for(chamber) -> list[dict]:
    stored = {
        r.action: r
        for r in ApprovalRule.objects.filter(chamber=chamber).prefetch_related("exempt_memberships")
    }
    out = []
    for action in ApprovalAction:
        rule = stored.get(action.value)
        out.append(
            {
                "action": action.value,
                "requires_approval": rule.requires_approval if rule else DEFAULT_RULES[action],
                "default": DEFAULT_RULES[action],
                "exempt": [str(m.public_id) for m in rule.exempt_memberships.all()] if rule else [],
            }
        )
    return out
