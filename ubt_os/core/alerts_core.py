"""Alert core — transport-neutral operational alerting.

Canonical v3 §18.3 fixes the nine alert kinds this module may raise. Two rules
from the same specification shape it:

- an alert must carry an understandable reason (§18.3 gate). An alert with no
  reason is not raised at all, because an alert nobody can act on is noise
  that trains an operator to ignore the channel.
- sensitive tokens never reach a message (§18.5). Redaction happens when the
  alert is built, not at the sink, so a secret cannot leak through a sink that
  forgot to scrub.

The module names no transport and no delivery client, and performs no I/O or
scheduling; a sink receives finished, already-redacted alerts through a port.
A test asserts that no transport name appears in this file at all.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field, replace
from enum import StrEnum
from typing import Protocol

from ubt_os.api.money_contracts import Money, compare_costs
from ubt_os.core.control_surfaces_core import MAX_IDENTIFIER_LENGTH


class AlertKind(StrEnum):
    """Closed set from canonical v3 §18.3."""

    AUTO_PAUSE = "auto_pause"
    AUTH_FAILURE = "auth_failure"
    PUBLISH_FAILURE = "publish_failure"
    BUDGET_THRESHOLD = "budget_threshold"
    CONVERSION_ANOMALY = "conversion_anomaly"
    SOURCE_CHANGE = "source_change"
    POLICY_CONFLICT = "policy_conflict"
    LEARNING_CRITICAL = "learning_critical"
    BACKUP_FAILURE = "backup_failure"


class AlertSeverity(StrEnum):
    INFO = "info"
    WARNING = "warning"
    CRITICAL = "critical"


class DeliveryClass(StrEnum):
    """How urgently an alert should reach a human, not through what."""

    IMMEDIATE = "immediate"
    DIGEST = "digest"
    SUPPRESSED = "suppressed"


#: Kinds that always page a human, regardless of the severity a caller passed.
_ALWAYS_IMMEDIATE = frozenset(
    {AlertKind.AUTO_PAUSE, AlertKind.AUTH_FAILURE, AlertKind.BACKUP_FAILURE, AlertKind.POLICY_CONFLICT}
)

_REDACTIONS: tuple[tuple[re.Pattern[str], str], ...] = (
    # order matters: URL credentials before the generic key/value rule
    (re.compile(r"([a-z][a-z0-9+.-]*://)[^\s/@:]+:[^\s/@]+@"), r"\1[redacted]@"),
    (re.compile(r"\bBearer\s+[A-Za-z0-9._~+/=-]+", re.IGNORECASE), "Bearer [redacted]"),
    (re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]+"), "[redacted-jwt]"),
    (re.compile(r"\b(?:sk|pk|rk|sb)[_-][A-Za-z0-9_-]{12,}"), "[redacted-key]"),
    (
        re.compile(
            r"\b([A-Za-z_]*(?:token|secret|password|passwd|api[_-]?key|apikey|authorization)[A-Za-z_]*)"
            r"\s*[=:]\s*\"?'?([^\s\"',;]+)",
            re.IGNORECASE,
        ),
        r"\1=[redacted]",
    ),
    # long opaque blobs are treated as credentials even when unlabelled
    (re.compile(r"\b[A-Fa-f0-9]{32,}\b"), "[redacted-digest]"),
)

MAX_REASON_LENGTH = 500
MAX_DETAIL_LENGTH = 2000

_PLACEHOLDER = re.compile(r"\[redacted[a-z-]*\]", re.IGNORECASE)
_CREDENTIAL_LABEL = re.compile(
    r"\b(?:bearer|tokens?|secrets?|passwo?rds?|passwd|api[_-]?keys?|apikey|authorization|keys?|jwt|digest)\b",
    re.IGNORECASE,
)
_MEANINGLESS = re.compile(r"[\W_]+", re.UNICODE)


def redact(text: str) -> str:
    """Strip anything that looks like a credential from operator-facing text."""
    cleaned = text
    for pattern, replacement in _REDACTIONS:
        cleaned = pattern.sub(replacement, cleaned)
    return cleaned


def _carries_meaning(reason: str) -> bool:
    """Is anything left once the secret and its label are taken away?

    A reason such as ``Bearer [redacted]`` survives redaction and survives an
    emptiness check, yet tells an operator nothing about what went wrong. The
    §18.3 gate asks for an understandable reason, so a reason made only of a
    credential and its label is not one.
    """
    remainder = _PLACEHOLDER.sub(" ", reason)
    remainder = _CREDENTIAL_LABEL.sub(" ", remainder)
    return bool(_MEANINGLESS.sub("", remainder))


class AlertRejected(ValueError):
    """Raised when an alert could not be built honestly."""


@dataclass(frozen=True, slots=True)
class Alert:
    kind: AlertKind
    severity: AlertSeverity
    workspace_id: str
    reason: str
    project_id: str | None = None
    detail: str = ""
    occurrence: int = 1
    delivery: DeliveryClass = DeliveryClass.DIGEST
    uncertainty: tuple[str, ...] = ()

    @property
    def fingerprint(self) -> str:
        """Identity for deduplication: same problem, same place."""
        raw = f"{self.kind}|{self.workspace_id}|{self.project_id or ''}|{self.reason}"
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


class AlertSinkPort(Protocol):
    """A delivery boundary. The core never learns what is behind it."""

    def emit(self, alert: Alert) -> None: ...


@dataclass(slots=True)
class _Window:
    first_seen_tick: int
    count: int = 1


class AlertCore:
    """Build, redact, deduplicate and classify alerts.

    Time is supplied as a monotonic integer tick by the caller rather than
    read from a clock, so behavior is deterministic and the core stays free of
    I/O.
    """

    def __init__(self, *, dedupe_window_ticks: int = 3600) -> None:
        if dedupe_window_ticks < 0:
            raise ValueError("dedupe window must not be negative")
        self._window = dedupe_window_ticks
        self._seen: dict[str, _Window] = {}
        self._sinks: list[AlertSinkPort] = []

    def register_sink(self, sink: AlertSinkPort) -> None:
        self._sinks.append(sink)

    @staticmethod
    def _classify(kind: AlertKind, severity: AlertSeverity) -> DeliveryClass:
        if kind in _ALWAYS_IMMEDIATE or severity == AlertSeverity.CRITICAL:
            return DeliveryClass.IMMEDIATE
        return DeliveryClass.DIGEST

    def build(
        self,
        *,
        kind: AlertKind,
        severity: AlertSeverity,
        workspace_id: str,
        reason: str,
        project_id: str | None = None,
        detail: str = "",
        uncertainty: tuple[str, ...] = (),
    ) -> Alert:
        if not isinstance(kind, AlertKind):
            raise AlertRejected("alert kind is not registered")
        cleaned_reason = redact(reason or "").strip()
        # §18.3 gate: an alert must say why it fired, and must still say it
        # after redaction has removed whatever it was carrying
        if not cleaned_reason or not _carries_meaning(cleaned_reason):
            raise AlertRejected("alert requires an understandable reason")
        if not workspace_id or len(workspace_id) > MAX_IDENTIFIER_LENGTH:
            raise AlertRejected("alert workspace identifier is invalid")
        if project_id is not None and (not project_id or len(project_id) > MAX_IDENTIFIER_LENGTH):
            raise AlertRejected("alert project identifier is invalid")
        return Alert(
            kind=kind,
            severity=severity,
            workspace_id=workspace_id,
            reason=cleaned_reason[:MAX_REASON_LENGTH],
            project_id=project_id,
            detail=redact(detail or "")[:MAX_DETAIL_LENGTH],
            delivery=self._classify(kind, severity),
            uncertainty=tuple(uncertainty),
        )

    def raise_alert(self, alert: Alert, *, tick: int) -> Alert:
        """Deduplicate, then hand the alert to every registered sink.

        A repeat inside the window is returned as `SUPPRESSED` with a running
        occurrence count instead of being delivered again — an alert storm
        buries the one line that mattered.
        """
        fingerprint = alert.fingerprint
        window = self._seen.get(fingerprint)
        if window is not None and tick - window.first_seen_tick < self._window:
            window.count += 1
            return replace(alert, occurrence=window.count, delivery=DeliveryClass.SUPPRESSED)
        self._seen[fingerprint] = _Window(first_seen_tick=tick)
        for sink in self._sinks:
            sink.emit(alert)
        return alert

    def budget_threshold_alert(
        self,
        *,
        workspace_id: str,
        project_id: str,
        spent: Money,
        threshold: Money,
    ) -> Alert | None:
        """Raise only on a real breach, and never invent an exchange rate.

        A spend that cannot be compared to the threshold is reported as an
        alert carrying explicit uncertainty rather than being silently treated
        as under budget.
        """
        comparison = compare_costs(threshold, spent)
        if not comparison.comparable:
            return self.build(
                kind=AlertKind.BUDGET_THRESHOLD,
                severity=AlertSeverity.WARNING,
                workspace_id=workspace_id,
                project_id=project_id,
                reason=f"Расход в {spent.currency} нельзя сравнить с порогом в {threshold.currency} без подтверждённого курса.",
                uncertainty=comparison.uncertainty or ("mixed_currency_requires_exchange_rate",),
            )
        if comparison.cost_score is None or comparison.cost_score <= 0:
            return None
        return self.build(
            kind=AlertKind.BUDGET_THRESHOLD,
            severity=AlertSeverity.CRITICAL,
            workspace_id=workspace_id,
            project_id=project_id,
            reason=f"Расход превысил порог бюджета в {threshold.currency}.",
        )


@dataclass(slots=True)
class RecordingAlertSink:
    """Deterministic test-only sink; it performs no delivery."""

    workspace_id: str | None = None
    project_id: str | None = None
    received: list[Alert] = field(default_factory=list)

    def emit(self, alert: Alert) -> None:
        if self.workspace_id is not None and alert.workspace_id != self.workspace_id:
            return
        if self.project_id is not None and alert.project_id != self.project_id:
            return
        self.received.append(alert)
