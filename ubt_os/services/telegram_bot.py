"""Один контекстно-безопасный Telegram-бот UBT OS."""
from __future__ import annotations

import hashlib
import re
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid5

import httpx

from ubt_os.api.orchestrator_contracts import (
    ActionDraft,
    ConversationTurnRequest,
)
from ubt_os.api.settings import TelegramBotSettings

_TELEGRAM_NAMESPACE = UUID("6f5b130e-c924-4ddb-a786-0e24ba717e39")
_COMMAND = re.compile(r"^/([a-z][a-z0-9_]{1,31})(?:@[A-Za-z0-9_]+)?(?:\s+(.*))?$")
_CONFIRMATION_TOKEN = re.compile(r"^[A-Za-z0-9_-]{8,64}$")
_SECRET_PATTERNS = (
    re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/-]{8,}"),
    re.compile(
        r"(?i)\b(authorization|password|secret|token|api[_-]?key)"
        r"\s*[:=]\s*\S+"
    ),
    re.compile(r"\b\d{6,12}:[A-Za-z0-9_-]{20,}\b"),
    re.compile(r"[a-z][a-z0-9+.-]*://[^/\s:]+:[^@\s]+@"),
)
_TELEGRAM_ACTION_DOMAINS = {
    "runbook.checklist": "runbook",
    "project.propose": "project",
    "policy.propose": "policy",
    "policy.activate": "policy",
    "project_brain.bootstrap": "project_brain",
    "task.create": "task",
    "report.preview": "reporting",
    "project.pause": "project",
    "project.resume": "project",
}


class TelegramDeliveryError(RuntimeError):
    """Telegram API did not confirm message delivery."""


@dataclass(frozen=True, slots=True)
class TelegramInboundMessage:
    update_id: int
    user_id: int
    chat_id: int
    message_id: int
    text: str


def parse_telegram_update(payload: dict[str, Any]) -> TelegramInboundMessage | None:
    """Parse only text messages; unsupported Telegram updates are acknowledged."""
    update_id = payload.get("update_id")
    message = payload.get("message")
    if not isinstance(update_id, int) or isinstance(update_id, bool) or update_id < 0:
        raise ValueError("Telegram update_id is invalid")
    if not isinstance(message, dict):
        return None
    sender = message.get("from")
    chat = message.get("chat")
    message_id = message.get("message_id")
    text = message.get("text")
    if not isinstance(text, str):
        return None
    if (
        not isinstance(sender, dict)
        or not isinstance(chat, dict)
        or not isinstance(sender.get("id"), int)
        or isinstance(sender.get("id"), bool)
        or sender["id"] <= 0
        or not isinstance(chat.get("id"), int)
        or isinstance(chat.get("id"), bool)
        or chat["id"] == 0
        or not isinstance(message_id, int)
        or isinstance(message_id, bool)
        or message_id < 0
        or not 1 <= len(text) <= 20_000
    ):
        raise ValueError("Telegram message is invalid")
    return TelegramInboundMessage(
        update_id=update_id,
        user_id=sender["id"],
        chat_id=chat["id"],
        message_id=message_id,
        text=text,
    )


def telegram_content_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sanitize_telegram_text(text: str, *, limit: int = 20_000) -> str:
    """Remove secret-shaped values before persistence or outbound delivery."""
    sanitized = text
    for pattern in _SECRET_PATTERNS:
        sanitized = pattern.sub("[СКРЫТО]", sanitized)
    sanitized = sanitized.strip()
    return sanitized[:limit] or "[пустое сообщение]"


class TelegramApiClient:
    """Minimal sender that never logs or returns the bot token."""

    def __init__(self, settings: TelegramBotSettings) -> None:
        self._settings = settings

    async def send_message(self, chat_id: int, text: str) -> str:
        safe_text = sanitize_telegram_text(text, limit=4000)
        url = (
            f"{self._settings.api_base_url}/bot"
            f"{self._settings.bot_token}/sendMessage"
        )
        try:
            async with httpx.AsyncClient(
                timeout=self._settings.timeout_seconds
            ) as client:
                response = await client.post(
                    url,
                    json={
                        "chat_id": chat_id,
                        "text": safe_text,
                        "disable_web_page_preview": True,
                    },
                )
                response.raise_for_status()
                payload = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise TelegramDeliveryError(
                "Telegram delivery was not confirmed"
            ) from exc
        result = payload.get("result") if isinstance(payload, dict) else None
        message_id = result.get("message_id") if isinstance(result, dict) else None
        if payload.get("ok") is not True or not isinstance(message_id, int):
            raise TelegramDeliveryError(
                "Telegram delivery was not confirmed"
            )
        return str(message_id)


