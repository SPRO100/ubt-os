"""Failure model and observability contract.

Canonical v3 §13.4 defines integration maturity and states the rule this
module exists to enforce: *наличие клиента в коде не означает status STABLE*.
Code that can call a provider proves only that the call compiles. Maturity is
therefore declared with evidence, never inferred from the presence of an
adapter, and an undeclared integration is `EXPERIMENTAL` rather than assumed
good.

§21 asks for graceful degradation. Graceful is not the same as silent: a
dependency that fails must either be degraded along a path someone chose in
advance, or must fail closed. A component that quietly carries on with a dead
dependency has not degraded gracefully, it has started lying.

The module is provider-neutral and performs no I/O. It names no metrics
backend: an observation is a value a caller may export however it likes.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum

from ubt_os.secret_patterns import redact


class Maturity(StrEnum):
    """§13.4. Ordered from least to most trusted."""

    EXPERIMENTAL = "experimental"
    CANARY = "canary"
    STABLE = "stable"
    DEGRADED = "degraded"
    DISABLED = "disabled"


#: Maturities a caller may route production traffic to.
PRODUCTION_READY = frozenset({Maturity.STABLE, Maturity.CANARY})

#: Promotion beyond this needs recorded evidence, not a declaration.
_EVIDENCE_REQUIRED = frozenset({Maturity.CANARY, Maturity.STABLE})


class DependencyState(StrEnum):
    HEALTHY = "healthy"
    DEGRADED = "degraded"
    UNAVAILABLE = "unavailable"
    #: Nothing was reported. Distinct from healthy on purpose.
    UNKNOWN = "unknown"


class DegradationPolicy(StrEnum):
    """What a component does when a dependency is not healthy."""

    FAIL_CLOSED = "fail_closed"
    DEGRADE = "degrade"


class FailureClass(StrEnum):
    TRANSIENT = "transient"
    DEPENDENCY = "dependency"
    CONTRACT = "contract"
    AUTHORIZATION = "authorization"
    POLICY = "policy"
    INTERNAL = "internal"


#: Only these are worth retrying. Retrying a contract or authorization failure
#: repeats the same rejection and hides the real cause behind attempt counts.
RETRYABLE_CLASSES = frozenset({FailureClass.TRANSIENT, FailureClass.DEPENDENCY})


class MaturityRejected(ValueError):
    """Raised when a maturity claim is not supported by evidence."""


@dataclass(frozen=True, slots=True)
class MaturityEvidence:
    """What was actually observed, not what someone intends to observe."""

    verified_at_tick: int
    successful_operations: int
    observed_failures: int
    runtime_verified: bool

    def supports(self, maturity: Maturity) -> bool:
        if maturity not in _EVIDENCE_REQUIRED:
            return True
        if not self.runtime_verified or self.successful_operations <= 0:
            return False
        return maturity is not Maturity.STABLE or self.observed_failures == 0


@dataclass(frozen=True, slots=True)
class IntegrationStatus:
    integration: str
    maturity: Maturity
    reason: str | None = None

    @property
    def may_take_production_traffic(self) -> bool:
        return self.maturity in PRODUCTION_READY


class IntegrationMaturityRegistry:
    """Declared maturity per integration, defaulting to the least trusted.

    An integration nobody declared is `EXPERIMENTAL`. That is the whole point
    of §13.4: an adapter appearing in the tree must not quietly become a
    dependency production traffic is routed to.
    """

    def __init__(self) -> None:
        self._declared: dict[str, IntegrationStatus] = {}

    def declare(
        self,
        integration: str,
        maturity: Maturity,
        *,
        evidence: MaturityEvidence | None = None,
        reason: str | None = None,
    ) -> IntegrationStatus:
        key = integration.strip().lower()
        if not key:
            raise MaturityRejected("integration name is required")
        if maturity in _EVIDENCE_REQUIRED:
            if evidence is None:
                raise MaturityRejected(f"{maturity} requires recorded evidence")
            if not evidence.supports(maturity):
                raise MaturityRejected(f"recorded evidence does not support {maturity}")
        status = IntegrationStatus(key, maturity, redact(reason) if reason else None)
        self._declared[key] = status
        return status

    def status(self, integration: str) -> IntegrationStatus:
        key = integration.strip().lower()
        return self._declared.get(
            key,
            IntegrationStatus(key, Maturity.EXPERIMENTAL, "not_declared"),
        )

    def declared(self) -> tuple[str, ...]:
        return tuple(sorted(self._declared))


@dataclass(frozen=True, slots=True)
class Failure:
    """A normalized failure. The message is redacted at construction."""

    failure_class: FailureClass
    code: str
    message: str
    dependency: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "message", redact(self.message)[:500])

    @property
    def retryable(self) -> bool:
        return self.failure_class in RETRYABLE_CLASSES


@dataclass(frozen=True, slots=True)
class Observation:
    """One component's state, in a form any exporter can render."""

    component: str
    state: DependencyState
    dependencies: tuple[tuple[str, DependencyState], ...] = ()
    last_failure: Failure | None = None
    degraded_reasons: tuple[str, ...] = ()

    @property
    def serving(self) -> bool:
        return self.state in {DependencyState.HEALTHY, DependencyState.DEGRADED}


@dataclass(slots=True)
class ComponentContract:
    """How one component behaves when its dependencies are not healthy."""

    component: str
    required: frozenset[str] = field(default_factory=frozenset)
    optional: frozenset[str] = field(default_factory=frozenset)
    policy: DegradationPolicy = DegradationPolicy.FAIL_CLOSED

    def observe(self, reported: dict[str, DependencyState]) -> Observation:
        """Resolve component state from whatever the dependencies reported.

        An unreported dependency is `UNKNOWN`, and unknown is never treated as
        healthy: a component cannot claim to be serving on the strength of a
        dependency that said nothing.
        """
        states: list[tuple[str, DependencyState]] = []
        for name in sorted(self.required | self.optional):
            states.append((name, reported.get(name, DependencyState.UNKNOWN)))

        reasons: list[str] = []
        required_broken = [
            name for name in sorted(self.required) if reported.get(name, DependencyState.UNKNOWN) is not DependencyState.HEALTHY
        ]
        optional_broken = [
            name for name in sorted(self.optional) if reported.get(name, DependencyState.UNKNOWN) is not DependencyState.HEALTHY
        ]

        if required_broken:
            reasons.extend(f"required:{name}" for name in required_broken)
            state = (
                DependencyState.DEGRADED
                if self.policy is DegradationPolicy.DEGRADE
                else DependencyState.UNAVAILABLE
            )
        elif optional_broken:
            # an optional dependency never takes a component down, but it must
            # not disappear from the picture either
            reasons.extend(f"optional:{name}" for name in optional_broken)
            state = DependencyState.DEGRADED
        else:
            state = DependencyState.HEALTHY

        return Observation(
            component=self.component,
            state=state,
            dependencies=tuple(states),
            degraded_reasons=tuple(reasons),
        )
