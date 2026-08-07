"""Feature-flag dependency graph.

The graph exists so cutover order is derived rather than remembered. These
tests care most about the two failure shapes that do not announce themselves:
a client bundle enabled ahead of its server, and a protocol hardened before
its callers were migrated.
"""
from __future__ import annotations

import pytest

from ubt_os.core.feature_flags import FeatureFlags
from ubt_os.core.flag_graph import (
    CLIENT_FLAGS,
    FLAG_GRAPH,
    FlagGraphError,
    FlagSpec,
    Severity,
    StopCondition,
    dependents_of,
    enablement_order,
    is_safe,
    rollout_plan,
    validate,
)

FULL_ENV = {
    "WEBHOOK_SECRET": "x" * 32,
    "LEGACY_API_BASE_URL": "http://agents:8080",
    "CORS_ALLOW_ORIGINS": "https://dash.example",
    "SUPABASE_PUBLISHABLE_KEY": "publishable",
    "DASHBOARD_ALLOWED_USER_IDS": "00000000-0000-0000-0000-000000000000",
    "SUPABASE_URL": "https://project.supabase.co",
    "INTEGRATION_TOKEN_KEYRING_JSON": "{}",
}

ALL_MIGRATIONS = frozenset(
    spec.requires_migration for spec in FLAG_GRAPH.values() if spec.requires_migration
)


def _codes(violations) -> set[str]:
    return {item.code for item in violations}


# --- the graph describes the system it gates --------------------------------

def test_the_graph_covers_every_flag_feature_flags_reads() -> None:
    """A flag added without a declaration must fail here, not at cutover.

    The expected set is derived from FeatureFlags rather than repeated, so a
    new field cannot be added on one side only.
    """
    declared = {name.lower().removesuffix("_enabled") for name in FLAG_GRAPH}
    undeclared = sorted(field for field in FeatureFlags.__dataclass_fields__ if field not in declared)
    assert undeclared == [], f"flags read but not declared in the graph: {undeclared}"


def test_every_declared_dependency_exists() -> None:
    for name, spec in FLAG_GRAPH.items():
        for required in spec.requires_flags:
            assert required in FLAG_GRAPH, f"{name} requires undeclared {required}"


def test_the_graph_is_acyclic() -> None:
    assert len(enablement_order(frozenset(FLAG_GRAPH))) == len(FLAG_GRAPH)


# --- a client must never lead its server ------------------------------------


def test_a_dashboard_bundle_cannot_be_enabled_ahead_of_its_server() -> None:
    violations = validate({"DASHBOARD_V4": True}, environment=FULL_ENV, applied_migrations=ALL_MIGRATIONS)
    assert "missing_required_flag" in _codes(violations)
    assert any("client bundle would lead its server" in item.detail for item in violations)


@pytest.mark.parametrize("flag", sorted(CLIENT_FLAGS))
def test_every_client_flag_depends_on_the_gateway(flag: str) -> None:
    assert "NEW_API_ENABLED" in FLAG_GRAPH[flag].requires_flags


def test_the_v4_bundle_also_needs_the_session_boundary() -> None:
    assert "DASHBOARD_BFF_ENABLED" in FLAG_GRAPH["DASHBOARD_V4"].requires_flags


# --- a protocol must not harden before its callers --------------------------


def test_rejecting_raw_body_hmac_requires_the_strict_auth_it_breaks_callers_of() -> None:
    violations = validate(
        {"WEBHOOK_SIGNATURE_V2": True},
        environment=FULL_ENV,
        applied_migrations=ALL_MIGRATIONS,
    )
    assert "breaks_callers" in _codes(violations)


def test_that_pairing_is_satisfied_once_strict_auth_is_on() -> None:
    violations = validate(
        {"WEBHOOK_SIGNATURE_V2": True, "SECURITY_STRICT_AUTH": True},
        environment=FULL_ENV,
        applied_migrations=ALL_MIGRATIONS,
    )
    assert "breaks_callers" not in _codes(violations)


# --- environment and migrations ---------------------------------------------


def test_a_missing_environment_value_blocks_the_flag() -> None:
    violations = validate({"SECURITY_STRICT_AUTH": True}, environment={}, applied_migrations=ALL_MIGRATIONS)
    assert "missing_env" in _codes(violations)


def test_a_blank_environment_value_counts_as_missing() -> None:
    violations = validate(
        {"SECURITY_STRICT_AUTH": True},
        environment={"WEBHOOK_SECRET": "   "},
        applied_migrations=ALL_MIGRATIONS,
    )
    assert "missing_env" in _codes(violations)


def test_the_session_boundary_refuses_a_plaintext_supabase_url() -> None:
    violations = validate(
        {"SECURITY_STRICT_AUTH": True, "NEW_API_ENABLED": True, "DASHBOARD_BFF_ENABLED": True},
        environment={**FULL_ENV, "SUPABASE_URL": "http://project.supabase.co"},
        applied_migrations=ALL_MIGRATIONS,
    )
    assert "insecure_env" in _codes(violations)


