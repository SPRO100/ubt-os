"""Security audit sanitization, persistence, and Telegram binding tests."""
from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

import pytest

from ubt_os.api.errors import ApiProblem
from ubt_os.services.security_audit import (
    LoggingSecurityAuditWriter,
    SecurityAuditEvent,
    SecurityAuditUnavailable,
    SupabaseSecurityAuditWriter,
    execute_audited_idempotent,
    require_security_audit,
)
from ubt_os.services.telegram_identity import (
    TelegramIdentityStore,
    TelegramIdentityUnavailable,
)

USER_ID = "8b58fd08-4b75-46b9-965d-c61c4c4dce8a"


class FakeDataClient:
    def __init__(
        self,
        *,
        rows: list[dict[str, Any]] | None = None,
        error: ApiProblem | None = None,
    ) -> None:
        self.result_rows = rows or []
        self.error = error
        self.inserts: list[tuple[str, Any, str, bool, str | None]] = []
        self.queries: list[tuple[str, Any, str]] = []

    async def insert_rows(
        self,
        table: str,
        rows: dict[str, Any] | list[dict[str, Any]],
        *,
        trace_id: str,
        ignore_duplicates: bool = False,
        on_conflict: str | None = None,
    ) -> None:
        if self.error:
            raise self.error
        self.inserts.append(
            (table, rows, trace_id, ignore_duplicates, on_conflict)
        )

    async def rows(
        self,
        table: str,
        params: Any,
        *,
        trace_id: str,
    ) -> list[dict[str, Any]]:
        if self.error:
            raise self.error
        self.queries.append((table, params, trace_id))
        return self.result_rows


class FakeAuditWriter:
    def __init__(self, fail_outcomes: set[str] | None = None) -> None:
        self.events: list[SecurityAuditEvent] = []
        self.fail_outcomes = fail_outcomes or set()

    async def record(self, event: SecurityAuditEvent) -> None:
        self.events.append(event)
        if event.outcome in self.fail_outcomes:
            raise SecurityAuditUnavailable(
                "Security audit service is unavailable"
            )


class FakeIdempotencyStore:
    def __init__(self) -> None:
        self.results: dict[tuple[str, str], dict[str, Any]] = {}

    async def execute(
        self,
        *,
        route: str,
        key: str,
        payload: dict[str, Any],
        operation: Callable[[], Awaitable[dict[str, Any]]],
    ) -> dict[str, Any]:
        cache_key = (route, key)
        if cache_key not in self.results:
            self.results[cache_key] = await operation()
        return self.results[cache_key]


def _event(**overrides: Any) -> SecurityAuditEvent:
    values = {
        "event_type": "dashboard.account-create",
        "actor_type": "dashboard_user",
        "actor_id": USER_ID,
        "trace_id": "trace-audit-1",
        "outcome": "succeeded",
        "correlation_key": "request-key-not-persisted",
        "resource_type": "account",
        "resource_id": "account-1",
        "metadata": {"submitted": 1},
    }
    values.update(overrides)
    return SecurityAuditEvent.create(**values)


def test_audit_event_is_deterministic_and_excludes_correlation_secret():
    first = _event()
    second = _event()
    row = first.as_row()

    assert first.event_key == second.event_key
    assert len(first.event_key) == 64
    assert "request-key-not-persisted" not in str(row)
    assert "account-1" not in str(row)
    assert row["resource_id"].startswith("sha256:")
    assert row["metadata"] == {"submitted": 1}


@pytest.mark.parametrize(
    "metadata",
    [
        {"access_token": "secret"},
        {"password_hash": "secret"},
        {"authorization": "Bearer secret"},
        {"safe": {"nested": "not allowed"}},
        {"safe": "x" * 201},
        {"safe": float("nan")},
    ],
)
def test_audit_event_rejects_secret_shaped_or_unbounded_metadata(metadata: Any):
    with pytest.raises(ValueError):
        _event(metadata=metadata)


@pytest.mark.asyncio
async def test_supabase_audit_writer_uses_fixed_append_only_table():
    data = FakeDataClient()
    writer = SupabaseSecurityAuditWriter(data)
    event = _event()

    await writer.record(event)

    assert data.inserts == [
        (
            "security_audit_events",
            event.as_row(),
            "trace-audit-1",
            True,
            "event_key",
        )
    ]


@pytest.mark.asyncio
async def test_required_audit_failure_is_sanitized_to_503():
    data = FakeDataClient(
        error=ApiProblem(
            502,
            "dashboard_data_upstream_error",
            "secret provider detail",
        )
    )
    with pytest.raises(ApiProblem) as exc_info:
        await require_security_audit(
            SupabaseSecurityAuditWriter(data),
            _event(),
        )

    assert exc_info.value.status_code == 503
    assert exc_info.value.code == "security_audit_unavailable"
    assert "secret provider detail" not in exc_info.value.message


@pytest.mark.asyncio
async def test_logging_audit_sink_accepts_valid_event(caplog):
    caplog.set_level("INFO")
    await LoggingSecurityAuditWriter().record(_event())
    assert "security_audit_event" in caplog.text
    assert "request-key-not-persisted" not in caplog.text


