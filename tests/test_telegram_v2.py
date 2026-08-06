"""Unit gates for the context-safe Telegram V2 service."""
from __future__ import annotations

from typing import Any
from types import SimpleNamespace

import pytest

from ubt_os.services.telegram_bot import (
    TelegramBotService,
    TelegramInboundMessage,
    parse_telegram_update,
    sanitize_telegram_text,
)
from ubt_os.services.telegram_identity import TelegramIdentity

USER_ID = "8b58fd08-4b75-46b9-965d-c61c4c4dce8a"
WORKSPACE_ID = "11111111-1111-4111-8111-111111111111"
PROJECT_ID = "22222222-2222-4222-8222-222222222222"
THREAD_ID = "33333333-3333-4333-8333-333333333333"


class Identity:
    def __init__(self, *, bound: bool = True) -> None:
        self.bound = bound

    async def resolve(self, telegram_user_id: int, **_kwargs: Any) -> TelegramIdentity | None:
        if not self.bound:
            return None
        return TelegramIdentity(
            telegram_user_id=telegram_user_id,
            auth_user_id=USER_ID,
        )


class Sender:
    def __init__(self) -> None:
        self.messages: list[tuple[int, str]] = []

    async def send_message(self, chat_id: int, text: str) -> str:
        self.messages.append((chat_id, text))
        return str(len(self.messages))


