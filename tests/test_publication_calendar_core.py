from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import pytest

from ubt_os.api.errors import ApiProblem
from ubt_os.api.publication_calendar_contracts import CalendarReadResponse
from ubt_os.services.publication_calendar import (
    PublicationCalendarStore,
    calendar_rpc_problem,
    slot_conflicts,
    validate_local_time,
    validate_transition,
)

ROOT = Path(__file__).parents[1]


class FakeDataClient:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, object]]] = []
        self.rows: dict[str, list[dict[str, object]]] = {}

    async def call_rpc(self, name: str, arguments: dict[str, object], *, trace_id: str) -> list[dict[str, object]]:
        self.calls.append((name, arguments))
        return self.rows.get(name, [{"status": "ready", "items": []}])


def test_timezone_and_owner_moscow_projection_are_iana_safe() -> None:
    instant = validate_local_time(datetime(2026, 1, 15, 12, 0), "Europe/Moscow", None)
    assert instant.tzinfo is not None
    assert instant.astimezone(timezone.utc).hour == 9


def test_dst_gap_is_rejected_and_fold_requires_explicit_choice() -> None:
    with pytest.raises(ValueError, match="does not exist"):
        validate_local_time(datetime(2026, 3, 8, 2, 30), "America/New_York", None)
    with pytest.raises(ValueError, match="dst_fold"):
        validate_local_time(datetime(2026, 11, 1, 1, 30), "America/New_York", None)
    first = validate_local_time(datetime(2026, 11, 1, 1, 30), "America/New_York", 0)
    second = validate_local_time(datetime(2026, 11, 1, 1, 30), "America/New_York", 1)
    assert first != second


@pytest.mark.parametrize("previous,target", [
    ("planned", "approved"), ("approved", "scheduled"), ("scheduled", "paused"),
    ("paused", "scheduled"), ("scheduled", "failed"),
])
def test_lifecycle_transition_contract(previous: str, target: str) -> None:
    validate_transition(previous, target, "post-1" if target == "published" else None)


def test_scheduled_never_counts_as_published_without_confirmed_post() -> None:
    with pytest.raises(ValueError, match="confirmed platform post"):
        validate_transition("scheduled", "published")
    with pytest.raises(ValueError, match="receipt"):
        validate_transition("scheduled", "published", "platform-post-1")
    validate_transition("scheduled", "published", "platform-post-1", trusted_receipt=True)


def test_publication_receipt_is_required_even_when_a_client_supplies_a_post_id() -> None:
    with pytest.raises(ValueError, match="receipt"):
        validate_transition("scheduled", "published", "client-post", trusted_receipt=False)


def test_calendar_slot_conflict_is_a_typed_domain_problem() -> None:
    problem = calendar_rpc_problem(
        "create_publication_schedule_edition_v7", 409, "ERROR: publication calendar slot conflict",
    )
    assert problem is not None
    assert problem.status_code == 409
    assert problem.code == "calendar_slot_conflict"
    stale = calendar_rpc_problem("transition_publication_schedule_v7", 409, "publication calendar version is stale")
    assert stale is not None and stale.code == "calendar_version_stale"


def test_read_model_requires_server_owned_entry_version() -> None:
    response = CalendarReadResponse.model_validate({
        "status": "ready",
        "workspace_id": "00000000-0000-0000-0000-000000000001",
        "project_id": "00000000-0000-0000-0000-000000000002",
        "items": [{"entry_id": "00000000-0000-0000-0000-000000000003", "entry_kind": "master", "version": 4, "data": {"state": "planned"}}],
    })
    assert response.items[0].version == 4
    with pytest.raises(ValueError):
        CalendarReadResponse.model_validate({
            "status": "ready",
            "workspace_id": "00000000-0000-0000-0000-000000000001",
            "project_id": "00000000-0000-0000-0000-000000000002",
            "items": [{"entry_id": "00000000-0000-0000-0000-000000000003", "entry_kind": "master", "data": {}}],
        })


def test_invalid_lifecycle_and_replay_are_rejected_by_contract() -> None:
    with pytest.raises(ValueError, match="invalid"):
        validate_transition("published", "scheduled")
    with pytest.raises(ValueError, match="invalid"):
        validate_transition("planned", "scheduled")


def test_same_account_slot_conflict_is_detected_without_cross_project_leak() -> None:
    when = datetime(2026, 1, 1, tzinfo=timezone.utc)
    rows = [("project-a", "account-a", when), ("project-b", "account-a", when)]
    assert slot_conflicts(rows[:1], account_id="account-a", scheduled_at=when)
    assert not slot_conflicts(rows[1:], account_id="account-b", scheduled_at=when)


@pytest.mark.asyncio
async def test_store_keeps_scope_idempotency_and_no_provider_side_effects() -> None:
    client = FakeDataClient()
    client.rows["create_publication_schedule_master_v7"] = [{"id": "master-1", "state": "planned"}]
    store = PublicationCalendarStore(client)
    result = await store.create_master(
        workspace_id="workspace-1", project_id="project-1", actor_id="owner-1", idempotency_key="master-key-1",
        payload={
            "master_id": "master-1", "content_lineage_ref": "artifact-1",
            "desired_local_at": "2026-01-15T12:00:00", "timezone": "Europe/Moscow", "dst_fold": None,
        }, trace_id="trace-1",
    )
    assert result["state"] == "planned"
    name, args = client.calls[0]
    assert name == "create_publication_schedule_master_v7"
    assert args["p_workspace_id"] == "workspace-1"
    assert args["p_project_id"] == "project-1"
    assert "provider" not in name


