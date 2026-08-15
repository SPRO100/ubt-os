"""Legacy risk-engine parity: canonical landing for `/risk/run`'s decision.

`ubt_os/core/risk_engine.py`'s `RiskScorer` reduces five weighted,
database-coupled component scores to one of four levels (`safe`/`caution`/`high`/
`stop`) with a recommended action. `parity_matrix.py` is explicit about the
split this module honors: "the score has no canonical Core and does not need
a second one; where its decisions land does" -- recomputing the five
sub-scores here would duplicate logic this repository already has, and
Account Health Core does not need a second, competing risk taxonomy.
`AccountHealth`/`AccountSafetyState` (`publication_core.py`) are the only
closed set a risk verdict may land on.

This module is that landing: a pure function from an already-computed legacy
risk level to a canonical health/safety pair, applied through the same
`AccountFleet` scope checks and the same "a routine sweep never overrides a
deliberate stop" rule as `account_health.assess`. It performs no I/O, calls
no provider, and reads no database -- running the legacy scorer and handing
this module its already-computed level is an adapter's job, not this one's.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from enum import StrEnum

from ubt_os.core.account_health import PROTECTED_HEALTH, PROTECTED_SAFETY
from ubt_os.core.publication_core import (
    AccountFleet,
    AccountHealth,
    AccountRecord,
    AccountSafetyState,
)


class LegacyRiskLevel(StrEnum):
    """Mirrors `risk_engine.THRESHOLDS`'s keys exactly, ascending severity."""

    SAFE = "safe"
    CAUTION = "caution"
    HIGH = "high"
    STOP = "stop"


#: `caution` (legacy action `reduce_activity`) and `high` (legacy action
#: `slow_publishing`) both describe an account that still works but not at
#: full health -- the same DEGRADED state a failing/expiring signal produces
#: in `account_health.assess`. `stop` (legacy action `pause_all`) is a
#: deliberate halt, the same PAUSED state a human sets by hand.
_LEVEL_TO_HEALTH: dict[LegacyRiskLevel, AccountHealth] = {
    LegacyRiskLevel.SAFE: AccountHealth.HEALTHY,
    LegacyRiskLevel.CAUTION: AccountHealth.DEGRADED,
    LegacyRiskLevel.HIGH: AccountHealth.DEGRADED,
    LegacyRiskLevel.STOP: AccountHealth.PAUSED,
}

#: `high`'s legacy action caps posting at once a day -- the same shape as a
#: platform-imposed rate limit, not a distinct concept, so it lands on the
#: existing RATE_LIMITED safety state rather than a new one.
_LEVEL_TO_SAFETY: dict[LegacyRiskLevel, AccountSafetyState] = {
    LegacyRiskLevel.SAFE: AccountSafetyState.NORMAL,
    LegacyRiskLevel.CAUTION: AccountSafetyState.NORMAL,
    LegacyRiskLevel.HIGH: AccountSafetyState.RATE_LIMITED,
    LegacyRiskLevel.STOP: AccountSafetyState.PAUSED,
}


@dataclass(frozen=True, slots=True)
class LegacyRiskVerdict:
    health: AccountHealth
    safety: AccountSafetyState
    reasons: tuple[str, ...]
    #: True when a deliberate state was left in place rather than recomputed.
    preserved_existing: bool = False

    @property
    def publishable(self) -> bool:
        return self.health in {AccountHealth.HEALTHY, AccountHealth.DEGRADED} and self.safety is AccountSafetyState.NORMAL


def from_legacy_risk_level(
    level: LegacyRiskLevel,
    *,
    factors: tuple[str, ...] = (),
    current_health: AccountHealth | None = None,
    current_safety: AccountSafetyState | None = None,
) -> LegacyRiskVerdict:
    """Map an already-computed legacy risk level onto the canonical pair.

    Mirrors `account_health.assess`'s own first rule exactly: a deliberate
    stop set by an operator or another agent outranks a routine risk sweep,
    so a `safe` reading the day after somebody paused an account by hand
    must not silently reopen it -- including a `stop` this same function
    wrote on a previous run, which is itself a deliberate halt once written.
    """
    if current_health in PROTECTED_HEALTH or current_safety in PROTECTED_SAFETY:
        return LegacyRiskVerdict(
            health=current_health or AccountHealth.PAUSED,
            safety=current_safety or AccountSafetyState.PAUSED,
            reasons=("deliberate_state_preserved",),
            preserved_existing=True,
        )

    reasons = (f"legacy_risk_level:{level.value}", *(f"legacy_risk_factor:{factor}" for factor in factors))
    return LegacyRiskVerdict(
        health=_LEVEL_TO_HEALTH[level],
        safety=_LEVEL_TO_SAFETY[level],
        reasons=reasons,
    )


def apply_legacy_risk_to_fleet(
    fleet: AccountFleet,
    account_id: str,
    level: LegacyRiskLevel,
    *,
    workspace_id: str,
    project_id: str,
    subproject_id: str | None = None,
    factors: tuple[str, ...] = (),
) -> tuple[AccountRecord, LegacyRiskVerdict]:
    """Assess one registered account from a legacy risk level and write it back.

    Scope-checked through `fleet.get` first, exactly like
    `account_health.apply_to_fleet` -- a risk sweep aimed at the wrong
    project must fail loudly, not silently rewrite a neighbour's account.
    """
    account = fleet.get(
        account_id,
        workspace_id=workspace_id,
        project_id=project_id,
        subproject_id=subproject_id,
    )
    verdict = from_legacy_risk_level(
        level,
        factors=factors,
        current_health=account.health,
        current_safety=account.safety,
    )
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
