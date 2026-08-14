"""Provider-neutral account health assessment.

`AccountFleet` stores an account's health and safety state but never derives
them: whoever calls `update()` decides. The deciding lives in the legacy A14
checker, which reads Supabase and talks to platforms directly, so the rule
"may this account publish" has no canonical form.

This module supplies one. It takes typed signals and returns a health and
safety verdict with the reasons that produced it. It performs no I/O and names
no platform; a collector gathers the signals, this decides what they mean.

Three rules shape it, and all three exist because the failure they prevent is
silent:

- **Missing evidence never improves a verdict.** An unknown signal is not a
  passing signal. A sweep that could not reach a platform must not conclude
  the account is fine.
- **A routine check never overrides a deliberate decision.** Ban, pause and
  replacement states are set by an operator or another agent that knew
  something this assessment does not, and `warmup_manager` already protects
  them. Reproducing that protection here keeps a periodic sweep from quietly
  reactivating an account somebody stopped on purpose.
- **The verdict explains itself.** A health state with no reason cannot be
  argued with, and an operator faced with a blocked account needs to know
  which signal blocked it.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from enum import StrEnum

from ubt_os.core.publication_core import (
    AccountFleet,
    AccountHealth,
    AccountRecord,
    AccountSafetyState,
)


class SignalState(StrEnum):
    OK = "ok"
    WARNING = "warning"
    FAILING = "failing"
    #: Not collected, or the collector could not reach the source.
    UNKNOWN = "unknown"


#: States another actor set deliberately. A routine assessment may report on
#: them but must never clear them. Mirrors `warmup_manager._PROTECTED_STATUSES`.
PROTECTED_HEALTH = frozenset({AccountHealth.BLOCKED, AccountHealth.PAUSED})
PROTECTED_SAFETY = frozenset({AccountSafetyState.PAUSED, AccountSafetyState.MANUAL_REVIEW})


@dataclass(frozen=True, slots=True)
class AccountSignals:
    """What a collector observed. Every field defaults to unknown."""

    authentication: SignalState = SignalState.UNKNOWN
    platform_standing: SignalState = SignalState.UNKNOWN
    proxy: SignalState = SignalState.UNKNOWN
    engagement: SignalState = SignalState.UNKNOWN
    #: True when the platform explicitly refused the account.
    explicitly_blocked: bool = False
    #: True while the account is inside its warmup window.
    in_warmup: bool = False
    #: True when the platform reported a rate limit.
    rate_limited: bool = False
    consecutive_publish_failures: int = 0

    def collected(self) -> tuple[str, ...]:
        return tuple(
            name
            for name in ("authentication", "platform_standing", "proxy", "engagement")
            if getattr(self, name) is not SignalState.UNKNOWN
        )

    def unknown(self) -> tuple[str, ...]:
        return tuple(
            name
            for name in ("authentication", "platform_standing", "proxy", "engagement")
            if getattr(self, name) is SignalState.UNKNOWN
        )


@dataclass(frozen=True, slots=True)
class HealthVerdict:
    health: AccountHealth
    safety: AccountSafetyState
    reasons: tuple[str, ...] = field(default_factory=tuple)
    #: True when a deliberate state was left in place rather than recomputed.
    preserved_existing: bool = False

    @property
    def publishable(self) -> bool:
        return self.health in {AccountHealth.HEALTHY, AccountHealth.DEGRADED} and self.safety is AccountSafetyState.NORMAL


FAILURE_STREAK_DEGRADED = 3
FAILURE_STREAK_BLOCKED = 10


def assess(
    signals: AccountSignals,
    *,
    current_health: AccountHealth | None = None,
    current_safety: AccountSafetyState | None = None,
) -> HealthVerdict:
    """Decide health and safety from signals, without ever inventing good news."""
    # A deliberate stop outranks anything a periodic sweep observed.
    if current_health in PROTECTED_HEALTH or current_safety in PROTECTED_SAFETY:
        return HealthVerdict(
            health=current_health or AccountHealth.PAUSED,
            safety=current_safety or AccountSafetyState.PAUSED,
            reasons=("deliberate_state_preserved",),
            preserved_existing=True,
        )

    reasons: list[str] = []
    health = AccountHealth.HEALTHY
    safety = AccountSafetyState.NORMAL

    def degrade(reason: str) -> None:
        nonlocal health
        reasons.append(reason)
        if health is AccountHealth.HEALTHY:
            health = AccountHealth.DEGRADED

    if signals.explicitly_blocked:
        reasons.append("explicitly_blocked")
        health = AccountHealth.BLOCKED
    if signals.authentication is SignalState.FAILING:
        reasons.append("authentication_failing")
        health = AccountHealth.BLOCKED
    if signals.platform_standing is SignalState.FAILING:
        reasons.append("platform_standing_failing")
        health = AccountHealth.BLOCKED
    if signals.consecutive_publish_failures >= FAILURE_STREAK_BLOCKED:
        reasons.append("publish_failure_streak")
        health = AccountHealth.BLOCKED

    if health is not AccountHealth.BLOCKED:
        if signals.authentication is SignalState.WARNING:
            degrade("authentication_expiring")
        if signals.proxy in {SignalState.WARNING, SignalState.FAILING}:
            degrade("proxy_unhealthy")
        if signals.engagement is SignalState.FAILING:
            degrade("engagement_collapsed")
            safety = AccountSafetyState.MANUAL_REVIEW
        elif signals.engagement is SignalState.WARNING:
            degrade("engagement_falling")
        if FAILURE_STREAK_DEGRADED <= signals.consecutive_publish_failures:
            degrade("publish_failures")

    # An unknown signal is not a passing signal.
    unknown = signals.unknown()
    if unknown and health is AccountHealth.HEALTHY:
        health = AccountHealth.DEGRADED
    reasons.extend(f"unknown:{name}" for name in unknown)

    if signals.rate_limited and safety is AccountSafetyState.NORMAL:
        safety = AccountSafetyState.RATE_LIMITED
        reasons.append("rate_limited")
    if signals.in_warmup and safety is AccountSafetyState.NORMAL:
        safety = AccountSafetyState.WARMUP
        reasons.append("in_warmup")

    if not reasons:
        reasons.append("all_signals_ok")

    return HealthVerdict(health=health, safety=safety, reasons=tuple(reasons))


def apply_to_fleet(
    fleet: AccountFleet,
    account_id: str,
    signals: AccountSignals,
    *,
    workspace_id: str,
    project_id: str,
    subproject_id: str | None = None,
) -> tuple[AccountRecord, HealthVerdict]:
    """Assess one registered account and write the verdict back to the fleet.

    This lives here rather than on `AccountFleet` to keep the dependency
    pointing one way: the fleet stores accounts and knows nothing about how a
    verdict is reached, and this module knows how to reach one.

    The account is fetched through `fleet.get`, so the workspace and project
    boundary is enforced before anything is assessed — an assessment aimed at
    the wrong project must fail, not silently rewrite a neighbour's account.
    A verdict that preserved a deliberate state writes nothing.
    """
    account = fleet.get(
        account_id,
        workspace_id=workspace_id,
        project_id=project_id,
        subproject_id=subproject_id,
    )
    verdict = assess(signals, current_health=account.health, current_safety=account.safety)
    if verdict.preserved_existing:
        return account, verdict
    if (account.health, account.safety, account.health_reasons) == (
        verdict.health,
        verdict.safety,
        verdict.reasons,
    ):
        return account, verdict
    updated = fleet.update(
        replace(account, health=verdict.health, safety=verdict.safety, health_reasons=verdict.reasons)
    )
    return updated, verdict