class TelegramBotService:
    """Routes one bot while every stateful operation captures DB context."""

    def __init__(
        self,
        *,
        identity_store: Any,
        phase8_store: Any,
        sender: Any,
        conversation_service: Any | None = None,
    ) -> None:
        self._identity_store = identity_store
        self._store = phase8_store
        self._sender = sender
        self._conversation_service = conversation_service

    @staticmethod
    def _resource_id(kind: str, update_id: int) -> UUID:
        return uuid5(_TELEGRAM_NAMESPACE, f"{kind}\0{update_id}")

    @staticmethod
    def _context_label(context: dict[str, Any]) -> str:
        workspace = context.get("workspace_name") or context.get("workspace_id")
        project = context.get("project_name")
        if workspace is None:
            return "Контекст не выбран"
        return (
            f"Контекст: {workspace} / {project}"
            if project
            else f"Контекст: {workspace} / Idea Lab"
        )

    async def _send(self, message: TelegramInboundMessage, text: str) -> None:
        await self._sender.send_message(message.chat_id, text)

    async def _record(
        self,
        message: TelegramInboundMessage,
        *,
        command: str,
        outcome: str = "accepted",
        target: str | None = None,
        reason: str | None = None,
    ) -> dict[str, Any]:
        return await self._store.record_telegram_interaction(
            interaction_id=self._resource_id("interaction", message.update_id),
            telegram_user_id=message.user_id,
            telegram_chat_id=message.chat_id,
            telegram_message_id=message.message_id,
            update_id=message.update_id,
            command=command,
            content_hash=telegram_content_hash(message.text),
            outcome=outcome,
            target=target,
            reason=reason,
            trace_id=f"telegram-{message.update_id}",
        )

    async def handle_update(self, payload: dict[str, Any]) -> bool:
        """Handle one update and return whether it was a duplicate."""
        message = parse_telegram_update(payload)
        if message is None:
            return False
        identity = await self._identity_store.resolve(
            message.user_id,
            trace_id=f"telegram-identity-{message.update_id}",
        )
        if identity is None:
            await self._send(
                message,
                "Доступ к UBT OS не привязан. "
                "Попросите администратора связать ваш Telegram с workspace.",
            )
            return False
        match = _COMMAND.match(message.text.strip())
        if match is None:
            return await self._save_message(message, identity.auth_user_id)
        command = match.group(1)
        argument = (match.group(2) or "").strip()
        handler = getattr(self, f"_command_{command}", None)
        if handler is None:
            recorded = await self._record(
                message,
                command="command.unknown",
                outcome="rejected",
                reason="unknown_command",
            )
            if recorded.get("duplicate"):
                return True
            await self._send(
                message,
                "Неизвестная команда. Используйте /start для меню.",
            )
            return False
        return bool(await handler(message, argument, identity.auth_user_id))

    async def _conversation_turn(
        self,
        message: TelegramInboundMessage,
        *,
        auth_user_id: str,
        body: ConversationTurnRequest,
        command: str,
    ) -> bool:
        if self._conversation_service is None:
            raise RuntimeError("Canonical conversation service is unavailable")
        context = await self._store.telegram_context(
            telegram_user_id=message.user_id,
            trace_id=f"telegram-context-{message.update_id}",
        )
        if not context.get("workspace_id") or not context.get("thread_id"):
            recorded = await self._record(
                message,
                command=command,
                outcome="rejected",
                reason="context_not_selected",
            )
            if recorded.get("duplicate"):
                return True
            await self._send(
                message,
                "Запрос не обработан: выберите контекст командой /projects.",
            )
            return False
        try:
            response = await self._conversation_service.handle_turn(
                workspace_id=UUID(str(context["workspace_id"])),
                thread_id=UUID(str(context["thread_id"])),
                user_message_id=self._resource_id(
                    "conversation-user",
                    message.update_id,
                ),
                assistant_message_id=self._resource_id(
                    "conversation-assistant",
                    message.update_id,
                ),
                action_id=self._resource_id("action", message.update_id),
                job_id=self._resource_id("action-job", message.update_id),
                body=body,
                auth_user_id=auth_user_id,
                trace_id=f"telegram-conversation-{message.update_id}",
            )
        except Exception:
            recorded = await self._record(
                message,
                command=command,
                outcome="rejected",
                reason="canonical_responder_unavailable",
            )
            if recorded.get("duplicate"):
                return True
            await self._send(
                message,
                "Запрос не обработан: канонический responder недоступен. "
                "Действие не создано и не запущено.",
            )
            return False
        recorded = await self._record(
            message,
            command=command,
            outcome="accepted",
            target=(
                f"thread={context['thread_id']};"
                f"action={response.action.id if response.action else 'none'}"
            ),
        )
        if recorded.get("duplicate"):
            return True
        action_note = (
            "\nTyped proposal создан; "
            f"статус={response.action.status}; action_id={response.action.id}."
            if response.action is not None
            else "\nДействие не создано и не запущено."
        )
        await self._send(
            message,
            f"{response.assistant_message.content}{action_note}",
        )
        return False

    async def _save_message(
        self,
        message: TelegramInboundMessage,
        auth_user_id: str,
    ) -> bool:
        safe_content = sanitize_telegram_text(message.text)
        return await self._conversation_turn(
            message,
            auth_user_id=auth_user_id,
            body=ConversationTurnRequest(content=safe_content),
            command="conversation.turn",
        )

    async def _command_propose(
        self,
        message: TelegramInboundMessage,
        argument: str,
        auth_user_id: str,
    ) -> bool:
        action_type, separator, intent = argument.partition("|")
        action_type = action_type.strip()
        intent = intent.strip()
        if (
            not separator
            or action_type not in _TELEGRAM_ACTION_DOMAINS
            or not intent
        ):
            recorded = await self._record(
                message,
                command="action.propose",
                outcome="rejected",
                reason="invalid_typed_action",
            )
            if recorded.get("duplicate"):
                return True
            await self._send(
                message,
                "Формат: /propose report.preview | цель предложения. "
                "Разрешены только типы закрытого C1 registry.",
            )
            return False
        context = await self._store.telegram_context(
            telegram_user_id=message.user_id,
            trace_id=f"telegram-context-{message.update_id}",
        )
        project_id = context.get("project_id")
        payload: dict[str, Any] = {}
        if action_type == "runbook.checklist":
            payload = {"steps": [intent]}
        elif action_type == "report.preview":
            payload = {"report_type": "on_demand"}
        elif action_type == "task.create":
            payload = {"title": intent, "task_type": "internal_task"}
        elif action_type == "policy.propose":
            payload = {"content": {}}
        elif action_type == "project.propose":
            payload = {"summary": {"intent": intent}}
            project_id = None
        action = ActionDraft(
            project_id=project_id,
            action_domain=_TELEGRAM_ACTION_DOMAINS[action_type],
            action_type=action_type,
            intent=intent,
            rationale="Explicit typed proposal submitted through Telegram",
            expected_effect="Audited internal-only C1 handler result",
            payload=payload,
            estimated_cost_minor=0,
            risk_score=20,
            evidence={"surface": "telegram", "explicit_command": True},
            rollback_plan="Discard the internal result and reconcile the action log",
        )
        return await self._conversation_turn(
            message,
            auth_user_id=auth_user_id,
            body=ConversationTurnRequest(
                content=f"Typed proposal: {action_type}",
                action=action,
            ),
            command="action.propose",
        )

    async def _command_start(
        self,
        message: TelegramInboundMessage,
        _argument: str,
        _auth_user_id: str,
    ) -> bool:
        recorded = await self._record(message, command="menu.start")
        if recorded.get("duplicate"):
            return True
        context = await self._store.telegram_context(
            telegram_user_id=message.user_id,
            trace_id=f"telegram-context-{message.update_id}",
        )
        await self._send(
            message,
            "UBT OS\n"
            f"{self._context_label(context)}\n\n"
            "/projects — проекты и переключение\n"
            "/ideas — Idea Lab текущего workspace\n"
            "/context — текущий контекст\n"
            "/today — оперативная сводка\n"
            "/campaigns — кампании\n"
            "/reports — готовые отчёты\n"
            "/report daily|weekly — сформировать отчёт\n"
            "/alerts — активные алерты\n"
            "/costs — затраты\n"
            "/knowledge — Project Brain\n"
            "/settings — безопасные настройки\n"
            "/propose <type> | <intent> — typed proposal без auto-approval\n"
            "/approve <action-id> — подготовить подтверждение",
        )
        return False

    async def _command_projects(
        self,
        message: TelegramInboundMessage,
        _argument: str,
        _auth_user_id: str,
    ) -> bool:
        recorded = await self._record(message, command="projects.list")
        if recorded.get("duplicate"):
            return True
        projects = await self._store.telegram_projects(
            telegram_user_id=message.user_id,
            trace_id=f"telegram-projects-{message.update_id}",
        )
        if not projects:
            await self._send(message, "Доступных проектов пока нет.")
            return False
        lines = ["Доступные проекты:"]
        for item in projects[:50]:
            lines.append(
                f"• {item['workspace_name']} / {item['project_name']}\n"
                f"  /project {item['project_id']}"
            )
        await self._send(message, "\n".join(lines))
        return False

    async def _command_project(
        self,
        message: TelegramInboundMessage,
        argument: str,
        _auth_user_id: str,
    ) -> bool:
        try:
            project_id = UUID(argument)
        except ValueError:
            recorded = await self._record(
                message,
                command="context.switch",
                outcome="rejected",
                reason="invalid_project_id",
            )
            if recorded.get("duplicate"):
                return True
            await self._send(
                message,
                "Укажите UUID проекта: /project <project-id>.",
            )
            return False
        projects = await self._store.telegram_projects(
            telegram_user_id=message.user_id,
            trace_id=f"telegram-projects-{message.update_id}",
        )
        selected = next(
            (
                project
                for project in projects
                if str(project.get("project_id")) == str(project_id)
            ),
            None,
        )
        if selected is None:
            recorded = await self._record(
                message,
                command="context.switch",
                outcome="rejected",
                target=f"project={project_id}",
                reason="project_not_available",
            )
            if recorded.get("duplicate"):
                return True
            await self._send(message, "Проект недоступен для этого пользователя.")
            return False
        context = await self._store.switch_telegram_context(
            interaction_id=self._resource_id(
                "interaction",
                message.update_id,
            ),
            thread_id=self._resource_id(
                f"thread:{project_id}",
                message.user_id,
            ),
            telegram_user_id=message.user_id,
            telegram_chat_id=message.chat_id,
            telegram_message_id=message.message_id,
            update_id=message.update_id,
            workspace_id=UUID(str(selected["workspace_id"])),
            project_id=project_id,
            content_hash=telegram_content_hash(message.text),
            trace_id=f"telegram-switch-{message.update_id}",
        )
        await self._send(
            message,
            f"Контекст переключён.\n{self._context_label(context)}",
        )
        return False

    async def _command_ideas(
        self,
        message: TelegramInboundMessage,
        _argument: str,
        _auth_user_id: str,
    ) -> bool:
        context = await self._store.telegram_context(
            telegram_user_id=message.user_id,
            trace_id=f"telegram-context-{message.update_id}",
        )
        workspace_id = context.get("workspace_id")
        if not workspace_id:
            recorded = await self._record(
                message,
                command="context.switch",
                outcome="rejected",
                reason="workspace_not_selected",
            )
            if recorded.get("duplicate"):
                return True
            await self._send(
                message,
                "Сначала выберите проект командой /projects.",
            )
            return False
        switched = await self._store.switch_telegram_context(
            interaction_id=self._resource_id(
                "interaction",
                message.update_id,
            ),
            thread_id=self._resource_id(
                f"ideas:{workspace_id}",
                message.user_id,
            ),
            telegram_user_id=message.user_id,
            telegram_chat_id=message.chat_id,
            telegram_message_id=message.message_id,
            update_id=message.update_id,
            workspace_id=UUID(str(workspace_id)),
            project_id=None,
            content_hash=telegram_content_hash(message.text),
            trace_id=f"telegram-ideas-{message.update_id}",
        )
        await self._send(
            message,
            "Idea Lab активирован.\n"
            f"{self._context_label(switched)}\n"
            "Следующее обычное сообщение будет сохранено именно сюда.",
        )
        return False

    async def _command_context(
        self,
        message: TelegramInboundMessage,
        _argument: str,
        _auth_user_id: str,
    ) -> bool:
        recorded = await self._record(message, command="context.show")
        if recorded.get("duplicate"):
            return True
        context = await self._store.telegram_context(
            telegram_user_id=message.user_id,
            trace_id=f"telegram-context-{message.update_id}",
        )
        await self._send(
            message,
            f"{self._context_label(context)}\n"
            f"Версия контекста: {context.get('context_version') or '—'}",
        )
        return False

    async def _command_today(
        self,
        message: TelegramInboundMessage,
        _argument: str,
        auth_user_id: str,
    ) -> bool:
        recorded = await self._record(message, command="today.show")
        if recorded.get("duplicate"):
            return True
        workspace_id = recorded.get("workspace_id")
        if not workspace_id:
            await self._send(message, "Сначала выберите проект: /projects.")
            return False
        today = await self._store.today(
            workspace_id=UUID(str(workspace_id)),
            auth_user_id=auth_user_id,
            trace_id=f"telegram-today-{message.update_id}",
        )
        health = today.get("account_health") or {}
        await self._send(
            message,
            "Today\n"
            f"Решения: {today.get('waiting_decisions', 0)} · "
            f"паузы: {today.get('paused_actions', 0)}\n"
            f"Публикации: {today.get('publications_today', 0)} · "
            f"failed jobs: {today.get('failed_jobs', 0)}\n"
            f"Аккаунты с риском: {health.get('impaired', 0)}/"
            f"{health.get('total', 0)}\n"
            f"Конверсии: {today.get('conversions_today', 0)} · "
            f"budget alerts: {today.get('budget_alerts', 0)}\n"
            f"Knowledge updates: {today.get('knowledge_updates', 0)}",
        )
        return False

    async def _project_snapshot_command(
        self,
        message: TelegramInboundMessage,
        auth_user_id: str,
        *,
        command: str,
    ) -> tuple[bool, dict[str, Any] | None]:
        recorded = await self._record(message, command=command)
        if recorded.get("duplicate"):
            return True, None
        workspace_id = recorded.get("workspace_id")
        project_id = recorded.get("project_id")
        if not workspace_id or not project_id:
            await self._send(
                message,
                "Для этого раздела выберите проект командой /projects.",
            )
            return False, None
        snapshot = await self._store.project_360(
            workspace_id=UUID(str(workspace_id)),
            project_id=UUID(str(project_id)),
            auth_user_id=auth_user_id,
            trace_id=f"telegram-{command}-{message.update_id}",
        )
        return False, snapshot

    async def _command_campaigns(
        self,
        message: TelegramInboundMessage,
        _argument: str,
        auth_user_id: str,
    ) -> bool:
        duplicate, snapshot = await self._project_snapshot_command(
            message,
            auth_user_id,
            command="campaigns.show",
        )
        if duplicate or snapshot is None:
            return duplicate
        campaigns = snapshot.get("campaigns") or []
        lines = [f"Кампании · {snapshot['project']['name']}"]
        lines.extend(
            f"• {item['name']} — {item['status']} · {item['model']}"
            for item in campaigns[:20]
        )
        if not campaigns:
            lines.append("Пока нет кампаний.")
        await self._send(message, "\n".join(lines))
        return False

    async def _command_costs(
        self,
        message: TelegramInboundMessage,
        _argument: str,
        auth_user_id: str,
    ) -> bool:
        duplicate, snapshot = await self._project_snapshot_command(
            message,
            auth_user_id,
            command="costs.show",
        )
        if duplicate or snapshot is None:
            return duplicate
        costs = (snapshot.get("costs") or {}).get("by_currency") or {}
        lines = ["Затраты за 30 дней:"]
        lines.extend(f"• {currency}: {amount}" for currency, amount in costs.items())
        if not costs:
            lines.append("Подтверждённых затрат нет.")
        await self._send(message, "\n".join(lines))
        return False

    async def _command_knowledge(
        self,
        message: TelegramInboundMessage,
        _argument: str,
        auth_user_id: str,
    ) -> bool:
        duplicate, snapshot = await self._project_snapshot_command(
            message,
            auth_user_id,
            command="knowledge.show",
        )
        if duplicate or snapshot is None:
            return duplicate
        brain = snapshot.get("project_brain")
        if not isinstance(brain, dict):
            await self._send(message, "Project Brain ещё не сформирован.")
            return False
        await self._send(
            message,
            f"Project Brain v{brain.get('version')} · "
            f"{brain.get('title')}\n"
            f"Обновлён: {brain.get('created_at')}",
        )
        return False

    async def _command_alerts(
        self,
        message: TelegramInboundMessage,
        _argument: str,
        _auth_user_id: str,
    ) -> bool:
        recorded = await self._record(message, command="alerts.list")
        if recorded.get("duplicate"):
            return True
        workspace_id = recorded.get("workspace_id")
        if not workspace_id:
            await self._send(message, "Сначала выберите проект: /projects.")
            return False
        rows = await self._store.list_alerts(
            workspace_id=UUID(str(workspace_id)),
            project_id=(
                UUID(str(recorded["project_id"]))
                if recorded.get("project_id")
                else None
            ),
            status="open",
            cursor_created_at=None,
            cursor_id=None,
            limit=10,
            trace_id=f"telegram-alerts-{message.update_id}",
        )
        lines = ["Активные алерты:"]
        lines.extend(
            f"• [{row['severity']}] {row['message']}\n"
            f"  Причина: {row.get('cause') or row['message']}\n"
            f"  Действие: {row.get('recommended_action') or 'Проверить детали'}"
            for row in rows
        )
        if not rows:
            lines.append("Нет активных алертов.")
        await self._send(message, "\n".join(lines))
        return False

    async def _command_reports(
        self,
        message: TelegramInboundMessage,
        _argument: str,
        _auth_user_id: str,
    ) -> bool:
        recorded = await self._record(message, command="reports.list")
        if recorded.get("duplicate"):
            return True
        workspace_id = recorded.get("workspace_id")
        if not workspace_id:
            await self._send(message, "Сначала выберите проект: /projects.")
            return False
        reports = await self._store.list_reports(
            workspace_id=UUID(str(workspace_id)),
            project_id=(
                UUID(str(recorded["project_id"]))
                if recorded.get("project_id")
                else None
            ),
            cursor_created_at=None,
            cursor_id=None,
            limit=10,
            trace_id=f"telegram-reports-{message.update_id}",
        )
        lines = ["Последние отчёты:"]
        lines.extend(
            f"• {row['report_type']} · {row['status']} · "
            f"confidence={row.get('confidence') or '—'}"
            for row in reports
        )
        if not reports:
            lines.append("Отчётов пока нет. /report daily или /report weekly")
        await self._send(message, "\n".join(lines))
        return False

    async def _command_report(
        self,
        message: TelegramInboundMessage,
        argument: str,
        auth_user_id: str,
    ) -> bool:
        report_type = argument.lower()
        if report_type not in {"daily", "weekly"}:
            recorded = await self._record(
                message,
                command="report.schedule",
                outcome="rejected",
                reason="invalid_report_type",
            )
            if recorded.get("duplicate"):
                return True
            await self._send(message, "Используйте /report daily или /report weekly.")
            return False
        recorded = await self._record(
            message,
            command="report.schedule",
            target=f"type={report_type}",
        )
        if recorded.get("duplicate"):
            return True
        workspace_id = recorded.get("workspace_id")
        if not workspace_id:
            await self._send(message, "Сначала выберите проект: /projects.")
            return False
        period_end = datetime.now(UTC)
        period_start = period_end - timedelta(
            days=1 if report_type == "daily" else 7
        )
        report_id = self._resource_id("report", message.update_id)
        await self._store.schedule_report(
            report_id=report_id,
            job_id=self._resource_id("report-job", message.update_id),
            delivery_id=self._resource_id(
                "report-delivery",
                message.update_id,
            ),
            workspace_id=UUID(str(workspace_id)),
            project_id=(
                UUID(str(recorded["project_id"]))
                if recorded.get("project_id")
                else None
            ),
            auth_user_id=auth_user_id,
            report_type=report_type,
            period_start=period_start,
            period_end=period_end,
            timezone="UTC",
            requested_channel="telegram",
            idempotency_key=f"telegram-report-{message.update_id}",
            delivery={
                "telegram_user_id": message.user_id,
                "telegram_chat_id": message.chat_id,
                "recipient_hash": hashlib.sha256(
                    f"{message.user_id}\0{message.chat_id}".encode()
                ).hexdigest(),
            },
            trace_id=f"telegram-report-{message.update_id}",
        )
        await self._send(
            message,
            f"Отчёт {report_type} поставлен в надёжную очередь.\n"
            f"report_id={report_id}\n"
            "Результат придёт сюда после подтверждённой генерации.",
        )
        return False

    async def _command_settings(
        self,
        message: TelegramInboundMessage,
        _argument: str,
        _auth_user_id: str,
    ) -> bool:
        recorded = await self._record(message, command="settings.show")
        if recorded.get("duplicate"):
            return True
        await self._send(
            message,
            "Настройки безопасности:\n"
            "• контекст хранится на сервере;\n"
            "• каждое сообщение привязано к workspace/project/thread;\n"
            "• критические действия требуют /confirm;\n"
            "• секреты не выводятся в сообщения.",
        )
        return False

    async def _command_approve(
        self,
        message: TelegramInboundMessage,
        argument: str,
        _auth_user_id: str,
    ) -> bool:
        try:
            action_id = UUID(argument)
        except ValueError:
            recorded = await self._record(
                message,
                command="action.challenge",
                outcome="rejected",
                reason="invalid_action_id",
            )
            if recorded.get("duplicate"):
                return True
            await self._send(message, "Используйте /approve <action-id>.")
            return False
        context = await self._store.telegram_context(
            telegram_user_id=message.user_id,
            trace_id=f"telegram-context-{message.update_id}",
        )
        raw_token = secrets.token_urlsafe(12)
        target = (
            f"workspace={context.get('workspace_id')};"
            f"project={context.get('project_id')};action={action_id}"
        )
        confirmation = await self._store.create_telegram_confirmation(
            confirmation_id=self._resource_id(
                "confirmation",
                message.update_id,
            ),
            interaction_id=self._resource_id(
                "interaction",
                message.update_id,
            ),
            telegram_user_id=message.user_id,
            telegram_chat_id=message.chat_id,
            telegram_message_id=message.message_id,
            update_id=message.update_id,
            action_id=action_id,
            token_hash=hashlib.sha256(raw_token.encode()).hexdigest(),
            target_summary=target,
            content_hash=telegram_content_hash(message.text),
            ttl_seconds=300,
            trace_id=f"telegram-challenge-{message.update_id}",
        )
        if confirmation.get("duplicate"):
            return True
        await self._send(
            message,
            "Требуется явное подтверждение.\n"
            f"Цель: {confirmation['target_summary']}\n"
            f"Действие: {confirmation['action_type']}\n"
            f"Риск: {confirmation['risk_score']}/100\n"
            f"Стоимость: {confirmation['estimated_cost_minor']} "
            f"{confirmation.get('currency') or ''}\n"
            f"Подтвердить в течение 5 минут: /confirm {raw_token}",
        )
        return False

    async def _command_confirm(
        self,
        message: TelegramInboundMessage,
        argument: str,
        _auth_user_id: str,
    ) -> bool:
        if _CONFIRMATION_TOKEN.fullmatch(argument) is None:
            recorded = await self._record(
                message,
                command="action.confirm",
                outcome="rejected",
                reason="invalid_confirmation_token",
            )
            if recorded.get("duplicate"):
                return True
            await self._send(message, "Код подтверждения недействителен.")
            return False
        result = await self._store.confirm_telegram_action(
            interaction_id=self._resource_id(
                "interaction",
                message.update_id,
            ),
            approval_id=self._resource_id("approval", message.update_id),
            job_id=self._resource_id("action-job", message.update_id),
            telegram_user_id=message.user_id,
            telegram_chat_id=message.chat_id,
            telegram_message_id=message.message_id,
            update_id=message.update_id,
            token_hash=hashlib.sha256(argument.encode()).hexdigest(),
            content_hash=telegram_content_hash(message.text),
            idempotency_key=f"telegram-confirm-{message.update_id}",
            trace_id=f"telegram-confirm-{message.update_id}",
        )
        if result.get("duplicate"):
            return True
        if result.get("status") not in {
            "action_confirmed",
            "already_confirmed",
        }:
            await self._send(
                message,
                "Действие не подтверждено: "
                f"{result.get('status', 'confirmation_failed')}.",
            )
            return False
        await self._send(
            message,
            "Действие подтверждено и поставлено в каноническую очередь.\n"
            f"Цель: {result.get('target_summary')}\n"
            f"Статус: {result.get('action_status')}",
        )
        return False
