"""Account health assessment.

Two properties matter more than the individual rules: a sweep that learned
nothing must not report good news, and a sweep must never clear a stop that
somebody set on purpose.
"""
from __future__ import annotations

import pytest

from ubt_os.core.account_health import (
    FAILURE_STREAK_BLOCKED,
    FAILURE_STREAK_DEGRADED,
    AccountSignals,
    SignalState,
    assess,
)
from ubt_os.core.publication_core import AccountHealth, AccountSafetyState


def _all_ok(**overrides) -> AccountSignals:
    base = {
        "authentication": SignalState.OK,
        "platform_standing": SignalState.OK,
        "proxy": SignalState.OK,
        "engagement": SignalState.OK,
    }
    base.update(overrides)
    return AccountSignals(**base)


# --- missing evidence never improves a verdict ------------------------------


def test_an_uncollected_signal_prevents_a_healthy_verdict() -> None:
    """A sweep that could not reach the platform has not cleared the account."""
    verdict = assess(AccountSignals())
    assert verdict.health is AccountHealth.DEGRADED
    assert set(verdict.reasons) == {
        "unknown:authentication",
        "unknown:platform_standing",
        "unknown:proxy",
        "unknown:engagement",
    }


@pytest.mark.parametrize("missing", ["authentication", "platform_standing", "proxy", "engagement"])
def test_one_missing_signal_is_enough_to_withhold_healthy(missing: str) -> None:
    verdict = assess(_all_ok(**{missing: SignalState.UNKNOWN}))
    assert verdict.health is AccountHealth.DEGRADED
    assert f"unknown:{missing}" in verdict.reasons


def test_a_fully_collected_clean_sweep_is_healthy_and_publishable() -> None:
    verdict = assess(_all_ok())
    assert verdict.health is AccountHealth.HEALTHY
    assert verdict.safety is AccountSafetyState.NORMAL
    assert verdict.reasons == ("all_signals_ok",)
    assert verdict.publishable is True


# --- a routine check never overrides a deliberate decision ------------------


@pytest.mark.parametrize("health", [AccountHealth.BLOCKED, AccountHealth.PAUSED])
def test_a_deliberate_health_state_survives_a_clean_sweep(health: AccountHealth) -> None:
    """Somebody stopped this account knowing something the sweep does not."""
    verdict = assess(_all_ok(), current_health=health)
    assert verdict.health is health
    assert verdict.preserved_existing is True
    assert verdict.reasons == ("deliberate_state_preserved",)
    assert verdict.publishable is False


@pytest.mark.parametrize("safety", [AccountSafetyState.PAUSED, AccountSafetyState.MANUAL_REVIEW])
def test_a_deliberate_safety_state_survives_a_clean_sweep(safety: AccountSafetyState) -> None:
    verdict = assess(_all_ok(), current_safety=safety)
    assert verdict.safety is safety
    assert verdict.preserved_existing is True


def test_an_ordinary_prior_state_is_recomputed_not_preserved() -> None:
    verdict = assess(_all_ok(), current_health=AccountHealth.DEGRADED)
    assert verdict.health is AccountHealth.HEALTHY
    assert verdict.preserved_existing is False


# --- blocking signals -------------------------------------------------------


@pytest.mark.parametrize(
    "signals",
    [
        {"explicitly_blocked": True},
        {"authentication": SignalState.FAILING},
        {"platform_standing": SignalState.FAILING},
        {"consecutive_publish_failures": FAILURE_STREAK_BLOCKED},
    ],
)
def test_these_signals_block_the_account(signals) -> None:
    verdict = assess(_all_ok(**signals))
    assert verdict.health is AccountHealth.BLOCKED
    assert verdict.publishable is False


def test_blocking_reasons_are_reported() -> None:
    verdict = assess(_all_ok(explicitly_blocked=True, authentication=SignalState.FAILING))
    assert "explicitly_blocked" in verdict.reasons
    assert "authentication_failing" in verdict.reasons


# --- degrading signals ------------------------------------------------------


@pytest.mark.parametrize(
    ("signals", "reason"),
    [
        ({"authentication": SignalState.WARNING}, "authentication_expiring"),
        ({"proxy": SignalState.WARNING}, "proxy_unhealthy"),
        ({"proxy": SignalState.FAILING}, "proxy_unhealthy"),
        ({"engagement": SignalState.WARNING}, "engagement_falling"),
        ({"consecutive_publish_failures": FAILURE_STREAK_DEGRADED}, "publish_failures"),
    ],
)
def test_these_signals_degrade_without_blocking(signals, reason: str) -> None:
    verdict = assess(_all_ok(**signals))
    assert verdict.health is AccountHealth.DEGRADED
    assert reason in verdict.reasons
    # degraded accounts may still publish; that is the point of the distinction
    assert verdict.publishable is True


def test_collapsed_engagement_also_asks_for_a_human() -> None:
    verdict = assess(_all_ok(engagement=SignalState.FAILING))
    assert verdict.health is AccountHealth.DEGRADED
    assert verdict.safety is AccountSafetyState.MANUAL_REVIEW
    assert verdict.publishable is False


