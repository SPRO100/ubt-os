"""Failure model and observability contract.

The rule under test comes from canonical v3 §13.4: *наличие клиента в коде не
означает status STABLE*. Everything else follows from refusing to treat
silence as good news.
"""
from __future__ import annotations

import pytest

from ubt_os.core.failure_model import (
    Capability,
    ComponentContract,
    DegradationPolicy,
    DependencyState,
    Failure,
    FailureClass,
    IntegrationMaturityRegistry,
    Maturity,
    MaturityEvidence,
    MaturityRejected,
    Observation,
)


def _evidence(**overrides) -> MaturityEvidence:
    base = {
        "verified_at_tick": 100,
        "successful_operations": 25,
        "observed_failures": 0,
        "runtime_verified": True,
    }
    base.update(overrides)
    return MaturityEvidence(**base)


# --- code presence is not maturity ------------------------------------------


def test_an_undeclared_integration_is_experimental_not_assumed_good() -> None:
    registry = IntegrationMaturityRegistry()
    status = registry.status("some_provider")
    assert status.maturity is Maturity.EXPERIMENTAL
    assert status.reason == "not_declared"
    assert status.may_take_production_traffic is False


def test_stable_cannot_be_declared_without_evidence() -> None:
    registry = IntegrationMaturityRegistry()
    with pytest.raises(MaturityRejected):
        registry.declare("provider", Maturity.STABLE)
    with pytest.raises(MaturityRejected):
        registry.declare("provider", Maturity.CANARY)


def test_evidence_that_was_never_verified_at_runtime_does_not_support_stable() -> None:
    registry = IntegrationMaturityRegistry()
    with pytest.raises(MaturityRejected):
        registry.declare("provider", Maturity.STABLE, evidence=_evidence(runtime_verified=False))


def test_evidence_with_no_successful_operation_does_not_support_stable() -> None:
    registry = IntegrationMaturityRegistry()
    with pytest.raises(MaturityRejected):
        registry.declare("provider", Maturity.STABLE, evidence=_evidence(successful_operations=0))


def test_observed_failures_block_stable_but_allow_canary() -> None:
    registry = IntegrationMaturityRegistry()
    flaky = _evidence(observed_failures=3)
    with pytest.raises(MaturityRejected):
        registry.declare("provider", Maturity.STABLE, evidence=flaky)
    assert registry.declare("provider", Maturity.CANARY, evidence=flaky).maturity is Maturity.CANARY


def test_stable_is_reachable_with_real_evidence() -> None:
    registry = IntegrationMaturityRegistry()
    status = registry.declare("provider", Maturity.STABLE, evidence=_evidence())
    assert status.maturity is Maturity.STABLE
    assert status.may_take_production_traffic is True


@pytest.mark.parametrize("maturity", [Maturity.EXPERIMENTAL, Maturity.DEGRADED, Maturity.DISABLED])
def test_untrusted_maturities_need_no_evidence_and_take_no_traffic(maturity: Maturity) -> None:
    registry = IntegrationMaturityRegistry()
    status = registry.declare("provider", maturity)
    assert status.maturity is maturity
    assert status.may_take_production_traffic is False


def test_degraded_and_disabled_are_distinct() -> None:
    """One is broken and one was switched off; the response differs."""
    assert Maturity.DEGRADED is not Maturity.DISABLED


def test_an_empty_integration_name_is_refused() -> None:
    with pytest.raises(MaturityRejected):
        IntegrationMaturityRegistry().declare("   ", Maturity.EXPERIMENTAL)


def test_a_declaration_reason_is_redacted() -> None:
    registry = IntegrationMaturityRegistry()
    status = registry.declare("provider", Maturity.DISABLED, reason="switched off, token=supersecretvalue")
    assert "supersecretvalue" not in (status.reason or "")


# --- failure classification -------------------------------------------------


@pytest.mark.parametrize(
    ("failure_class", "retryable"),
    [
        (FailureClass.TRANSIENT, True),
        (FailureClass.DEPENDENCY, True),
        (FailureClass.CONTRACT, False),
        (FailureClass.AUTHORIZATION, False),
        (FailureClass.POLICY, False),
        (FailureClass.INTERNAL, False),
    ],
)
def test_only_transient_and_dependency_failures_are_retryable(failure_class, retryable) -> None:
    """Retrying a rejection just hides the cause behind an attempt count."""
    assert Failure(failure_class, "code", "message").retryable is retryable


def test_a_failure_message_is_redacted_at_construction() -> None:
    failure = Failure(FailureClass.AUTHORIZATION, "auth_failed", "rejected, Bearer abcdefghijklmnop")
    assert "abcdefghijklmnop" not in failure.message


def test_a_failure_message_is_bounded() -> None:
    assert len(Failure(FailureClass.INTERNAL, "x", "я" * 4000).message) == 500


# --- degradation is chosen in advance, never silent -------------------------


def _contract(policy: DegradationPolicy = DegradationPolicy.FAIL_CLOSED) -> ComponentContract:
    return ComponentContract(
        component="publisher",
        required=frozenset({"database"}),
        optional=frozenset({"cache"}),
        policy=policy,
    )


def test_all_healthy_dependencies_make_a_healthy_component() -> None:
    observation = _contract().observe({"database": DependencyState.HEALTHY, "cache": DependencyState.HEALTHY})
    assert observation.state is DependencyState.HEALTHY
    assert observation.degraded_reasons == ()
    assert observation.serving is True


def test_a_broken_required_dependency_fails_closed_by_default() -> None:
    observation = _contract().observe({"database": DependencyState.UNAVAILABLE, "cache": DependencyState.HEALTHY})
    assert observation.state is DependencyState.UNAVAILABLE
    assert observation.serving is False
    assert observation.degraded_reasons == ("required:database",)


