"""Signed webhook contract and Redis replay-reservation tests."""
from __future__ import annotations

import pytest
from redis.exceptions import ConnectionError

from ubt_os.core.security import (
    SecuritySettings,
    is_authorized,
    signed_webhook_headers,
    verify_authorization,
)
from ubt_os.cli.webhook_sign import WebhookSignError, signature_output
from ubt_os.main import WebhookHandler
from ubt_os.services.webhook_replay import (
    AsyncRedisWebhookReplayStore,
    RedisWebhookReplayStore,
    WebhookReplayUnavailable,
)

NOW = 1_800_000_000
NONCE = "nonce-for-webhook-tests-0001"
SECRET = "webhook-secret"
TARGET = "/api/v1/orchestrator/chat?source=n8n"
BODY = b'{"vertical_id":"project-1","message":"run"}'


def _settings(**overrides: str) -> SecuritySettings:
    environ = {
        "SECURITY_STRICT_AUTH": "true",
        "WEBHOOK_SECRET": SECRET,
        "WEBHOOK_MAX_CLOCK_SKEW_SECONDS": "300",
        "WEBHOOK_REPLAY_TTL_SECONDS": "660",
    }
    environ.update(overrides)
    return SecuritySettings.from_env(environ)


def _headers(
    *,
    body: bytes = BODY,
    method: str = "POST",
    target: str = TARGET,
    timestamp: int = NOW,
    nonce: str = NONCE,
) -> dict[str, str]:
    return signed_webhook_headers(
        SECRET,
        body,
        method=method,
        target=target,
        timestamp=timestamp,
        nonce=nonce,
    )


class MemoryReplayStore:
    def __init__(self) -> None:
        self.keys: set[str] = set()
        self.ttls: list[int] = []

    def reserve(self, key: str, ttl_seconds: int) -> bool:
        self.ttls.append(ttl_seconds)
        if key in self.keys:
            return False
        self.keys.add(key)
        return True


class FakeSyncRedis:
    def __init__(self, results: list[bool] | None = None) -> None:
        self.results = list(results or [True])
        self.calls: list[tuple[str, str, int, bool]] = []
        self.closed = False

    def set(self, key: str, value: str, *, ex: int, nx: bool) -> bool:
        self.calls.append((key, value, ex, nx))
        return self.results.pop(0)

    def close(self) -> None:
        self.closed = True


class FakeAsyncRedis:
    def __init__(self, results: list[bool] | None = None) -> None:
        self.results = list(results or [True])
        self.calls: list[tuple[str, str, int, bool]] = []
        self.closed = False

    async def set(self, key: str, value: str, *, ex: int, nx: bool) -> bool:
        self.calls.append((key, value, ex, nx))
        return self.results.pop(0)

    async def aclose(self) -> None:
        self.closed = True


class FailingSyncRedis:
    def set(self, key: str, value: str, *, ex: int, nx: bool) -> bool:
        raise ConnectionError("redis://user:secret@internal")  # secret-scan: allow — redaction fixture

    def close(self) -> None:
        return None


class FailingAsyncRedis:
    async def set(self, key: str, value: str, *, ex: int, nx: bool) -> bool:
        raise ConnectionError("redis://user:secret@internal")  # secret-scan: allow — redaction fixture

    async def aclose(self) -> None:
        return None


def test_v1_signature_binds_body_method_path_query_timestamp_and_nonce():
    verification = verify_authorization(
        _headers(),
        BODY,
        _settings(),
        method="POST",
        target=TARGET,
        now=NOW,
    )

    assert verification.kind == "hmac-v1"
    assert verification.replay_key
    assert "nonce" not in verification.replay_key
    assert verify_authorization(
        _headers(),
        BODY + b" ",
        _settings(),
        method="POST",
        target=TARGET,
        now=NOW,
    ).authorized is False
    assert verify_authorization(
        _headers(),
        BODY,
        _settings(),
        method="GET",
        target=TARGET,
        now=NOW,
    ).authorized is False
    assert verify_authorization(
        _headers(),
        BODY,
        _settings(),
        method="POST",
        target="/api/v1/orchestrator/chat?source=other",
        now=NOW,
    ).authorized is False


@pytest.mark.parametrize("timestamp", [NOW - 301, NOW + 301])
def test_v1_signature_rejects_requests_outside_clock_window(timestamp: int):
    assert verify_authorization(
        _headers(timestamp=timestamp),
        BODY,
        _settings(),
        method="POST",
        target=TARGET,
        now=NOW,
    ).authorized is False


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("X-Webhook-Signature", "v1=ABC"),
        ("X-Webhook-Timestamp", "not-a-timestamp"),
        ("X-Webhook-Nonce", "too-short"),
    ],
)
def test_v1_signature_rejects_malformed_headers(name: str, value: str):
    headers = _headers()
    headers[name] = value

    assert verify_authorization(
        headers,
        BODY,
        _settings(),
        method="POST",
        target=TARGET,
        now=NOW,
    ).authorized is False


def test_v1_request_is_accepted_once_and_then_rejected_as_replay():
    store = MemoryReplayStore()
    headers = _headers()
    settings = _settings()

    assert is_authorized(
        headers,
        BODY,
        settings,
        method="POST",
        target=TARGET,
        replay_store=store,
        now=NOW,
    )
    assert not is_authorized(
        headers,
        BODY,
        settings,
        method="POST",
        target=TARGET,
        replay_store=store,
        now=NOW,
    )
    assert store.ttls == [660, 660]