# --- safety states ----------------------------------------------------------


def test_warmup_is_reported_without_degrading_health() -> None:
    verdict = assess(_all_ok(in_warmup=True))
    assert verdict.health is AccountHealth.HEALTHY
    assert verdict.safety is AccountSafetyState.WARMUP
    assert verdict.publishable is False


def test_a_rate_limit_is_reported() -> None:
    verdict = assess(_all_ok(rate_limited=True))
    assert verdict.safety is AccountSafetyState.RATE_LIMITED


def test_a_rate_limit_does_not_displace_a_manual_review() -> None:
    """The stronger call wins; a rate limit is temporary, review is not."""
    verdict = assess(_all_ok(engagement=SignalState.FAILING, rate_limited=True))
    assert verdict.safety is AccountSafetyState.MANUAL_REVIEW


def test_signal_collection_is_reported() -> None:
    signals = _all_ok(proxy=SignalState.UNKNOWN)
    assert signals.unknown() == ("proxy",)
    assert set(signals.collected()) == {"authentication", "platform_standing", "engagement"}


# --- provider neutrality ----------------------------------------------------


def test_the_module_names_no_platform() -> None:
    from pathlib import Path

    source = Path("ubt_os/core/account_health.py").read_text(encoding="utf-8").lower()
    for platform in ("tiktok", "instagram", "facebook", "youtube", "pinterest", "telegram", "publer"):
        assert platform not in source


# --- integration with the fleet ---------------------------------------------


def _fleet_with(health=AccountHealth.HEALTHY, safety=AccountSafetyState.NORMAL):
    from ubt_os.core.publication_core import AccountFleet, AccountRecord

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


def _apply(fleet, signals, **overrides):
    from ubt_os.core.account_health import apply_to_fleet

    kwargs = {"workspace_id": "workspace-a", "project_id": "project-a"}
    kwargs.update(overrides)
    return apply_to_fleet(fleet, "acc-1", signals, **kwargs)


def test_a_verdict_is_written_back_to_the_fleet() -> None:
    fleet = _fleet_with()
    record, verdict = _apply(fleet, _all_ok(proxy=SignalState.FAILING))
    assert verdict.health is AccountHealth.DEGRADED
    assert record.health is AccountHealth.DEGRADED
    stored = fleet.get("acc-1", workspace_id="workspace-a", project_id="project-a")
    assert stored.health is AccountHealth.DEGRADED


def test_a_deliberately_blocked_account_is_left_untouched() -> None:
    """The sweep reports; it does not reopen what somebody closed."""
    fleet = _fleet_with(health=AccountHealth.BLOCKED)
    record, verdict = _apply(fleet, _all_ok())
    assert verdict.preserved_existing is True
    assert record.health is AccountHealth.BLOCKED
    assert fleet.get("acc-1", workspace_id="workspace-a", project_id="project-a").health is AccountHealth.BLOCKED


def test_an_unchanged_verdict_writes_nothing() -> None:
    fleet = _fleet_with()
    record, verdict = _apply(fleet, _all_ok())
    assert verdict.health is AccountHealth.HEALTHY
    assert record.health is AccountHealth.HEALTHY


def test_an_assessment_aimed_at_the_wrong_project_is_refused() -> None:
    """A boundary violation must fail rather than rewrite a neighbour."""
    from ubt_os.core.publication_core import BoundaryViolation

    fleet = _fleet_with()
    with pytest.raises(BoundaryViolation):
        _apply(fleet, _all_ok(), project_id="project-b")


def test_the_account_boundary_is_preserved_by_the_write() -> None:
    fleet = _fleet_with()
    record, _ = _apply(fleet, _all_ok(engagement=SignalState.FAILING))
    assert (record.workspace_id, record.project_id, record.subproject_id) == ("workspace-a", "project-a", None)
    assert record.safety is AccountSafetyState.MANUAL_REVIEW


def test_reasons_are_stored_on_the_record_for_later_reading() -> None:
    """A blocked account read tomorrow still needs to know why, today."""
    fleet = _fleet_with()
    record, verdict = _apply(fleet, _all_ok(proxy=SignalState.FAILING))
    assert record.health_reasons == verdict.reasons
    stored = fleet.get("acc-1", workspace_id="workspace-a", project_id="project-a")
    assert stored.health_reasons == verdict.reasons


def test_a_deliberately_blocked_accounts_stored_reasons_are_not_overwritten() -> None:
    fleet = _fleet_with(health=AccountHealth.BLOCKED)
    from dataclasses import replace

    stored = fleet.get("acc-1", workspace_id="workspace-a", project_id="project-a")
    fleet.update(replace(stored, health_reasons=("manual_block",)))
    _apply(fleet, _all_ok())
    assert fleet.get("acc-1", workspace_id="workspace-a", project_id="project-a").health_reasons == ("manual_block",)
