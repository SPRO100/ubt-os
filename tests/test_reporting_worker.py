"""Unit gates for durable Phase 8 reports and confirmed delivery."""
from __future__ import annotations

from typing import Any

import pytest

from ubt_os.services.phase8 import Phase8Store
from ubt_os.workers.reporting import ReportingWorker, format_report_for_telegram

JOB_ID = "11111111-1111-4111-8111-111111111111"
LEASE_ID = "22222222-2222-4222-8222-222222222222"
DELIVERY_ID = "33333333-3333-4333-8333-333333333333"


def _report() -> dict[str, Any]:
    return {
        "id": "44444444-4444-4444-8444-444444444444",
        "report_type": "weekly",
        "period_start": "2026-07-19T00:00:00+00:00",
        "period_end": "2026-07-26T00:00:00+00:00",
        "payload": {
            "publications": {"confirmed": 12, "failures": 1},
            "account_health": {"total": 5, "impaired": 1},
            "clicks": 300,
            "conversions": {
                "total": 40,
                "pending": 3,
                "confirmed": 35,
            },
            "spend": {"by_currency": {"RUB": 1000}},
            "revenue": {"by_currency": {"RUB": 5000}},
            "direct_leads": {
                "total": 4,
                "attributed": 3,
                "attribution_unknown": 1,
            },
            "economics": {
                "cost_per_lead_by_currency": {"RUB": 250},
            },
            "anomalies": {"active_alerts": 1, "critical_alerts": 0},
            "recommendation": "scale",
            "quality": {
                "coverage": 0.95,
                "confidence": "high",
                "missing_events": [],
                "sample_size": 40,
                "sample_sufficient": True,
            },
        },
    }


class Jobs:
    def __init__(self) -> None:
        self.claims = [
            {
                "id": JOB_ID,
                "lease_token": LEASE_ID,
                "attempts_count": 1,
            }
        ]

    async def claim(self, **_kwargs: Any) -> dict[str, Any] | None:
        return self.claims.pop(0) if self.claims else None


class Store:
    def __init__(self) -> None:
        self.generated: list[dict[str, Any]] = []
        self.completed: list[dict[str, Any]] = []
        self.failed: list[dict[str, Any]] = []
        self.delivery = {
            "delivery": {
                "id": DELIVERY_ID,
                "telegram_chat_id": 123456789,
            },
            "report": _report(),
        }

    async def generate_report(self, **kwargs: Any) -> dict[str, Any]:
        self.generated.append(kwargs)
        return _report()

    async def fail_report(self, **kwargs: Any) -> dict[str, Any]:
        self.failed.append(kwargs)
        return {}

    async def claim_report_delivery(self, **_kwargs: Any) -> dict[str, Any] | None:
        delivery, self.delivery = self.delivery, None
        return delivery

    async def complete_report_delivery(self, **kwargs: Any) -> dict[str, Any]:
        self.completed.append(kwargs)
        return {}

    async def fail_report_delivery(self, **kwargs: Any) -> dict[str, Any]:
        self.failed.append(kwargs)
        return {}


class Sender:
    def __init__(self) -> None:
        self.messages: list[tuple[int, str]] = []

    async def send_message(self, chat_id: int, text: str) -> str:
        self.messages.append((chat_id, text))
        return "telegram-message-42"


class DataClient:
    def __init__(self) -> None:
        self.functions: list[str] = []

    async def call_rpc(
        self,
        function_name: str,
        _arguments: dict[str, Any],
        *,
        trace_id: str,
    ) -> list[dict[str, Any]]:
        self.functions.append(function_name)
        return [{"id": _report()["id"], "trace_id": trace_id}]


def test_report_formatter_includes_quality_and_actual_economics():
    text = format_report_for_telegram(_report())
    assert "Затраты: RUB 1000" in text
    assert "Выручка: RUB 5000" in text
    assert "Прямые лиды: 4 всего, 3 attributed, 1 unknown" in text
    assert "Cost per lead: RUB 250" in text
    assert "Рекомендация: scale" in text
    assert "confidence: high" in text
    assert "sufficient=True" in text


@pytest.mark.asyncio
async def test_worker_confirms_generation_and_telegram_delivery():
    store = Store()
    sender = Sender()
    worker = ReportingWorker(
        worker_id="reporting-test",
        durable_jobs=Jobs(),
        phase8_store=store,
        sender=sender,
    )
    assert await worker.run_once(trace_id="phase8-report") is True
    assert len(store.generated) == 1
    assert sender.messages[0][0] == 123456789
    assert store.completed[0]["provider_message_id"] == "telegram-message-42"
    assert store.failed == []


@pytest.mark.asyncio
async def test_phase9_report_enhancement_is_strictly_feature_gated():
    disabled_client = DataClient()
    enabled_client = DataClient()
    arguments = {
        "job_id": JOB_ID,
        "lease_token": LEASE_ID,
        "worker_id": "reporting-test",
        "trace_id": "phase9-report",
    }

    await Phase8Store(disabled_client).generate_report(**arguments)
    await Phase8Store(
        enabled_client,
        white_pilots_v9=True,
    ).generate_report(**arguments)

    assert disabled_client.functions == ["generate_report_v8"]
    assert enabled_client.functions == [
        "generate_report_v8",
        "enhance_white_pilot_report_v9",
    ]
