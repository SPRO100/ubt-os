"""Alert core.

The rules under test come from canonical v3 §18.3 (the nine alert kinds and
the "an alert carries an understandable reason" gate) and §18.5 (sensitive
tokens never reach a message).
"""
from __future__ import annotations

import pytest

from ubt_os.api.money_contracts import Money
from ubt_os.core.alerts_core import (
    AlertCore,
    AlertKind,
    AlertRejected,
    AlertSeverity,
    DeliveryClass,
    RecordingAlertSink,
    redact,
)


def _core(window: int = 100) -> tuple[AlertCore, RecordingAlertSink]:
    core = AlertCore(dedupe_window_ticks=window)
    sink = RecordingAlertSink()
    core.register_sink(sink)
    return core, sink


def _build(core: AlertCore, **overrides):
    payload = {
        "kind": AlertKind.PUBLISH_FAILURE,
        "severity": AlertSeverity.WARNING,
        "workspace_id": "workspace-a",
        "project_id": "project-a",
        "reason": "Публикация не прошла три раза подряд.",
    }
    payload.update(overrides)
    return core.build(**payload)


# --- closed kind set --------------------------------------------------------


def test_alert_kinds_match_the_canonical_nine() -> None:
    assert {kind.value for kind in AlertKind} == {
        "auto_pause",
        "auth_failure",
        "publish_failure",
        "budget_threshold",
        "conversion_anomaly",
        "source_change",
        "policy_conflict",
        "learning_critical",
        "backup_failure",
    }


def test_an_unregistered_kind_is_refused() -> None:
    core, _ = _core()
    with pytest.raises(AlertRejected):
        core.build(
            kind="disk_on_fire",  # type: ignore[arg-type]
            severity=AlertSeverity.CRITICAL,
            workspace_id="workspace-a",
            reason="что-то",
        )


# --- an alert must say why it fired -----------------------------------------


@pytest.mark.parametrize("reason", ["", "   ", "\n\t"])
def test_alert_without_a_reason_is_never_raised(reason: str) -> None:
    core, _ = _core()
    with pytest.raises(AlertRejected):
        _build(core, reason=reason)


def test_reason_that_is_only_a_secret_becomes_empty_and_is_refused() -> None:
    """Redaction must not be able to produce a reasonless alert."""
    core, _ = _core()
    with pytest.raises(AlertRejected):
        _build(core, reason="Bearer abcdefghijklmnop")


@pytest.mark.parametrize(
    "reason",
    [
        "Бэкап упал.",
        "Auto-pause.",
        "Публикация не прошла: token=supersecretvalue",
        "Ключ протух, api_key: 9f8e7d6c5b4a3210",
    ],
)
def test_a_terse_but_real_reason_still_passes(reason: str) -> None:
    """The meaningful-reason rule must not swallow legitimate short reasons."""
    core, _ = _core()
    assert _build(core, reason=reason).reason


def test_invalid_identifiers_are_refused() -> None:
    core, _ = _core()
    with pytest.raises(AlertRejected):
        _build(core, workspace_id="")
    with pytest.raises(AlertRejected):
        _build(core, project_id="p" * 300)


# --- sensitive tokens never reach a message ---------------------------------


@pytest.mark.parametrize(
    ("raw", "leaked"),
    [
        ("сбой, Bearer abc123DEF456ghi789", "abc123DEF456ghi789"),
        ("ключ sk_live_0123456789abcdef", "sk_live_0123456789abcdef"),  # secret-scan: allow — redaction fixture
        ("supabase sb_secret_abcdefghijklmno", "sb_secret_abcdefghijklmno"),
        ("token=hunter2secret", "hunter2secret"),
        ("api_key: 9f8e7d6c5b4a3210", "9f8e7d6c5b4a3210"),
        ("password='p@ssw0rd'", "p@ssw0rd"),  # secret-scan: allow — redaction fixture
        ("postgres://user:pa55word@db.internal/x", "pa55word"),  # secret-scan: allow — redaction fixture
        (
            "jwt eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.dozjgNryP4J3jVmNHl0w5N_XgL0n3I9PlFUP0THsR8U",  # secret-scan: allow — redaction fixture
            "dozjgNryP4J3jVmNHl0w5N_XgL0n3I9PlFUP0THsR8U",
        ),
        ("digest 0123456789abcdef0123456789abcdef", "0123456789abcdef0123456789abcdef"),
    ],
)
def test_credentials_are_redacted(raw: str, leaked: str) -> None:
    assert leaked not in redact(raw)


def test_redaction_happens_when_the_alert_is_built_not_at_the_sink() -> None:
    core, sink = _core()
    alert = _build(core, reason="Аутентификация упала, token=supersecretvalue", detail="Bearer abcdefghijklmnop")
    core.raise_alert(alert, tick=0)
    delivered = sink.received[0]
    assert "supersecretvalue" not in delivered.reason
    assert "abcdefghijklmnop" not in delivered.detail
    assert "[redacted]" in delivered.reason


def test_redaction_keeps_the_operator_facing_meaning() -> None:
    cleaned = redact("Публикация не прошла: token=abc123xyz789")
    assert "Публикация не прошла" in cleaned