def test_v1_request_fails_closed_without_replay_store():
    assert not is_authorized(
        _headers(),
        BODY,
        _settings(),
        method="POST",
        target=TARGET,
        now=NOW,
    )


def test_legacy_server_distinguishes_replay_and_unavailable_store(monkeypatch):
    monkeypatch.setenv("WEBHOOK_SECRET", SECRET)
    monkeypatch.setenv("WEBHOOK_SIGNATURE_V2", "true")
    monkeypatch.delenv("AGENTS_API_TOKEN", raising=False)
    handler = WebhookHandler.__new__(WebhookHandler)
    handler.command = "POST"
    handler.path = "/run/nutra"
    raw_body = b'{"vertical":"nutra"}'
    handler.headers = signed_webhook_headers(
        SECRET,
        raw_body,
        method="POST",
        target=handler.path,
        nonce="legacy-handler-replay-0001",
    )
    handler.webhook_replay_store = MemoryReplayStore()  # type: ignore[assignment]

    assert handler._authorized(raw_body)
    assert not handler._authorized(raw_body)
    assert handler._auth_failure == (409, "webhook_replay_detected")

    handler.headers = signed_webhook_headers(
        SECRET,
        raw_body,
        method="POST",
        target=handler.path,
        nonce="legacy-handler-no-store-0001",
    )
    handler.webhook_replay_store = None
    assert not handler._authorized(raw_body)
    assert handler._auth_failure == (
        503,
        "webhook_replay_protection_unavailable",
    )


def test_rollout_flag_rejects_legacy_hmac_but_keeps_bearer_rollback_path():
    import hashlib
    import hmac

    legacy_signature = hmac.new(SECRET.encode(), BODY, hashlib.sha256).hexdigest()
    settings = _settings(
        WEBHOOK_SIGNATURE_V2="true",
        AGENTS_API_TOKEN="rollback-token",
    )

    assert not verify_authorization(
        {"X-Webhook-Signature": legacy_signature},
        BODY,
        settings,
        method="POST",
        target=TARGET,
        now=NOW,
    ).authorized
    assert verify_authorization(
        {"Authorization": "Bearer rollback-token"},
        BODY,
        settings,
        method="POST",
        target=TARGET,
        now=NOW,
    ).kind == "bearer"


def test_replay_ttl_is_floored_above_both_clock_windows():
    settings = _settings(
        WEBHOOK_MAX_CLOCK_SKEW_SECONDS="120",
        WEBHOOK_REPLAY_TTL_SECONDS="1",
    )
    assert settings.webhook_replay_ttl_seconds == 300


def test_signer_uses_env_secret_without_returning_it():
    headers = signature_output(
        "post",
        TARGET,
        BODY,
        environ={"WEBHOOK_SECRET": SECRET},
    )
    timestamp = int(headers["X-Webhook-Timestamp"])

    assert SECRET not in str(headers)
    assert verify_authorization(
        headers,
        BODY,
        _settings(),
        method="POST",
        target=TARGET,
        now=timestamp,
    ).kind == "hmac-v1"


@pytest.mark.parametrize(
    ("target", "environ"),
    [
        ("https://example.com/run", {"WEBHOOK_SECRET": SECRET}),
        ("//example.com/run", {"WEBHOOK_SECRET": SECRET}),
        ("/run#fragment", {"WEBHOOK_SECRET": SECRET}),
        ("/run", {}),
    ],
)
def test_signer_rejects_unsafe_input(target: str, environ: dict[str, str]):
    with pytest.raises(WebhookSignError):
        signature_output("POST", target, BODY, environ=environ)


def test_header_builder_rejects_empty_secret():
    with pytest.raises(ValueError, match="must not be empty"):
        signed_webhook_headers(
            "",
            BODY,
            method="POST",
            target=TARGET,
        )


def test_sync_redis_store_uses_atomic_set_nx_with_expiry():
    redis = FakeSyncRedis([True, False])
    store = RedisWebhookReplayStore(None, client=redis)  # type: ignore[arg-type]

    assert store.reserve("key-1", 660)
    assert not store.reserve("key-1", 660)
    assert redis.calls == [
        ("key-1", "reserved", 660, True),
        ("key-1", "reserved", 660, True),
    ]
    store.close()
    assert redis.closed


def test_sync_redis_store_sanitizes_connection_failure():
    store = RedisWebhookReplayStore(
        None,
        client=FailingSyncRedis(),  # type: ignore[arg-type]
    )
    with pytest.raises(
        WebhookReplayUnavailable,
        match="Webhook replay store is unavailable",
    ) as exc_info:
        store.reserve("key-1", 660)
    assert "secret" not in str(exc_info.value)


@pytest.mark.asyncio
async def test_async_redis_store_uses_atomic_set_nx_with_expiry():
    redis = FakeAsyncRedis([True, False])
    store = AsyncRedisWebhookReplayStore(None, client=redis)  # type: ignore[arg-type]

    assert await store.reserve("key-1", 660)
    assert not await store.reserve("key-1", 660)
    assert redis.calls == [
        ("key-1", "reserved", 660, True),
        ("key-1", "reserved", 660, True),
    ]
    await store.aclose()
    assert redis.closed


@pytest.mark.asyncio
async def test_async_redis_store_sanitizes_connection_failure():
    store = AsyncRedisWebhookReplayStore(
        None,
        client=FailingAsyncRedis(),  # type: ignore[arg-type]
    )
    with pytest.raises(
        WebhookReplayUnavailable,
        match="Webhook replay store is unavailable",
    ) as exc_info:
        await store.reserve("key-1", 660)
    assert "secret" not in str(exc_info.value)
