"""Legacy risk-engine parity: mapping `/risk/run` decisions onto Account
Health Core.

Mirrors `tests/test_account_health.py`'s own discipline: a routine risk
sweep must never invent good news and must never override a deliberate stop,
whether that stop was set by a human, by `account_health.assess`, or by a
previous run of this same mapping.
"""
from __future__ import annotations

import pytest

from ubt_os.core.legacy_risk_parity import (
    LegacyRiskLevel,
    apply_legacy_risk_to_fleet,
    from_legacy_risk_level,
)
from ubt_os.core.publication_core import AccountFleet, AccountHealth, AccountRecord, AccountSafetyState, BoundaryViolation


# --- level -> health/safety mapping ------------------------------------------


@pytest.mark.parametrize(
    ("level", "health", "safety"),
    [
        (LegacyRiskLevel.SAFE, AccountHealth.HEALTHY, AccountSafetyState.NORMAL),
        (LegacyRiskLevel.CAUTION, AccountHealth.DEGRADED, AccountSafetyState.NORMAL),
        (LegacyRiskLevel.HIGH, AccountHealth.DEGRADED, AccountSafetyState.RATE_LIMITED),
        (LegacyRiskLevel.STOP, AccountHealth.PAUSED, AccountSafetyState.PAUSED),
    ],
)
def test_every_legacy_level_maps_onto_the_canonical_pair(level, health, safety) -> None:
    verdict = from_legacy_risk_level(level)
    assert verdict.health is health
    assert verdict.safety is safety
    assert verdict.reasons == (f"legacy_risk_level:{level.value}",)
    assert verdict.preserved_existing is False


def test_stop_is_not_publishable_and_high_is_not_publishable() -> None:
    """A rate-limited or paused account is not silently offered as available."""
    assert from_legacy_risk_level(LegacyRiskLevel.STOP).publishable is False
    assert from_legacy_risk_level(LegacyRiskLevel.HIGH).publishable is False


def test_safe_and_caution_stay_publishable() -> None:
    assert from_legacy_risk_level(LegacyRiskLevel.SAFE).publishable is True
    assert from_legacy_risk_level(LegacyRiskLevel.CAUTION).publishable is True


def test_legacy_factors_are_carried_into_the_reasons() -> None:
    verdict = from_legacy_risk_level(LegacyRiskLevel.HIGH, factors=("proxy_slow: 620ms",))
    assert verdict.reasons == ("legacy_risk_level:high", "legacy_risk_factor:proxy_slow: 620ms")


# --- a routine sweep never overrides a deliberate decision -------------------


@pytest.mark.parametrize("health", [AccountHealth.BLOCKED, AccountHealth.PAUSED])
def test_a_deliberate_health_state_survives_a_safe_reading(health: AccountHealth) -> None:
    """Somebody stopped this account; a fresh `safe` score must not reopen it."""
    verdict = from_legacy_risk_level(LegacyRiskLevel.SAFE, current_health=health)
    assert verdict.health is health
    assert verdict.preserved_existing is True
    assert verdict.reasons == ("deliberate_state_preserved",)
    assert verdict.publishable is False


@pytest.mark.parametrize("safety", [AccountSafetyState.PAUSED, AccountSafetyState.MANUAL_REVIEW])
def test_a_deliberate_safety_state_survives_a_safe_reading(safety: AccountSafetyState) -> None:
    verdict = from_legacy_risk_level(LegacyRiskLevel.SAFE, current_safety=safety)
    assert verdict.safety is safety
    assert verdict.preserved_existing is True


def test_a_previous_stop_verdict_is_itself_protected_on_the_next_run() -> None:
    """This module's own `stop` writes PAUSED, which is a protected health
    state -- a later `caution` reading must not quietly downgrade it back."""
    verdict = from_legacy_risk_level(LegacyRiskLevel.CAUTION, current_health=AccountHealth.PAUSED, current_safety=AccountSafetyState.PAUSED)
    assert verdict.health is AccountHealth.PAUSED
    assert verdict.preserved_existing is True


