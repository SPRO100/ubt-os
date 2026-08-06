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


def _spec(name: str, summary: str, **kwargs) -> FlagSpec:
    return FlagSpec(
        name=name,
        summary=summary,
        requires_flags=frozenset(kwargs.get("requires_flags", ())),
        requires_env=frozenset(kwargs.get("requires_env", ())),
        requires_https_env=frozenset(kwargs.get("requires_https_env", ())),
        requires_migration=kwargs.get("requires_migration"),
        breaks_callers_of=frozenset(kwargs.get("breaks_callers_of", ())),
    )


#: The declared graph. Every gated flag in the system appears here, so a flag
#: added without a declaration is caught by a test rather than at cutover.
FLAG_GRAPH: dict[str, FlagSpec] = {
    "SECURITY_STRICT_AUTH": _spec(
        "SECURITY_STRICT_AUTH",
        "Default-deny authentication.",
        requires_env=("WEBHOOK_SECRET",),
    ),
    "NEW_API_ENABLED": _spec(
        "NEW_API_ENABLED",
        "Versioned /api/v1 gateway.",
        requires_flags=("SECURITY_STRICT_AUTH",),
        requires_env=("LEGACY_API_BASE_URL",),
    ),
    "DASHBOARD_BFF_ENABLED": _spec(
        "DASHBOARD_BFF_ENABLED",
        "Server-side dashboard session boundary.",
        requires_flags=("NEW_API_ENABLED", "SECURITY_STRICT_AUTH"),
        requires_env=("CORS_ALLOW_ORIGINS", "SUPABASE_PUBLISHABLE_KEY", "DASHBOARD_ALLOWED_USER_IDS"),
        requires_https_env=("SUPABASE_URL",),
    ),
    "DASHBOARD_V3": _spec("DASHBOARD_V3", "Canonical V3 shell.", requires_flags=("NEW_API_ENABLED",)),
    "DASHBOARD_V4": _spec(
        "DASHBOARD_V4",
        "Dashboard V4 Core. Compile-time client flag.",
        requires_flags=("NEW_API_ENABLED", "DASHBOARD_BFF_ENABLED"),
    ),
    "RLS_ENFORCED": _spec("RLS_ENFORCED", "Row level security deny-by-default.", requires_migration="13_enable_rls"),
    "ENCRYPTED_TOKENS_V2": _spec(
        "ENCRYPTED_TOKENS_V2",
        "Encrypted integration credentials.",
        requires_env=("INTEGRATION_TOKEN_KEYRING_JSON",),
        requires_migration="14_integration_tokens",
    ),
    "TLS_HSTS_ENABLED": _spec("TLS_HSTS_ENABLED", "HSTS on the public edge.", requires_flags=("SECURITY_STRICT_AUTH",)),
    "WEBHOOK_SIGNATURE_V2": _spec(
        "WEBHOOK_SIGNATURE_V2",
        "Reject raw-body HMAC.",
        requires_flags=("SECURITY_STRICT_AUTH",),
        requires_env=("WEBHOOK_SECRET",),
        breaks_callers_of=("SECURITY_STRICT_AUTH",),
    ),
    "SECURITY_AUDIT_V2": _spec(
        "SECURITY_AUDIT_V2",
        "Append-only audit before privileged mutations.",
        requires_flags=("SECURITY_STRICT_AUTH",),
        requires_migration="15_security_audit",
    ),
    "DOMAIN_V2": _spec(
        "DOMAIN_V2",
        "Canonical tenant-scoped domain routes.",
        requires_flags=("NEW_API_ENABLED", "DASHBOARD_BFF_ENABLED"),
        requires_migration="16_domain_foundation",
    ),
    "ORCHESTRATOR_V3": _spec(
        "ORCHESTRATOR_V3",
        "Policy-aware control plane.",
        requires_flags=("DOMAIN_V2",),
        requires_migration="18_orchestrator_control",
    ),
    "PROJECT_BRAIN_V4": _spec(
        "PROJECT_BRAIN_V4",
        "Bounded Project Brain.",
        requires_flags=("ORCHESTRATOR_V3",),
        requires_migration="19_project_brain",
    ),
    "CONTENT_V3": _spec(
        "CONTENT_V3",
        "Immutable content lineage.",
        requires_flags=("ORCHESTRATOR_V3",),
        requires_migration="20_content_v3",
    ),
    "PUBLICATION_V6": _spec(
        "PUBLICATION_V6",
        "Confirmed publication fleet.",
        requires_flags=("CONTENT_V3",),
        requires_migration="21_publication_fleet",
    ),
    "ATTRIBUTION_V7": _spec(
        "ATTRIBUTION_V7",
        "First-party attribution and economics.",
        requires_flags=("PUBLICATION_V6",),
        requires_migration="22_attribution_economics",
    ),
    "TELEGRAM_V2": _spec(
        "TELEGRAM_V2",
        "Context-safe Telegram reporting.",
        requires_flags=("ORCHESTRATOR_V3", "SECURITY_AUDIT_V2"),
        requires_migration="23_telegram_dashboard",
    ),
    "WHITE_PILOTS_V9": _spec(
        "WHITE_PILOTS_V9",
        "Evidence-backed white pilots.",
        requires_flags=("ATTRIBUTION_V7",),
        requires_migration="24_white_pilot",
    ),
    "EXPANSION_V10": _spec(
        "EXPANSION_V10",
        "Controlled expansion and SaaS hardening.",
        requires_flags=("WHITE_PILOTS_V9",),
        requires_migration="25_expansion",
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