class Store:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.duplicate = False
        self.confirm_status = "action_confirmed"

    async def telegram_context(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(("telegram_context", kwargs))
        return {
            "workspace_id": WORKSPACE_ID,
            "workspace_name": "Workspace",
            "project_id": PROJECT_ID,
            "project_name": "Project",
            "thread_id": THREAD_ID,
            "context_version": 4,
        }

    async def record_telegram_interaction(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(("record", kwargs))
        return {
            "duplicate": self.duplicate,
            "workspace_id": WORKSPACE_ID,
            "project_id": PROJECT_ID,
            "thread_id": THREAD_ID,
            "context_version": 4,
        }

    async def append_telegram_message(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(("append", kwargs))
        return {
            "duplicate": False,
            "workspace_id": WORKSPACE_ID,
            "project_id": PROJECT_ID,
            "thread_id": THREAD_ID,
            "context_version": 4,
        }

    async def today(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(("today", kwargs))
        return {
            "waiting_decisions": 1,
            "paused_actions": 0,
            "publications_today": 2,
            "failed_jobs": 0,
            "account_health": {"impaired": 1, "total": 5},
            "conversions_today": 7,
            "budget_alerts": 1,
            "knowledge_updates": 3,
        }

    async def schedule_report(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(("schedule_report", kwargs))
        return {"id": str(kwargs["report_id"]), "status": "queued"}

    async def confirm_telegram_action(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(("confirm", kwargs))
        return {
            "duplicate": False,
            "status": self.confirm_status,
            "action_status": (
                "queued" if self.confirm_status == "action_confirmed" else None
            ),
            "target_summary": "canonical target",
        }


class Conversation:
    def __init__(self, *, fail: bool = False) -> None:
        self.calls: list[dict[str, Any]] = []
        self.fail = fail

    async def handle_turn(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        if self.fail:
            raise RuntimeError("responder unavailable")
        action = None
        if kwargs["body"].action is not None:
            action = SimpleNamespace(
                id="44444444-4444-4444-8444-444444444444",
                status="needs_approval",
            )
        return SimpleNamespace(
            assistant_message=SimpleNamespace(
                content="Содержательная каноническая рекомендация"
            ),
            action=action,
        )


def _bot(
    store: Store,
    sender: Sender,
    *,
    identity: Identity | None = None,
    conversation: Conversation | None = None,
) -> TelegramBotService:
    return TelegramBotService(
        identity_store=identity or Identity(),
        phase8_store=store,
        sender=sender,
        conversation_service=conversation or Conversation(),
    )


def _payload(text: str, *, update_id: int = 100) -> dict[str, Any]:
    return {
        "update_id": update_id,
        "message": {
            "message_id": update_id,
            "from": {"id": 123456789},
            "chat": {"id": 123456789},
            "text": text,
        },
    }


def test_update_parser_rejects_invalid_ids_and_ignores_non_text_updates():
    assert parse_telegram_update({"update_id": 1, "callback_query": {}}) is None
    with pytest.raises(ValueError):
        parse_telegram_update({"update_id": True, "message": {}})
    parsed = parse_telegram_update(_payload("hello"))
    assert parsed == TelegramInboundMessage(
        update_id=100,
        user_id=123456789,
        chat_id=123456789,
        message_id=100,
        text="hello",
    )


def test_sanitizer_removes_secret_shaped_values():
    text = sanitize_telegram_text(
        "api_key=private-value Authorization: Bearer abcdefghijklmnop "
        "https://user:password@example.com/path"  # secret-scan: allow — redaction fixture
    )
    assert "private-value" not in text
    assert "abcdefghijklmnop" not in text
    assert "password@" not in text


@pytest.mark.asyncio
async def test_free_text_uses_canonical_conversation_without_false_success():
    store = Store()
    sender = Sender()
    conversation = Conversation()
    bot = _bot(store, sender, conversation=conversation)
    duplicate = await bot.handle_update(
        _payload("Идея ролика api_key=do-not-store")
    )

    assert duplicate is False
    assert "do-not-store" not in conversation.calls[0]["body"].content
    assert conversation.calls[0]["thread_id"].hex == THREAD_ID.replace("-", "")
    assert "Содержательная каноническая рекомендация" in sender.messages[0][1]
    assert "Действие не создано и не запущено" in sender.messages[0][1]


@pytest.mark.asyncio
async def test_duplicate_command_does_not_send_a_second_response():
    store = Store()
    store.duplicate = True
    sender = Sender()
    bot = _bot(store, sender)
    assert await bot.handle_update(_payload("/today")) is True
    assert sender.messages == []
    assert all(name != "today" for name, _ in store.calls)


@pytest.mark.asyncio
async def test_replayed_conversation_uses_deterministic_ids_and_no_false_reply():
    store = Store()
    store.duplicate = True
    sender = Sender()
    conversation = Conversation()
    bot = _bot(store, sender, conversation=conversation)
    assert await bot.handle_update(_payload("Повтор сообщения", update_id=104)) is True
    assert sender.messages == []
    call = conversation.calls[0]
    assert call["user_message_id"] == bot._resource_id("conversation-user", 104)
    assert call["action_id"] == bot._resource_id("action", 104)


@pytest.mark.asyncio
async def test_report_command_uses_captured_workspace_and_durable_delivery():
    store = Store()
    sender = Sender()
    bot = _bot(store, sender)
    assert await bot.handle_update(_payload("/report weekly", update_id=101)) is False
    call = next(call for name, call in store.calls if name == "schedule_report")
    assert str(call["workspace_id"]) == WORKSPACE_ID
    assert str(call["project_id"]) == PROJECT_ID
    assert call["requested_channel"] == "telegram"
    assert call["delivery"]["telegram_user_id"] == 123456789
    assert len(call["delivery"]["recipient_hash"]) == 64
    assert "надёжную очередь" in sender.messages[0][1]


@pytest.mark.asyncio
async def test_unbound_user_receives_no_project_data():
    store = Store()
    sender = Sender()
    bot = _bot(store, sender, identity=Identity(bound=False))
    assert await bot.handle_update(_payload("/today")) is False
    assert store.calls == []
    assert "не привязан" in sender.messages[0][1]


@pytest.mark.asyncio
async def test_typed_telegram_proposal_uses_same_action_contract_and_waits():
    store = Store()
    sender = Sender()
    conversation = Conversation()
    bot = _bot(store, sender, conversation=conversation)
    duplicate = await bot.handle_update(
        _payload(
            "/propose report.preview | Проверить недельный отчёт",
            update_id=102,
        )
    )
    body = conversation.calls[0]["body"]
    assert duplicate is False
    assert body.action.action_type == "report.preview"
    assert body.action.payload == {"report_type": "on_demand"}
    assert "статус=needs_approval" in sender.messages[0][1]
    assert "поставлено в каноническую очередь" not in sender.messages[0][1]


@pytest.mark.asyncio
async def test_telegram_responder_unavailable_never_reports_success():
    store = Store()
    sender = Sender()
    bot = _bot(store, sender, conversation=Conversation(fail=True))
    duplicate = await bot.handle_update(_payload("Сравни две идеи", update_id=103))
    assert duplicate is False
    assert "не обработан" in sender.messages[0][1]
    assert "не создано и не запущено" in sender.messages[0][1]


@pytest.mark.asyncio
async def test_telegram_role_denial_never_reports_action_as_confirmed():
    store = Store()
    store.confirm_status = "owner_decision_required"
    sender = Sender()
    bot = _bot(store, sender)
    duplicate = await bot.handle_update(_payload("/confirm abcdefgh", update_id=105))
    assert duplicate is False
    assert "Действие не подтверждено" in sender.messages[0][1]
    assert "поставлено в каноническую очередь" not in sender.messages[0][1]