def test_a_flag_cannot_precede_its_migration() -> None:
    violations = validate(
        {"RLS_ENFORCED": True},
        environment=FULL_ENV,
        applied_migrations=frozenset(),
    )
    assert "missing_migration" in _codes(violations)


def test_an_unknown_flag_is_reported_rather_than_ignored() -> None:
    violations = validate({"SOME_NEW_FLAG": True}, environment=FULL_ENV)
    assert "undeclared_flag" in _codes(violations)


def test_a_disabled_flag_imposes_no_requirements() -> None:
    assert validate({"EXPANSION_V10": False}, environment={}, applied_migrations=frozenset()) == ()


# --- whole configurations ---------------------------------------------------


def test_everything_off_is_safe() -> None:
    assert is_safe({name: False for name in FLAG_GRAPH}, environment={}, applied_migrations=frozenset())


def test_a_complete_ordered_configuration_is_safe() -> None:
    order = enablement_order(frozenset({"EXPANSION_V10", "TELEGRAM_V2", "DASHBOARD_V4", "WEBHOOK_SIGNATURE_V2"}))
    enabled = dict.fromkeys(order, True)
    violations = validate(enabled, environment=FULL_ENV, applied_migrations=ALL_MIGRATIONS)
    assert violations == (), violations


def test_the_deep_chain_is_blocked_when_its_root_is_missing() -> None:
    violations = validate({"EXPANSION_V10": True}, environment=FULL_ENV, applied_migrations=ALL_MIGRATIONS)
    assert "missing_required_flag" in _codes(violations)
    assert all(item.severity is Severity.BLOCKING for item in violations)


# --- derived order ----------------------------------------------------------


def test_prerequisites_come_before_the_flag_that_needs_them() -> None:
    order = enablement_order(frozenset({"ATTRIBUTION_V7"}))
    position = {name: index for index, name in enumerate(order)}
    for name in order:
        for required in FLAG_GRAPH[name].requires_flags:
            assert position[required] < position[name], f"{required} must precede {name}"


def test_the_order_is_deterministic() -> None:
    targets = frozenset({"TELEGRAM_V2", "DASHBOARD_V4"})
    assert enablement_order(targets) == enablement_order(targets)


def test_the_order_pulls_in_transitive_prerequisites() -> None:
    order = enablement_order(frozenset({"WHITE_PILOTS_V9"}))
    for expected in ("SECURITY_STRICT_AUTH", "NEW_API_ENABLED", "DOMAIN_V2", "ORCHESTRATOR_V3", "CONTENT_V3"):
        assert expected in order


def test_an_unknown_target_is_refused() -> None:
    with pytest.raises(FlagGraphError):
        enablement_order(frozenset({"NOT_A_FLAG"}))


# --- rollback blast radius --------------------------------------------------


def test_dependents_show_what_switching_a_flag_off_would_break() -> None:
    dependents = dependents_of("ORCHESTRATOR_V3")
    for expected in ("CONTENT_V3", "PUBLICATION_V6", "ATTRIBUTION_V7", "WHITE_PILOTS_V9", "TELEGRAM_V2"):
        assert expected in dependents


def test_a_leaf_flag_has_no_dependents() -> None:
    assert dependents_of("EXPANSION_V10") == ()


# --- C11 dependency-ordered flag plan, with explicit stop conditions -------


def test_every_declared_flag_carries_a_stop_condition() -> None:
    """A flag added without one fails here, not during a live cutover."""
    for name, spec in FLAG_GRAPH.items():
        assert isinstance(spec.stop_condition, StopCondition), name
        assert spec.stop_condition.check.strip(), f"{name}: empty stop-condition check"
        assert spec.stop_condition.stop_action.strip(), f"{name}: empty stop-condition action"


def test_flag_spec_requires_a_stop_condition_to_construct() -> None:
    with pytest.raises(TypeError):
        FlagSpec(name="X", summary="test")  # type: ignore[call-arg]


def test_rollout_plan_matches_enablement_order() -> None:
    targets = frozenset({"WHITE_PILOTS_V9"})
    plan = rollout_plan(targets)
    assert tuple(step.flag for step in plan) == enablement_order(targets)


def test_rollout_plan_carries_the_stop_condition_for_every_step() -> None:
    plan = rollout_plan(frozenset({"WHITE_PILOTS_V9"}))
    for step in plan:
        assert step.stop_condition is FLAG_GRAPH[step.flag].stop_condition
        assert step.summary == FLAG_GRAPH[step.flag].summary


def test_rollout_plan_rejects_an_unknown_flag_like_enablement_order_does() -> None:
    with pytest.raises(FlagGraphError):
        rollout_plan(frozenset({"NOT_A_FLAG"}))


def test_a_stop_condition_names_a_concrete_env_var_to_flip() -> None:
    """Every stop action must be actionable, not just a description of the
    problem -- it names the exact flag this rollout step controls."""
    for name, spec in FLAG_GRAPH.items():
        assert f"{name}=false" in spec.stop_condition.stop_action, name
