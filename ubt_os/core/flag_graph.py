"""Feature-flag dependency graph and cutover validation.

Eighteen rollout flags gate this system, and `feature_flags` reads them
independently of one another. That is fine while everything is off. It stops
being fine at cutover, where the flags have to be switched on in an order that
nobody has written down — and the failure mode is not a clean error but a
half-migrated system that looks like it started correctly.

This module writes that order down. Each flag declares what it needs: other
flags, environment values, an applied migration. A proposed configuration is
then checked as a whole, and a safe enablement order is derived rather than
remembered.

Two rules are worth stating outright, because both describe outages this
project has already reasoned about in its ADRs:

- **A client must never lead its server.** A dashboard bundle built for a
  boundary the server has not enabled produces a login screen that cannot
  authenticate anyone.
- **A flag that hardens a protocol must not precede the callers it breaks.**
  Rejecting raw-body HMAC before n8n is migrated silently drops every webhook.

The module is provider-neutral and performs no I/O; it inspects a mapping the
caller supplies.
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum


class Severity(StrEnum):
    #: The configuration is unsafe to deploy.
    BLOCKING = "blocking"
    #: Deployable, but someone should have decided this deliberately.
    WARNING = "warning"


@dataclass(frozen=True, slots=True)
class Violation:
    flag: str
    code: str
    detail: str
    severity: Severity = Severity.BLOCKING


@dataclass(frozen=True, slots=True)
class StopCondition:
    """What C11 calls an explicit stop condition for one flag.

    ``check`` names the signal an operator verifies before advancing past
    this flag in the rollout order -- not a precondition `validate` can
    machine-check (those already exist as `requires_*`), but a runtime
    observation nothing in this repository can see from the outside.
    ``stop_action`` says plainly what "stop" means if the check fails: which
    env var to flip back and what that does and does not undo. A rollout
    runbook that says "watch for problems" without naming either is not
    actually a stop condition, it is a hope.
    """

    check: str
    stop_action: str


@dataclass(frozen=True, slots=True)
class FlagSpec:
    """What a flag needs before it may be turned on."""

    name: str
    summary: str
    requires_flags: frozenset[str] = field(default_factory=frozenset)
    requires_env: frozenset[str] = field(default_factory=frozenset)
    requires_https_env: frozenset[str] = field(default_factory=frozenset)
    requires_migration: str | None = None
    #: Flags that must already be on because this one breaks their callers.
    breaks_callers_of: frozenset[str] = field(default_factory=frozenset)
    #: Required, keyword-only: a flag declared without one fails at import
    #: time rather than shipping a rollout step nobody can act on.
    stop_condition: StopCondition = field(kw_only=True)


def _spec(name: str, summary: str, *, stop_condition: StopCondition, **kwargs) -> FlagSpec:
    return FlagSpec(
        name=name,
        summary=summary,
        requires_flags=frozenset(kwargs.get("requires_flags", ())),
        requires_env=frozenset(kwargs.get("requires_env", ())),
        requires_https_env=frozenset(kwargs.get("requires_https_env", ())),
        requires_migration=kwargs.get("requires_migration"),
        breaks_callers_of=frozenset(kwargs.get("breaks_callers_of", ())),
        stop_condition=stop_condition,
    )


#: The declared graph. Every gated flag in the system appears here, so a flag
#: added without a declaration is caught by a test rather than at cutover.
FLAG_GRAPH: dict[str, FlagSpec] = {
    "SECURITY_STRICT_AUTH": _spec(
        "SECURITY_STRICT_AUTH",
        "Default-deny authentication.",
        requires_env=("WEBHOOK_SECRET",),
        stop_condition=StopCondition(
            "Every protected route returns 401 without a valid signature or bearer token; GET /health/live stays public.",
            "Set SECURITY_STRICT_AUTH=false (the documented emergency rollback to open dev behavior) if legitimate n8n or dashboard traffic starts failing auth.",
        ),
    ),
    "NEW_API_ENABLED": _spec(
        "NEW_API_ENABLED",
        "Versioned /api/v1 gateway.",
        requires_flags=("SECURITY_STRICT_AUTH",),
        requires_env=("LEGACY_API_BASE_URL",),
        stop_condition=StopCondition(
            "GET /api/v1/health/live responds, and every legacy unversioned route keeps working unchanged.",
            "Set NEW_API_ENABLED=false. Legacy routes never depend on this flag, so no other rollback step is needed.",
        ),
    ),
    "DASHBOARD_BFF_ENABLED": _spec(
        "DASHBOARD_BFF_ENABLED",
        "Server-side dashboard session boundary.",
        requires_flags=("NEW_API_ENABLED", "SECURITY_STRICT_AUTH"),
        requires_env=("CORS_ALLOW_ORIGINS", "SUPABASE_PUBLISHABLE_KEY", "DASHBOARD_ALLOWED_USER_IDS"),
        requires_https_env=("SUPABASE_URL",),
        stop_condition=StopCondition(
            "POST /api/v1/auth/login succeeds from the exact trusted Origin and issues HttpOnly/Secure/SameSite=Strict cookies.",
            "Set DASHBOARD_BFF_ENABLED=false; the legacy Bearer-token dashboard path keeps working since it was never removed.",
        ),
    ),
    "DASHBOARD_V3": _spec(
        "DASHBOARD_V3",
        "Canonical V3 shell.",
        requires_flags=("NEW_API_ENABLED",),
        stop_condition=StopCondition(
            "The V3 shell loads and authenticates through NEW_API_ENABLED for every role the pilot exercises.",
            "Rebuild and redeploy the dashboard bundle with DASHBOARD_V3=false -- this is a compile-time client flag, so an env change alone does not roll it back.",
        ),
    ),
    "DASHBOARD_V4": _spec(
        "DASHBOARD_V4",
        "Dashboard V4 Core. Compile-time client flag.",
        requires_flags=("NEW_API_ENABLED", "DASHBOARD_BFF_ENABLED"),
        stop_condition=StopCondition(
            "No direct Supabase call, provider credential, control marker or business localStorage key appears in the built bundle (npm run check:bff-bundle).",
            "Rebuild and redeploy with DASHBOARD_V4=false -- also compile-time; the V3 bundle remains the deployed fallback the whole time V4 is being evaluated.",
        ),
    ),
    "RLS_ENFORCED": _spec(
        "RLS_ENFORCED",
        "Row level security deny-by-default.",
        requires_migration="13_enable_rls",
        stop_condition=StopCondition(
            "No query against a protected table returns a row belonging to another tenant, verified against the RLS integration suite on the real deployment.",
            "Set RLS_ENFORCED=false to reopen permissive access; migration 13 itself is not reverted by this flag.",
        ),
    ),
    "ENCRYPTED_TOKENS_V2": _spec(
        "ENCRYPTED_TOKENS_V2",
        "Encrypted integration credentials.",
        requires_env=("INTEGRATION_TOKEN_KEYRING_JSON",),
        requires_migration="14_integration_tokens",
        stop_condition=StopCondition(
            "IntegrationCredentialStore reads succeed for every existing direct_publish_accounts row -- no publisher or A36 sync call fails on a decrypt error.",
            "Set ENCRYPTED_TOKENS_V2=false to restore the legacy plaintext-column fallback path during the parity window.",
        ),
    ),
    "TLS_HSTS_ENABLED": _spec(
        "TLS_HSTS_ENABLED",
        "HSTS on the public edge.",
        requires_flags=("SECURITY_STRICT_AUTH",),
        stop_condition=StopCondition(
            "The public edge serves Strict-Transport-Security and no legitimate client is locked out of a plain-HTTP retry it still needs.",
            "Set TLS_HSTS_ENABLED=false. Already-visited browsers may keep enforcing HTTPS from a cached header for the max-age they received; this is not reversible from the server side alone.",
        ),
    ),
    "WEBHOOK_SIGNATURE_V2": _spec(
        "WEBHOOK_SIGNATURE_V2",
        "Reject raw-body HMAC.",
        requires_flags=("SECURITY_STRICT_AUTH",),
        requires_env=("WEBHOOK_SECRET",),
        breaks_callers_of=("SECURITY_STRICT_AUTH",),
        stop_condition=StopCondition(
            "No legitimate signed n8n webhook is rejected once raw-body HMAC acceptance is refused -- every n8n workflow has been confirmed migrated to timestamped HMAC first.",
            "Set WEBHOOK_SIGNATURE_V2=false to restore raw-body HMAC acceptance alongside signed HMAC during migration.",
        ),
    ),
    "SECURITY_AUDIT_V2": _spec(
        "SECURITY_AUDIT_V2",
        "Append-only audit before privileged mutations.",
        requires_flags=("SECURITY_STRICT_AUTH",),
        requires_migration="15_security_audit",
        stop_condition=StopCondition(
            "Every privileged BFF mutation records its audit intent before the side effect, with no mutation observed to skip the write.",
            "Set SECURITY_AUDIT_V2=false to return to sanitized compatibility log events only; already-recorded audit rows are append-only and are not affected.",
        ),
    ),
    "DOMAIN_V2": _spec(
        "DOMAIN_V2",
        "Canonical tenant-scoped domain routes.",
        requires_flags=("NEW_API_ENABLED", "DASHBOARD_BFF_ENABLED"),
        requires_migration="16_domain_foundation",
        stop_condition=StopCondition(
            "Canonical workspace/project/campaign reads return the same records the legacy vertical_configs path already serves, for every pilot project.",
            "Set DOMAIN_V2=false to hide the Phase 2 domain routes; legacy vertical_configs rows are untouched, since nothing dual-writes yet.",
        ),
    ),
    "ORCHESTRATOR_V3": _spec(
        "ORCHESTRATOR_V3",
        "Policy-aware control plane.",
        requires_flags=("DOMAIN_V2",),
        requires_migration="18_orchestrator_control",
        stop_condition=StopCondition(
            "orchestrator.action jobs claim and execute only while their workspace is not paused, verified by attempting a claim during an active pause.",
            "Set ORCHESTRATOR_V3=false to hide Strategy Lab, Project Thread and the action-proposal control-plane routes.",
        ),
    ),
    "PROJECT_BRAIN_V4": _spec(
        "PROJECT_BRAIN_V4",
        "Bounded Project Brain.",
        requires_flags=("ORCHESTRATOR_V3",),
        requires_migration="19_project_brain",
        stop_condition=StopCondition(
            "Knowledge search and niche-passport reads return only data scoped to the caller's own workspace role.",
            "Set PROJECT_BRAIN_V4=false to hide Project Brain routes; recorded knowledge rows are retained, not deleted.",
        ),
    ),
    "CONTENT_V3": _spec(
        "CONTENT_V3",
        "Immutable content lineage.",
        requires_flags=("ORCHESTRATOR_V3",),
        requires_migration="20_content_v3",
        stop_condition=StopCondition(
            "Produced content artifacts pass the compliance/moderation gate at a rate no worse than the legacy pipeline's, over the pilot's observation window.",
            "Set CONTENT_V3=false to hide the immutable-lineage routes; the legacy content_creator/humanizer/compliance_gate chain is unaffected.",
        ),
    ),
    "PUBLICATION_V6": _spec(
        "PUBLICATION_V6",
        "Confirmed publication fleet.",
        requires_flags=("CONTENT_V3",),
        requires_migration="21_publication_fleet",
        stop_condition=StopCondition(
            "Publications confirm at a per-platform success rate no worse than the legacy social_publisher.py achieves for the same accounts.",
            "Set PUBLICATION_V6=false to hide the confirmed-publication fleet routes; legacy direct publishing keeps running unaffected.",
        ),
    ),
    "ATTRIBUTION_V7": _spec(
        "ATTRIBUTION_V7",
        "First-party attribution and economics.",
        requires_flags=("PUBLICATION_V6",),
        requires_migration="22_attribution_economics",
        stop_condition=StopCondition(
            "attribution_unknown's share of leads is stable or improves relative to the legacy attribution-window logic it replaces.",
            "Set ATTRIBUTION_V7=false to hide first-party attribution and economics routes; no legacy revenue tracking depends on this flag.",
        ),
    ),
    "TELEGRAM_V2": _spec(
        "TELEGRAM_V2",
        "Context-safe Telegram reporting.",
        requires_flags=("ORCHESTRATOR_V3", "SECURITY_AUDIT_V2"),
        requires_migration="23_telegram_dashboard",
        stop_condition=StopCondition(
            "Telegram reports render without leaking a control marker or an unredacted secret, verified against the context-safety test suite on real output.",
            "Set TELEGRAM_V2=false to revert to the legacy Telegram alerting path.",
        ),
    ),
    "WHITE_PILOTS_V9": _spec(
        "WHITE_PILOTS_V9",
        "Evidence-backed white pilots.",
        requires_flags=("ATTRIBUTION_V7",),
        requires_migration="24_white_pilot",
        stop_condition=StopCondition(
            "evaluate_white_pilot_v9's seven-check gate stays real for both pilots -- no fixture, test click, or synthetic lead is ever observed satisfying a canary.",
            "Set WHITE_PILOTS_V9=false to block the runtime rollout; the schema stays applied (deploy/24_white_pilot_canaries.rollback.sql provides the separate empty-only schema compensation if that is also needed).",
        ),
    ),
    "EXPANSION_V10": _spec(
        "EXPANSION_V10",
        "Controlled expansion and SaaS hardening.",
        requires_flags=("WHITE_PILOTS_V9",),
        requires_migration="25_expansion",
        stop_condition=StopCondition(
            "No plan, quota or entitlement check is ever observed bypassed for a workspace already at its limit.",
            "Set EXPANSION_V10=false to hide expansion routes; workspaces already provisioned keep their existing data.",
        ),
    ),
}

#: Client bundles are built ahead of time, so they cannot discover at runtime
#: that their server boundary is missing.
CLIENT_FLAGS = frozenset({"DASHBOARD_V3", "DASHBOARD_V4"})


class FlagGraphError(ValueError):
    """Raised when the declared graph itself is malformed."""


def _enabled_names(enabled: Mapping[str, bool]) -> set[str]:
    return {name for name, value in enabled.items() if value}


def validate(
    enabled: Mapping[str, bool],
    *,
    environment: Mapping[str, str] | None = None,
    applied_migrations: frozenset[str] | None = None,
) -> tuple[Violation, ...]:
    """Check a whole proposed configuration, not one flag at a time."""
    env = environment or {}
    migrations = applied_migrations or frozenset()
    on = _enabled_names(enabled)
    violations: list[Violation] = []

    for name in sorted(on):
        spec = FLAG_GRAPH.get(name)
        if spec is None:
            violations.append(Violation(name, "undeclared_flag", "flag is not in the dependency graph"))
            continue

        for required in sorted(spec.requires_flags - on):
            severity = Severity.BLOCKING
            detail = f"requires {required}"
            if name in CLIENT_FLAGS:
                detail = f"client bundle would lead its server: requires {required}"
            violations.append(Violation(name, "missing_required_flag", detail, severity))

        for variable in sorted(spec.requires_env):
            if not str(env.get(variable, "")).strip():
                violations.append(Violation(name, "missing_env", f"requires {variable}"))

        for variable in sorted(spec.requires_https_env):
            value = str(env.get(variable, "")).strip()
            if not value:
                violations.append(Violation(name, "missing_env", f"requires {variable}"))
            elif not value.startswith("https://"):
                violations.append(Violation(name, "insecure_env", f"{variable} must be https"))

        if spec.requires_migration and spec.requires_migration not in migrations:
            violations.append(
                Violation(name, "missing_migration", f"requires migration {spec.requires_migration}")
            )

        for caller_flag in sorted(spec.breaks_callers_of - on):
            violations.append(
                Violation(
                    name,
                    "breaks_callers",
                    f"hardens a protocol whose callers depend on {caller_flag}",
                )
            )

    return tuple(violations)


def is_safe(
    enabled: Mapping[str, bool],
    *,
    environment: Mapping[str, str] | None = None,
    applied_migrations: frozenset[str] | None = None,
) -> bool:
    return not any(
        item.severity is Severity.BLOCKING
        for item in validate(enabled, environment=environment, applied_migrations=applied_migrations)
    )


def enablement_order(targets: frozenset[str]) -> tuple[str, ...]:
    """Derive the order in which the targets and their prerequisites go on.

    Deriving beats remembering: a cutover runbook that lists an order by hand
    goes stale the moment a flag gains a dependency.
    """
    unknown = targets - set(FLAG_GRAPH)
    if unknown:
        raise FlagGraphError(f"unknown flags: {', '.join(sorted(unknown))}")

    needed: set[str] = set()
    stack = list(targets)
    while stack:
        name = stack.pop()
        if name in needed:
            continue
        needed.add(name)
        stack.extend(FLAG_GRAPH[name].requires_flags)

    ordered: list[str] = []
    placed: set[str] = set()
    # deterministic insertion: repeatedly take every flag whose prerequisites
    # are already placed, in name order
    while len(placed) < len(needed):
        ready = sorted(
            name for name in needed if name not in placed and FLAG_GRAPH[name].requires_flags <= placed
        )
        if not ready:
            raise FlagGraphError(f"cycle among: {', '.join(sorted(needed - placed))}")
        ordered.extend(ready)
        placed.update(ready)
    return tuple(ordered)


@dataclass(frozen=True, slots=True)
class RolloutStep:
    """One flag's place in an ordered cutover plan."""

    flag: str
    summary: str
    stop_condition: StopCondition