def test_degrading_past_a_broken_required_dependency_must_be_chosen() -> None:
    observation = _contract(DegradationPolicy.DEGRADE).observe({"database": DependencyState.UNAVAILABLE})
    assert observation.state is DependencyState.DEGRADED
    assert observation.serving is True
    assert "required:database" in observation.degraded_reasons


def test_a_broken_optional_dependency_degrades_without_taking_the_component_down() -> None:
    observation = _contract().observe({"database": DependencyState.HEALTHY, "cache": DependencyState.UNAVAILABLE})
    assert observation.state is DependencyState.DEGRADED
    assert observation.serving is True
    assert observation.degraded_reasons == ("optional:cache",)


def test_an_unreported_dependency_is_unknown_and_never_counted_as_healthy() -> None:
    """Silence is not good news; a component cannot serve on the strength of it."""
    observation = _contract().observe({})
    assert dict(observation.dependencies)["database"] is DependencyState.UNKNOWN
    assert observation.state is DependencyState.UNAVAILABLE
    assert observation.serving is False


def test_a_degraded_dependency_is_not_healthy() -> None:
    observation = _contract().observe({"database": DependencyState.DEGRADED, "cache": DependencyState.HEALTHY})
    assert observation.state is DependencyState.UNAVAILABLE


def test_every_dependency_appears_in_the_observation() -> None:
    observation = _contract().observe({"database": DependencyState.HEALTHY})
    assert [name for name, _ in observation.dependencies] == ["cache", "database"]


def test_reasons_name_every_broken_dependency() -> None:
    contract = ComponentContract(
        component="worker",
        required=frozenset({"queue", "database"}),
        policy=DegradationPolicy.FAIL_CLOSED,
    )
    observation = contract.observe({})
    assert observation.degraded_reasons == ("required:database", "required:queue")


def test_an_observation_with_no_dependencies_is_healthy() -> None:
    observation = ComponentContract(component="pure").observe({})
    assert observation.state is DependencyState.HEALTHY
    assert observation.dependencies == ()


def test_an_observation_carries_its_last_failure() -> None:
    failure = Failure(FailureClass.DEPENDENCY, "db_down", "connection refused")
    observation = Observation(component="publisher", state=DependencyState.UNAVAILABLE, last_failure=failure)
    assert observation.last_failure is not None and observation.last_failure.retryable is True


def test_the_module_names_no_metrics_backend() -> None:
    from pathlib import Path

    source = Path("ubt_os/core/failure_model.py").read_text(encoding="utf-8").lower()
    for vendor in ("prometheus", "datadog", "statsd", "opentelemetry", "sentry", "grafana"):
        assert vendor not in source


# --- capability snapshot -----------------------------------------------------


def test_every_closed_capability_appears_even_when_nothing_was_declared() -> None:
    snapshot = IntegrationMaturityRegistry().capability_snapshot()
    assert set(snapshot) == set(Capability)
    for capability in Capability:
        assert snapshot[capability].available is False
        assert snapshot[capability].requires_external is True
        assert snapshot[capability].reason == "no_integration_registered"
        assert snapshot[capability].blocking == ()


def test_a_capability_is_available_once_one_integration_is_production_ready() -> None:
    registry = IntegrationMaturityRegistry()
    registry.declare("anthropic", Maturity.STABLE, evidence=_evidence(), capabilities=frozenset({Capability.LANGUAGE}))
    snapshot = registry.capability_snapshot()
    assert snapshot[Capability.LANGUAGE].available is True
    assert snapshot[Capability.LANGUAGE].blocking == ()
    assert snapshot[Capability.LANGUAGE].requires_external is False


def test_a_capability_served_only_by_experimental_integrations_is_unavailable_with_blockers_named() -> None:
    registry = IntegrationMaturityRegistry()
    registry.declare("higgsfield", Maturity.EXPERIMENTAL, capabilities=frozenset({Capability.MEDIA}))
    snapshot = registry.capability_snapshot()
    assert snapshot[Capability.MEDIA].available is False
    assert snapshot[Capability.MEDIA].requires_external is True
    assert snapshot[Capability.MEDIA].blocking == ("higgsfield",)
    assert snapshot[Capability.MEDIA].reason == "capability_unavailable"


def test_a_capability_stays_available_if_only_one_of_several_integrations_is_ready() -> None:
    """A canary joining an already-stable capability must not make it look unavailable."""
    registry = IntegrationMaturityRegistry()
    registry.declare("publer", Maturity.STABLE, evidence=_evidence(), capabilities=frozenset({Capability.PUBLICATION}))
    registry.declare("blotato", Maturity.EXPERIMENTAL, capabilities=frozenset({Capability.PUBLICATION}))
    snapshot = registry.capability_snapshot()
    assert snapshot[Capability.PUBLICATION].available is True
    assert snapshot[Capability.PUBLICATION].blocking == ("blotato",)


def test_an_integration_may_serve_more_than_one_capability() -> None:
    registry = IntegrationMaturityRegistry()
    registry.declare(
        "supabase",
        Maturity.STABLE,
        evidence=_evidence(),
        capabilities=frozenset({Capability.STORAGE, Capability.SOURCE}),
    )
    snapshot = registry.capability_snapshot()
    assert snapshot[Capability.STORAGE].available is True
    assert snapshot[Capability.SOURCE].available is True
    assert snapshot[Capability.MESSAGING].available is False


def test_an_integration_declared_without_a_capability_serves_no_capability() -> None:
    """Declaring maturity and declaring a capability are separate claims."""
    registry = IntegrationMaturityRegistry()
    registry.declare("keitaro", Maturity.STABLE, evidence=_evidence())
    snapshot = registry.capability_snapshot()
    assert all(row.available is False for row in snapshot.values())
