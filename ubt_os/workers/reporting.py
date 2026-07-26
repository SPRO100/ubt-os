"""Durable Phase 8 report generation and Telegram delivery worker."""
from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any
from uuid import UUID, uuid5

from ubt_os.services.telegram_bot import sanitize_telegram_text

_REPORTING_NAMESPACE = UUID("aa136816-15a0-4692-a9f0-f5200667565c")


def _amount_lines(value: Any) -> str:
    if not isinstance(value, dict) or not value:
        return "нет данных"
    lines: list[str] = []
    for currency, amount in sorted(value.items()):
        try:
            normalized = Decimal(str(amount))
            rendered = f"{normalized:f}"
        except (InvalidOperation, ValueError):
            rendered = "—"
        lines.append(f"{currency} {rendered}")
    return ", ".join(lines)


def format_report_for_telegram(report: dict[str, Any]) -> str:
    """Render a concise report without secret-bearing internal fields."""
    payload = report.get("payload")
    if not isinstance(payload, dict):
        raise ValueError("Generated report payload is invalid")
    publications = payload.get("publications") or {}
    accounts = payload.get("account_health") or {}
    conversions = payload.get("conversions") or {}
    spend = (payload.get("spend") or {}).get("by_currency")
    revenue = (payload.get("revenue") or {}).get("by_currency")
    quality = payload.get("quality") or {}
    anomalies = payload.get("anomalies") or {}
    direct_leads = payload.get("direct_leads") or {}
    economics = payload.get("economics") or {}
    missing = quality.get("missing_events") or []
    lead_lines = ""
    if isinstance(direct_leads, dict) and direct_leads:
        lead_lines = (
            f"Прямые лиды: {direct_leads.get('total', 0)} всего, "
            f"{direct_leads.get('attributed', 0)} attributed, "
            f"{direct_leads.get('attribution_unknown', 0)} unknown\n"
            "Cost per lead: "
            f"{_amount_lines(economics.get('cost_per_lead_by_currency'))}\n"
        )
    text = (
        f"UBT OS · {report.get('report_type', 'report')}\n"
        f"Период: {report.get('period_start')} — {report.get('period_end')}\n\n"
        f"Публикации: {publications.get('confirmed', 0)} подтверждено, "
        f"{publications.get('failures', 0)} ошибок\n"
        f"Аккаунты: {accounts.get('impaired', 0)}/"
        f"{accounts.get('total', 0)} требуют внимания\n"
        f"Клики: {payload.get('clicks', 0)}\n"
        f"Конверсии: {conversions.get('total', 0)} всего, "
        f"{conversions.get('pending', 0)} pending, "
        f"{conversions.get('confirmed', 0)} confirmed\n"
        f"Затраты: {_amount_lines(spend)}\n"
        f"Выручка: {_amount_lines(revenue)}\n"
        f"{lead_lines}"
        f"Аномалии: {anomalies.get('active_alerts', 0)} активных, "
        f"{anomalies.get('critical_alerts', 0)} критических\n\n"
        f"Рекомендация: {payload.get('recommendation', 'continue')}\n"
        f"Coverage: {quality.get('coverage', 0)} · "
        f"confidence: {quality.get('confidence', 'low')}\n"
        f"Missing events: {', '.join(str(item) for item in missing) or 'нет'}\n"
        f"Sample: {quality.get('sample_size', 0)} · "
        f"sufficient={bool(quality.get('sample_sufficient'))}"
    )
    return sanitize_telegram_text(text, limit=4000)


class ReportingWorker:
    """Claims canonical jobs and confirms both generation and delivery."""

    def __init__(
        self,
        *,
        worker_id: str,
        durable_jobs: Any,
        phase8_store: Any,
        sender: Any,
        lease_seconds: int = 60,
    ) -> None:
        if not worker_id.strip():
            raise ValueError("worker_id must not be blank")
        if not 5 <= lease_seconds <= 3600:
            raise ValueError("lease_seconds must be between 5 and 3600")
        self.worker_id = worker_id.strip()
        self.durable_jobs = durable_jobs
        self.store = phase8_store
        self.sender = sender
        self.lease_seconds = lease_seconds

    async def run_once(self, *, trace_id: str) -> bool:
        job = await self.durable_jobs.claim(
            worker_id=self.worker_id,
            lease_seconds=self.lease_seconds,
            job_type="reporting.generate",
            trace_id=trace_id,
        )
        processed = False
        if job is not None:
            processed = True
            job_id = UUID(str(job["id"]))
            lease_token = UUID(str(job["lease_token"]))
            try:
                await self.store.generate_report(
                    job_id=job_id,
                    lease_token=lease_token,
                    worker_id=self.worker_id,
                    trace_id=trace_id,
                )
            except Exception as exc:
                attempt = int(job.get("attempts_count") or 1)
                await self.store.fail_report(
                    alert_id=uuid5(
                        _REPORTING_NAMESPACE,
                        f"report-alert\0{job_id}",
                    ),
                    job_id=job_id,
                    lease_token=lease_token,
                    error_code="report_generation_failed",
                    error_summary=str(exc),
                    trace_id=f"{trace_id}-failure-{attempt}",
                )
        delivery = await self.store.claim_report_delivery(
            worker_id=self.worker_id,
            trace_id=f"{trace_id}-delivery",
        )
        if delivery is None:
            return processed
        processed = True
        delivery_row = delivery.get("delivery")
        report = delivery.get("report")
        if not isinstance(delivery_row, dict) or not isinstance(report, dict):
            raise ValueError("Report delivery payload is invalid")
        delivery_id = UUID(str(delivery_row["id"]))
        try:
            chat_id = int(delivery_row["telegram_chat_id"])
            provider_message_id = await self.sender.send_message(
                chat_id,
                format_report_for_telegram(report),
            )
            await self.store.complete_report_delivery(
                delivery_id=delivery_id,
                provider_message_id=provider_message_id,
                trace_id=f"{trace_id}-delivery-complete",
            )
        except Exception as exc:
            await self.store.fail_report_delivery(
                delivery_id=delivery_id,
                error_summary=str(exc),
                trace_id=f"{trace_id}-delivery-failure",
            )
        return processed