def test_reason_and_detail_are_bounded() -> None:
    core, _ = _core()
    alert = _build(core, reason="я" * 5000, detail="д" * 9000)
    assert len(alert.reason) == 500
    assert len(alert.detail) == 2000


# --- deduplication ----------------------------------------------------------


def test_repeat_inside_the_window_is_suppressed_with_a_count() -> None:
    core, sink = _core(window=100)
    first = core.raise_alert(_build(core), tick=0)
    second = core.raise_alert(_build(core), tick=10)
    third = core.raise_alert(_build(core), tick=20)
    assert first.delivery == DeliveryClass.IMMEDIATE or first.delivery == DeliveryClass.DIGEST
    assert second.delivery == DeliveryClass.SUPPRESSED and second.occurrence == 2
    assert third.occurrence == 3
    # the storm reached the sink exactly once
    assert len(sink.received) == 1


def test_the_same_problem_fires_again_after_the_window() -> None:
    core, sink = _core(window=100)
    core.raise_alert(_build(core), tick=0)
    core.raise_alert(_build(core), tick=150)
    assert len(sink.received) == 2


def test_a_different_project_is_a_different_alert() -> None:
    core, sink = _core()
    core.raise_alert(_build(core, project_id="project-a"), tick=0)
    core.raise_alert(_build(core, project_id="project-b"), tick=0)
    assert len(sink.received) == 2


def test_a_different_reason_is_a_different_alert() -> None:
    core, sink = _core()
    core.raise_alert(_build(core, reason="Первая причина."), tick=0)
    core.raise_alert(_build(core, reason="Вторая причина."), tick=0)
    assert len(sink.received) == 2


# --- delivery classification ------------------------------------------------


@pytest.mark.parametrize(
    "kind",
    [AlertKind.AUTO_PAUSE, AlertKind.AUTH_FAILURE, AlertKind.BACKUP_FAILURE, AlertKind.POLICY_CONFLICT],
)
def test_these_kinds_always_page_a_human(kind: AlertKind) -> None:
    core, _ = _core()
    alert = _build(core, kind=kind, severity=AlertSeverity.INFO)
    assert alert.delivery == DeliveryClass.IMMEDIATE


def test_critical_severity_escalates_any_kind() -> None:
    core, _ = _core()
    assert _build(core, severity=AlertSeverity.CRITICAL).delivery == DeliveryClass.IMMEDIATE
    assert _build(core, severity=AlertSeverity.WARNING).delivery == DeliveryClass.DIGEST


def test_the_core_names_no_transport() -> None:
    from pathlib import Path

    source = Path("ubt_os/core/alerts_core.py").read_text(encoding="utf-8")
    for vendor in ("telegram", "slack", "smtp", "webhook", "twilio", "requests", "httpx"):
        assert vendor not in source.lower()


# --- budget thresholds ------------------------------------------------------


def test_spend_under_the_threshold_raises_nothing() -> None:
    core, _ = _core()
    result = core.budget_threshold_alert(
        workspace_id="workspace-a",
        project_id="project-a",
        spent=Money(amount=50, scale=0, currency="USD"),
        threshold=Money(amount=100, scale=0, currency="USD"),
    )
    assert result is None


def test_spend_above_the_threshold_is_critical() -> None:
    core, _ = _core()
    result = core.budget_threshold_alert(
        workspace_id="workspace-a",
        project_id="project-a",
        spent=Money(amount=101, scale=0, currency="USD"),
        threshold=Money(amount=100, scale=0, currency="USD"),
    )
    assert result is not None
    assert result.severity == AlertSeverity.CRITICAL
    assert result.delivery == DeliveryClass.IMMEDIATE


def test_scales_are_compared_exactly() -> None:
    core, _ = _core()
    under = core.budget_threshold_alert(
        workspace_id="workspace-a",
        project_id="project-a",
        spent=Money(amount=9999, scale=2, currency="USD"),
        threshold=Money(amount=100, scale=0, currency="USD"),
    )
    assert under is None


def test_an_uncomparable_spend_is_reported_not_assumed_safe() -> None:
    """Silence here would read as "under budget" when it is simply unknown."""
    core, _ = _core()
    result = core.budget_threshold_alert(
        workspace_id="workspace-a",
        project_id="project-a",
        spent=Money(amount=1_000_000, scale=0, currency="RUB"),
        threshold=Money(amount=100, scale=0, currency="USD"),
    )
    assert result is not None
    assert result.uncertainty == ("mixed_currency_requires_exchange_rate",)


# --- sink scoping -----------------------------------------------------------


def test_a_scoped_sink_receives_only_its_own_project() -> None:
    core = AlertCore()
    scoped = RecordingAlertSink(workspace_id="workspace-a", project_id="project-a")
    everything = RecordingAlertSink()
    core.register_sink(scoped)
    core.register_sink(everything)
    core.raise_alert(_build(core, project_id="project-a"), tick=0)
    core.raise_alert(_build(core, project_id="project-b"), tick=0)
    assert len(scoped.received) == 1
    assert len(everything.received) == 2


def test_a_negative_dedupe_window_is_refused() -> None:
    with pytest.raises(ValueError):
        AlertCore(dedupe_window_ticks=-1)