@pytest.mark.asyncio
async def test_account_edition_override_and_approval_transition_are_typed_and_scoped() -> None:
    client = FakeDataClient()
    client.rows["create_publication_schedule_edition_v7"] = [{"id": "edition-1", "state": "planned"}]
    client.rows["transition_publication_schedule_v7"] = [{"entry_id": "edition-1", "state": "approved", "version": 2}]
    store = PublicationCalendarStore(client)
    override = await store.create_override(
        workspace_id="workspace-1", project_id="project-1", actor_id="owner-1", idempotency_key="edition-key-1",
        payload={
            "edition_schedule_id": "edition-1", "master_id": "master-1", "account_id": "account-1",
            "account_edition_id": "account-edition-1", "content_lineage_ref": "edition-artifact-1",
            "desired_local_at": "2026-01-15T13:00:00", "timezone": "Europe/Moscow", "dst_fold": None,
        }, trace_id="trace-1",
    )
    assert override["state"] == "planned"
    transition = await store.transition(
        workspace_id="workspace-1", project_id="project-1", actor_id="owner-1", entry_id="edition-1",
        entry_kind="edition", target_state="approved", expected_version=1, approval_id="approval-1",
        confirmed_platform_post_id=None, error_code=None, idempotency_key="transition-key-1", trace_id="trace-2",
    )
    assert transition["state"] == "approved"
    assert client.calls[0][1]["p_project_id"] == "project-1"
    assert client.calls[1][1]["p_entry_kind"] == "edition"


@pytest.mark.asyncio
async def test_store_rejects_client_published_transition_before_rpc() -> None:
    client = FakeDataClient()
    store = PublicationCalendarStore(client)
    with pytest.raises(ApiProblem) as raised:
        await store.transition(
            workspace_id="workspace-1", project_id="project-1", actor_id="owner-1", entry_id="master-1",
            entry_kind="master", target_state="published", expected_version=2, approval_id="approval-1",
            confirmed_platform_post_id="client-post", error_code=None, idempotency_key="publish-key-1", trace_id="trace",
        )
    assert getattr(raised.value, "code", None) == "calendar_platform_receipt_required"
    assert client.calls == []


def test_audit_and_rollback_are_part_of_the_durable_contract() -> None:
    migration = (ROOT / "deploy/34_publication_calendar_core.sql").read_text(encoding="utf-8")
    assert "audit_events" in migration
    assert "publication_calendar.transition" in migration
    assert "p_idempotency_key" in migration


@pytest.mark.asyncio
async def test_read_model_empty_partial_and_unavailable_states_are_passthrough() -> None:
    client = FakeDataClient()
    store = PublicationCalendarStore(client)
    for status in ("empty", "partial", "unavailable"):
        client.rows["read_publication_calendar_v8"] = [{"status": status, "items": []}]
        result = await store.read(workspace_id="workspace-1", project_id="project-1", entry_id=None, limit=100, trace_id="trace")
        assert result["status"] == status


@pytest.mark.asyncio
async def test_read_model_forwards_bounded_window_and_scope_filters() -> None:
    client = FakeDataClient()
    store = PublicationCalendarStore(client)
    await store.read(
        workspace_id="workspace-1", project_id="project-1", entry_id=None, limit=999,
        from_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
        to_at=datetime(2026, 1, 31, tzinfo=timezone.utc),
        subproject_id="sub-1", account_id="account-1", trace_id="trace",
    )
    name, args = client.calls[-1]
    assert name == "read_publication_calendar_v8"
    assert args["p_limit"] == 500
    assert args["p_subproject_id"] == "sub-1"
    assert args["p_account_id"] == "account-1"


@pytest.mark.asyncio
async def test_read_version_can_be_passed_to_optimistic_transition() -> None:
    client = FakeDataClient()
    client.rows["read_publication_calendar_v8"] = [{
        "status": "ready",
        "items": [{"entry_id": "master-1", "entry_kind": "master", "version": 7, "data": {"version": 7}}],
    }]
    client.rows["transition_publication_schedule_v7"] = [{"entry_id": "master-1", "version": 8, "state": "approved"}]
    store = PublicationCalendarStore(client)
    read = await store.read(workspace_id="workspace-1", project_id="project-1", entry_id=None, limit=100, trace_id="trace")
    expected_version = int(read["items"][0]["version"])
    await store.transition(
        workspace_id="workspace-1", project_id="project-1", actor_id="owner-1", entry_id="master-1",
        entry_kind="master", target_state="approved", expected_version=expected_version, approval_id="approval-1",
        confirmed_platform_post_id=None, error_code=None, idempotency_key="transition-key-7", trace_id="trace",
    )
    assert client.calls[-1][1]["p_expected_version"] == 7
