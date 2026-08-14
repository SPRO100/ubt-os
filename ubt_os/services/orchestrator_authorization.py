"""Canonical C1 decision authorization shared by every control surface."""
from __future__ import annotations

from typing import Any

from ubt_os.api.errors import ApiProblem

OWNER_ONLY_ACTION_TYPES = frozenset(
    {"project.create", "policy.activate", "project.resume"}
)


def require_action_decision_role(role: str, action: dict[str, Any]) -> None:
    """Reject final decisions that exceed the member's bounded role."""
    if role == "owner":
        return
    owner_only = (
        int(action.get("risk_score") or 0) >= 80
        or action.get("autonomy_level") == "L3_EMERGENCY_CONTROL"
        or action.get("action_type") in OWNER_ONLY_ACTION_TYPES
    )
    if owner_only:
        raise ApiProblem(
            403,
            "orchestrator_owner_approval_required",
            "This action requires an owner decision",
        )
    if role != "admin":
        raise ApiProblem(
            403,
            "orchestrator_final_decision_denied",
            "Only owner or admin can make this final decision",
        )