def test_an_ordinary_prior_state_is_recomputed_not_preserved() -> None:
    verdict = from_legacy_risk_level(LegacyRiskLevel.SAFE, current_health=AccountHealth.DEGRADED, current_safety=AccountSafetyState.RATE_LIMITED)
    assert verdict.health is AccountHealth.HEALTHY
    assert verdict.safety is AccountSafetyState.NORMAL
    assert verdict.preserved_existing is False


# --- fleet integration: workspace/project isolation --------------------------


def _fleet_with(health=AccountHealth.HEALTHY, safety=AccountSafetyState.NORMAL) -> AccountFleet:
    fleet = AccountFleet()
    fleet.register(
        AccountRecord(
            account_id="acc-1",
            workspace_id="workspace-a",
            project_id="project-a",
            subproject_id=None,
            capabilities=frozenset({"publish"}),
            health=health,
            safety=safety,
        )
    )
    return fleet


def test_a_verdict_is_written_back_to_the_fleet() -> None:
    fleet = _fleet_with()
    record, verdict = apply_legacy_risk_to_fleet(
        fleet, "acc-1", LegacyRiskLevel.HIGH, workspace_id="workspace-a", project_id="project-a"
    )
    assert verdict.health is AccountHealth.DEGRADED
    assert record.safety is AccountSafetyState.RATE_LIMITED
    stored = fleet.get("acc-1", workspace_id="workspace-a", project_id="project-a")
    assert stored.safety is AccountSafetyState.RATE_LIMITED
    assert stored.health_reasons == ("legacy_risk_level:high",)


def test_a_deliberately_blocked_account_is_left_untouched_by_a_stop_reading() -> None:
    fleet = _fleet_with(health=AccountHealth.BLOCKED)
    record, verdict = apply_legacy_risk_to_fleet(
        fleet, "acc-1", LegacyRiskLevel.STOP, workspace_id="workspace-a", project_id="project-a"
    )
    assert verdict.preserved_existing is True
    assert record.health is AccountHealth.BLOCKED
    assert fleet.get("acc-1", workspace_id="workspace-a", project_id="project-a").health is AccountHealth.BLOCKED


def test_an_unchanged_verdict_writes_nothing() -> None:
    fleet = _fleet_with()
    record, verdict = apply_legacy_risk_to_fleet(
        fleet, "acc-1", LegacyRiskLevel.SAFE, workspace_id="workspace-a", project_id="project-a"
    )
    assert verdict.health is AccountHealth.HEALTHY
    assert record.health is AccountHealth.HEALTHY


def test_a_risk_sweep_aimed_at_the_wrong_project_is_refused() -> None:
    """A boundary violation must fail rather than rewrite a neighbour's account."""
    fleet = _fleet_with()
    with pytest.raises(BoundaryViolation):
        apply_legacy_risk_to_fleet(
            fleet, "acc-1", LegacyRiskLevel.STOP, workspace_id="workspace-a", project_id="project-b"
        )


def test_the_account_boundary_is_preserved_by_the_write() -> None:
    fleet = _fleet_with()
    record, _ = apply_legacy_risk_to_fleet(
        fleet, "acc-1", LegacyRiskLevel.STOP, workspace_id="workspace-a", project_id="project-a"
    )
    assert (record.workspace_id, record.project_id, record.subproject_id) == ("workspace-a", "project-a", None)


# --- provider neutrality ------------------------------------------------------


def test_the_module_names_no_platform_or_provider() -> None:
    from pathlib import Path

    source = Path("ubt_os/core/legacy_risk_parity.py").read_text(encoding="utf-8").lower()
    for name in ("tiktok", "instagram", "facebook", "youtube", "pinterest", "telegram", "publer", "supabase", "httpx"):
        assert name not in source