@pytest.mark.asyncio
async def test_audited_idempotent_operation_records_intent_and_success_once():
    writer = FakeAuditWriter()
    store = FakeIdempotencyStore()
    calls = 0

    async def operation() -> dict[str, Any]:
        nonlocal calls
        calls += 1
        return {"status": "ok", "submitted": 2}

    arguments = {
        "writer": writer,
        "idempotency_store": store,
        "route": "/mutations/account-import/users/user-1",
        "key": "request-key-1",
        "payload": {"count": 2},
        "operation": operation,
        "event_type": "dashboard.account-import",
        "actor_id": USER_ID,
        "trace_id": "trace-audit-2",
        "resource_type": "account",
    }
    first = await execute_audited_idempotent(**arguments)
    replay = await execute_audited_idempotent(**arguments)

    assert first == replay == {"status": "ok", "submitted": 2}
    assert calls == 1
    assert [event.outcome for event in writer.events] == [
        "requested",
        "succeeded",
        "succeeded",
    ]
    assert writer.events[-1].event_key == writer.events[-2].event_key
    assert writer.events[-1].metadata == {"submitted": 2}


@pytest.mark.asyncio
async def test_required_audit_intent_failure_prevents_side_effect():
    writer = FakeAuditWriter({"requested"})
    calls = 0

    async def operation() -> dict[str, Any]:
        nonlocal calls
        calls += 1
        return {"status": "ok"}

    with pytest.raises(ApiProblem) as exc_info:
        await execute_audited_idempotent(
            writer=writer,
            idempotency_store=FakeIdempotencyStore(),
            route="/mutations/account-delete/users/user-1",
            key="request-key-2",
            payload={"account_id": "account-1"},
            operation=operation,
            event_type="dashboard.account-delete",
            actor_id=USER_ID,
            trace_id="trace-audit-3",
            resource_type="account",
            resource_id="account-1",
        )

    assert exc_info.value.code == "security_audit_unavailable"
    assert calls == 0


@pytest.mark.asyncio
async def test_success_audit_failure_keeps_idempotency_result_for_safe_retry():
    writer = FakeAuditWriter({"succeeded"})
    store = FakeIdempotencyStore()
    calls = 0

    async def operation() -> dict[str, Any]:
        nonlocal calls
        calls += 1
        return {"status": "ok"}

    arguments = {
        "writer": writer,
        "idempotency_store": store,
        "route": "/mutations/project-delete/users/user-1",
        "key": "request-key-3",
        "payload": {"project_id": "project-1"},
        "operation": operation,
        "event_type": "dashboard.project-delete",
        "actor_id": USER_ID,
        "trace_id": "trace-audit-4",
        "resource_type": "project",
        "resource_id": "project-1",
    }
    with pytest.raises(ApiProblem):
        await execute_audited_idempotent(**arguments)
    writer.fail_outcomes.clear()
    result = await execute_audited_idempotent(**arguments)

    assert result == {"status": "ok"}
    assert calls == 1
    assert [event.outcome for event in writer.events] == [
        "requested",
        "succeeded",
        "succeeded",
    ]


@pytest.mark.asyncio
async def test_telegram_identity_resolves_only_active_exact_binding():
    data = FakeDataClient(
        rows=[
            {
                "telegram_user_id": 123456789,
                "auth_user_id": USER_ID,
            }
        ]
    )
    identity = await TelegramIdentityStore(data).resolve(
        123456789,
        trace_id="trace-telegram-1",
    )

    assert identity is not None
    assert identity.telegram_user_id == 123456789
    assert identity.auth_user_id == USER_ID
    assert data.queries == [
        (
            "telegram_identity_bindings",
            [
                ("select", "telegram_user_id,auth_user_id"),
                ("telegram_user_id", "eq.123456789"),
                ("status", "eq.active"),
                ("limit", "1"),
            ],
            "trace-telegram-1",
        )
    ]


@pytest.mark.asyncio
async def test_telegram_identity_returns_none_for_unbound_user():
    assert await TelegramIdentityStore(FakeDataClient()).resolve(
        123456789,
        trace_id="trace-telegram-2",
    ) is None


@pytest.mark.asyncio
async def test_telegram_identity_rejects_invalid_or_mismatched_data():
    store = TelegramIdentityStore(
        FakeDataClient(
            rows=[
                {
                    "telegram_user_id": 987654321,
                    "auth_user_id": "not-a-uuid",
                }
            ]
        )
    )
    with pytest.raises(TelegramIdentityUnavailable):
        await store.resolve(123456789, trace_id="trace-telegram-3")
    with pytest.raises(ValueError):
        await store.resolve(0, trace_id="trace-telegram-4")


@pytest.mark.asyncio
async def test_telegram_identity_failure_does_not_expose_provider_detail():
    store = TelegramIdentityStore(
        FakeDataClient(
            error=ApiProblem(
                502,
                "dashboard_data_upstream_error",
                "secret database detail",
            )
        )
    )
    with pytest.raises(TelegramIdentityUnavailable) as exc_info:
        await store.resolve(123456789, trace_id="trace-telegram-5")
    assert "secret database detail" not in str(exc_info.value)