def rollout_plan(targets: frozenset[str]) -> tuple[RolloutStep, ...]:
    """C11's dependency-ordered flag plan, with the stop condition each step
    requires named explicitly rather than left to be remembered during a live
    cutover.

    Builds directly on :func:`enablement_order`, which already derives the
    safe sequence from the declared graph; this only attaches each step's
    `FlagSpec.stop_condition` to the ordered flag name. Every entry in
    `FLAG_GRAPH` carries one -- `_spec` takes it as a required keyword
    argument, so a flag declared without one fails at import time rather
    than shipping a plan step nobody can act on.
    """
    return tuple(
        RolloutStep(flag=name, summary=FLAG_GRAPH[name].summary, stop_condition=FLAG_GRAPH[name].stop_condition)
        for name in enablement_order(targets)
    )


def dependents_of(flag: str) -> tuple[str, ...]:
    """Everything that would break if this flag were switched off."""
    direct = {name for name, spec in FLAG_GRAPH.items() if flag in spec.requires_flags}
    resolved: set[str] = set()
    stack = list(direct)
    while stack:
        name = stack.pop()
        if name in resolved:
            continue
        resolved.add(name)
        stack.extend(item for item, spec in FLAG_GRAPH.items() if name in spec.requires_flags)
    return tuple(sorted(resolved))
