"""Targeted repository checks for owner-entered economics operations."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError

from ubt_os.api.economics_input_contracts import (
    ManualContentCostInput,
    ManualConversionInput,
    ManualCostInput,
    ManualPayoutInput,
)
from ubt_os.api.errors import ApiProblem
from ubt_os.api.routers.economics_inputs import (
    _owner_scope,
    _response,
    _write,
    create_content_cost,
    create_conversion,
    create_cost,
    create_payout,
)
from ubt_os.services.economics_inputs import EconomicsInputStore

ROOT = Path(__file__).parents[1]
NOW = datetime(2026, 8, 12, 10, 0, tzinfo=UTC)


def period() -> dict[str, datetime]:
    return {"period_start": NOW, "period_end": NOW + timedelta(hours=1)}


def test_all_base_currencies_and_explicit_scales() -> None:
    for currency in ("USDT", "USD", "RUB"):
        item = ManualPayoutInput(
            **period(),
            conversion_event_id=uuid4(),
            amount=Decimal("12.5"),
            currency=currency,
            amount_scale=4,
            occurred_at=NOW,
        )
        assert item.currency == currency
        assert item.amount_scale == 4


def test_invalid_scale_and_currency_are_rejected() -> None:
    with pytest.raises(ValidationError):
        ManualPayoutInput(
            **period(),
            conversion_event_id=uuid4(),
            amount=Decimal("1"),
            currency="USD",
            amount_scale=19,
            occurred_at=NOW,
        )
    with pytest.raises(ValidationError):
        ManualPayoutInput(
            **period(),
            conversion_event_id=uuid4(),
            amount=Decimal("1"),
            currency="not money",
            amount_scale=2,
            occurred_at=NOW,
        )


@pytest.mark.parametrize(
    ("model", "values"),
    [
        (ManualPayoutInput, {"conversion_event_id": uuid4(), "amount": Decimal("-1"), "currency": "USD", "amount_scale": 2}),
        (ManualCostInput, {"operation": "ads", "units": Decimal("1"), "unit": "click", "amount": Decimal("-1"), "currency": "USD", "amount_scale": 2, "status": "incurred"}),
        (ManualContentCostInput, {"entity_type": "master", "entity_id": uuid4(), "component": "tts", "amount_minor": -1, "currency": "USDT"}),
    ],
)
def test_negative_amounts_are_rejected_before_write(model, values: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        model(**period(), **values, occurred_at=NOW)


def test_corrections_are_append_only_contracts() -> None:
    with pytest.raises(ValidationError):
        ManualCostInput(
            **period(),
            operation="ads",
            units=Decimal("1"),
            unit="click",
            amount=Decimal("2"),
            currency="USD",
            status="incurred",
            event_kind="adjustment",
            occurred_at=NOW,
        )
    item = ManualCostInput(
        **period(),
        operation="ads",
        units=Decimal("1"),
        unit="click",
        amount=Decimal("2"),
        currency="USD",
        status="credited",
        event_kind="adjustment",
        source_event_id=uuid4(),
        correction_reason="duplicate",
        occurred_at=NOW,
    )
    assert item.event_kind == "adjustment"


def test_all_correction_and_reversal_variants_require_append_only_lineage() -> None:
    with pytest.raises(ValidationError):
        ManualConversionInput(
            **period(),
            definition_id=uuid4(),
            event_key="PURCHASE",
            external_event_id="conversion-1",
            source_key="manual",
            status="approved",
            supersedes_id=uuid4(),
            occurred_at=NOW,
        )
    conversion = ManualConversionInput(
        **period(),
        definition_id=uuid4(),
        event_key="PURCHASE",
        external_event_id="conversion-2",
        source_key="manual",
        status="approved",
        supersedes_id=uuid4(),
        correction_reason="corrected amount",
        occurred_at=NOW,
    )
    assert conversion.supersedes_id is not None

    with pytest.raises(ValidationError):
        ManualPayoutInput(
            **period(),
            conversion_event_id=uuid4(),
            amount=Decimal("1"),
            currency="USD",
            amount_scale=2,
            event_kind="reversal",
            occurred_at=NOW,
        )
    payout = ManualPayoutInput(
        **period(),
        conversion_event_id=uuid4(),
        amount=Decimal("1"),
        currency="USD",
        amount_scale=2,
        event_kind="reversal",
        supersedes_id=uuid4(),
        correction_reason="reversed",
        occurred_at=NOW,
    )
    assert payout.event_kind == "reversal"

    content = ManualContentCostInput(
        **period(),
        entity_type="master",
        entity_id=uuid4(),
        event_kind="adjustment",
        component="tts",
        amount_minor=5,
        currency="USDT",
        source_event_id=uuid4(),
        correction_reason="corrected",
        occurred_at=NOW,
    )
    assert content.source_event_id is not None


def test_content_correction_requires_predecessor() -> None:
    with pytest.raises(ValidationError):
        ManualContentCostInput(
            **period(),
            entity_type="master",
            entity_id=uuid4(),
            event_kind="adjustment",
            component="tts",
            amount_minor=5,
            currency="USDT",
            occurred_at=NOW,
        )


@pytest.mark.asyncio
async def test_owner_gate_and_project_scope_fail_closed() -> None:
    workspace_id, project_id = uuid4(), uuid4()
    calls: list[tuple[UUID, UUID]] = []

    class Domain:
        async def require_workspace_role(self, **_: object) -> str:
            return "owner"

        async def require_project_scope(self, **kwargs: object) -> None:
            calls.append((kwargs["workspace_id"], kwargs["project_id"]))  # type: ignore[arg-type]

    request = SimpleNamespace(
        app=SimpleNamespace(state=SimpleNamespace(domain_store=Domain())), state=SimpleNamespace(trace_id="t")
    )
    await _owner_scope(request, SimpleNamespace(id="user"), workspace_id, project_id)
    assert calls == [(workspace_id, project_id)]

    class NoScope:
        async def require_workspace_role(self, **_: object) -> str:
            return "owner"

    request.app.state.domain_store = NoScope()
    with pytest.raises(ApiProblem, match="Project scope verification"):
        await _owner_scope(request, SimpleNamespace(id="user"), workspace_id, project_id)


@pytest.mark.asyncio
async def test_non_owner_is_denied_before_write() -> None:
    class Domain:
        async def require_workspace_role(self, **_: object) -> str:
            return "editor"

    request = SimpleNamespace(
        app=SimpleNamespace(state=SimpleNamespace(domain_store=Domain())), state=SimpleNamespace(trace_id="t")
    )
    with pytest.raises(ApiProblem) as exc:
        await _owner_scope(request, SimpleNamespace(id="user"), uuid4(), uuid4())
    assert exc.value.status_code == 403
    assert exc.value.code == "owner_required"


@pytest.mark.asyncio
async def test_idempotent_audit_write_and_read_after_write() -> None:
    events: list[str] = []

    class Audit:
        async def record(self, event: object) -> None:
            events.append("audit")

    class Idempotency:
        async def execute(self, **kwargs: object) -> dict[str, object]:
            events.append(str(kwargs["key"]))
            return await kwargs["operation"]()  # type: ignore[misc]

    request = SimpleNamespace(
        app=SimpleNamespace(state=SimpleNamespace(security_audit_writer=Audit(), idempotency_store=Idempotency())),
        state=SimpleNamespace(trace_id="t"),
    )
    result = await _write(
        request,
        SimpleNamespace(id="owner"),
        uuid4(),
        uuid4(),
        "idempotent-1",
        "cost",
        uuid4(),
        {"currency": "USD"},
        lambda: _ok(),
    )
    assert result == {"id": "record"}
    assert events.count("audit") >= 2


@pytest.mark.asyncio
async def test_idempotency_replay_does_not_execute_write_twice() -> None:
    writes = 0
    cached: dict[str, object] = {}

    class Audit:
        async def record(self, _: object) -> None:
            return None

    class Idempotency:
        async def execute(self, **kwargs: object) -> dict[str, object]:
            nonlocal writes
            key = str(kwargs["key"])
            if key in cached:
                return cached[key]  # type: ignore[return-value]
            writes += 1
            result = await kwargs["operation"]()  # type: ignore[misc]
            cached[key] = result
            return result

    request = SimpleNamespace(
        app=SimpleNamespace(state=SimpleNamespace(security_audit_writer=Audit(), idempotency_store=Idempotency())),
        state=SimpleNamespace(trace_id="t"),
    )
    args = (request, SimpleNamespace(id="owner"), uuid4(), uuid4(), "replay-1", "cost", uuid4(), {}, _ok)
    first = await _write(*args)
    second = await _write(*args)
    assert first == second == {"id": "record"}
    assert writes == 1


async def _ok() -> dict[str, str]:
    return {"id": "record"}


@pytest.mark.asyncio
async def test_payout_store_uses_canonical_rpc_and_rejects_bad_shape() -> None:
    calls: list[str] = []

    class Client:
        async def call_rpc(
            self, function_name: str, arguments: dict[str, object], *, trace_id: str
        ) -> list[dict[str, object]]:
            calls.append(function_name)
            assert arguments["p_project_id"]
            return [{"id": "payout"}]

    result = await EconomicsInputStore(Client()).record_payout(
        payout_id=uuid4(),
        workspace_id=uuid4(),
        project_id=uuid4(),
        auth_user_id="owner",
        idempotency_key="payout-1",
        payload={"amount": "1"},
        trace_id="t",
    )
    assert result["id"] == "payout"
    assert calls == ["record_manual_payout_v1"]


@pytest.mark.asyncio
async def test_payout_store_fails_closed_on_invalid_rpc_response() -> None:
    class Client:
        async def call_rpc(self, *_: object, **__: object) -> list[dict[str, object]]:
            return []

    with pytest.raises(ApiProblem) as exc:
        await EconomicsInputStore(Client()).record_payout(
            payout_id=uuid4(),
            workspace_id=uuid4(),
            project_id=uuid4(),
            auth_user_id="owner",
            idempotency_key="payout-1",
            payload={},
            trace_id="t",
        )
    assert exc.value.code == "economics_input_invalid_response"


@pytest.mark.asyncio
async def test_profit_center_read_after_write_is_required() -> None:
    class Profit:
        async def project_profit_center(self, **kwargs: object) -> dict[str, object]:
            assert kwargs["project_id"]
            return {"status": "empty", "currencies": []}

    request = SimpleNamespace(
        app=SimpleNamespace(state=SimpleNamespace(profit_center_store=Profit())), state=SimpleNamespace(trace_id="t")
    )
    body = SimpleNamespace(period_start=NOW, period_end=NOW + timedelta(hours=1))
    response = await _response(request, uuid4(), uuid4(), "cost", {"id": "c"}, body)
    assert response.profit_center["status"] == "empty"


@pytest.mark.asyncio
async def test_owner_can_create_each_canonical_input_type() -> None:
    class Domain:
        async def require_workspace_role(self, **_: object) -> str:
            return "owner"

        async def require_project_scope(self, **_: object) -> None:
            return None

    class Idempotency:
        async def execute(self, **kwargs: object) -> dict[str, object]:
            return await kwargs["operation"]()  # type: ignore[misc]

    class Audit:
        async def record(self, _: object) -> None:
            return None

    class Profit:
        async def project_profit_center(self, **_: object) -> dict[str, object]:
            return {"status": "empty", "currencies": []}

    class Attribution:
        async def ingest_conversion(self, **_: object) -> dict[str, object]:
            return {"conversion": {"id": "conversion"}}

        async def record_cost(self, **_: object) -> dict[str, object]:
            return {"id": "cost"}

    class Economics:
        async def record_cost(self, **_: object) -> dict[str, object]:
            return {"id": "cost"}

        async def record_payout(self, **_: object) -> dict[str, object]:
            return {"id": "payout"}

        async def record_content_cost(self, **_: object) -> dict[str, object]:
            return {"id": "content-cost"}

    state = SimpleNamespace(
        domain_store=Domain(),
        idempotency_store=Idempotency(),
        security_audit_writer=Audit(),
        profit_center_store=Profit(),
        attribution_store=Attribution(),
        economics_input_store=Economics(),
    )
    request = SimpleNamespace(app=SimpleNamespace(state=state), state=SimpleNamespace(trace_id="t"))
    user = SimpleNamespace(id="owner")
    workspace_id, project_id = uuid4(), uuid4()
    await create_conversion(
        workspace_id,
        project_id,
        ManualConversionInput(
            **period(),
            definition_id=uuid4(),
            event_key="PURCHASE",
            external_event_id="manual-1",
            source_key="owner",
            status="approved",
            value_amount=Decimal("10"),
            currency="USD",
            occurred_at=NOW,
        ),
        request,
        "conversion-1",
        user,
    )
    await create_payout(
        workspace_id,
        project_id,
        ManualPayoutInput(
            **period(),
            conversion_event_id=uuid4(),
            amount=Decimal("10"),
            currency="USD",
            amount_scale=2,
            occurred_at=NOW,
        ),
        request,
        "payout-1",
        user,
    )
    await create_cost(
        workspace_id,
        project_id,
        ManualCostInput(
            **period(),
            operation="ads",
            units=Decimal("1"),
            unit="click",
            amount=Decimal("2"),
            currency="RUB",
            amount_scale=2,
            status="incurred",
            occurred_at=NOW,
        ),
        request,
        "cost-1",
        user,
    )
    await create_content_cost(
        workspace_id,
        project_id,
        ManualContentCostInput(
            **period(),
            entity_type="master",
            entity_id=uuid4(),
            component="tts",
            amount_minor=3,
            currency="USDT",
            occurred_at=NOW,
        ),
        request,
        "content-1",
        user,
    )


def test_routes_are_project_scoped_and_use_canonical_sources() -> None:
    source = (ROOT / "ubt_os" / "api" / "routers" / "economics_inputs.py").read_text(encoding="utf-8")
    assert source.count("/workspaces/{workspace_id}/projects/{project_id}/economics/inputs/") == 4
    assert "attribution_store.ingest_conversion" in source
    assert "economics_input_store.record_cost" in source
    assert "economics_input_store.record_content_cost" in source
    assert "economics_input_store.record_payout" in source


def test_migration_is_additive_and_rollback_guarded() -> None:
    migration = (ROOT / "deploy" / "37_project_economics_manual_inputs.sql").read_text(encoding="utf-8")
    rollback = (ROOT / "deploy" / "37_project_economics_manual_inputs.rollback.sql").read_text(encoding="utf-8")
    assert "ADD COLUMN IF NOT EXISTS" in migration
    assert "record_manual_payout_v1" in migration
    assert "record_manual_content_cost_v1" in migration
    assert "record_manual_cost_v1" in migration
    assert "cost_events_manual_scale_v1" in rollback
    assert "ALTER COLUMN currency TYPE VARCHAR(12)" in migration
    assert "source_kind = 'manual'" in rollback
    assert "content_cost_events_currency_code_v1" in rollback
    assert "RAISE EXCEPTION" in rollback
    assert "DROP TABLE" not in rollback
    assert migration.count("amount_scale") >= 8
    assert "created_by_type, created_by_id, amount_scale" in migration
    assert "p_payload->>'amount_scale'" in migration


@pytest.mark.asyncio
async def test_cross_workspace_or_project_scope_fails_closed() -> None:
    allowed_workspace, allowed_project = uuid4(), uuid4()

    class Domain:
        async def require_workspace_role(self, **_: object) -> str:
            return "owner"

        async def require_project_scope(self, **kwargs: object) -> None:
            if kwargs["workspace_id"] != allowed_workspace or kwargs["project_id"] != allowed_project:
                raise ApiProblem(404, "project_not_found", "Project is unavailable")

    request = SimpleNamespace(
        app=SimpleNamespace(state=SimpleNamespace(domain_store=Domain())),
        state=SimpleNamespace(trace_id="t"),
    )
    with pytest.raises(ApiProblem) as exc:
        await _owner_scope(request, SimpleNamespace(id="owner"), uuid4(), allowed_project)
    assert exc.value.status_code == 404
    with pytest.raises(ApiProblem) as exc:
        await _owner_scope(request, SimpleNamespace(id="owner"), allowed_workspace, uuid4())
    assert exc.value.status_code == 404


def test_no_fx_or_fabricated_profit_is_created_by_input_routes() -> None:
    source = (ROOT / "ubt_os" / "api" / "routers" / "economics_inputs.py").read_text(encoding="utf-8")
    assert "record_exchange_rate" not in source
    assert "create_exchange_rate" not in source
    assert "profit_center_store.project_profit_center" in source
