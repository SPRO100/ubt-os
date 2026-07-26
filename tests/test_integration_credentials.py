"""Security and rollout tests for encrypted integration credentials."""
from __future__ import annotations

import base64
import copy
import json
from dataclasses import replace
from typing import Any

import pytest

from ubt_os.services.integration_credentials import (
    CredentialContext,
    CredentialPayload,
    EncryptedCredential,
    IntegrationCredentialConfigurationError,
    IntegrationCredentialDecryptionError,
    IntegrationCredentialStore,
    IntegrationTokenCipher,
)


def _key(value: int) -> bytes:
    return bytes([value]) * 32


def _cipher(active: str = "key-2026-07") -> IntegrationTokenCipher:
    return IntegrationTokenCipher(
        {
            "key-2026-06": _key(1),
            "key-2026-07": _key(2),
        },
        active,
    )


def _context(account_id: str = "account-1") -> CredentialContext:
    return CredentialContext(
        row_id="00000000-0000-0000-0000-000000000001",
        account_id=account_id,
        platform="instagram",
    )


def _payload() -> CredentialPayload:
    return CredentialPayload(
        access_token="access-secret",
        refresh_token="refresh-secret",
        platform_user_id="platform-user",
        extra_data={
            "ig_user_id": "ig-1",
            "nested": {"client_secret": "also-protected"},
        },
    )


def test_aes_gcm_round_trip_uses_random_nonce_and_protects_full_payload():
    cipher = _cipher()
    context = _context()
    payload = _payload()

    first = cipher.encrypt(context, payload)
    second = cipher.encrypt(context, payload)

    assert first.ciphertext != second.ciphertext
    assert cipher.decrypt(context, first) == payload
    decoded = base64.urlsafe_b64decode(first.ciphertext)
    assert b"access-secret" not in decoded
    assert b"client_secret" not in decoded


def test_ciphertext_tamper_and_context_swap_fail_closed():
    cipher = _cipher()
    context = _context()
    encrypted = cipher.encrypt(context, _payload())
    blob = bytearray(base64.urlsafe_b64decode(encrypted.ciphertext))
    blob[-1] ^= 1
    tampered = replace(
        encrypted,
        ciphertext=base64.urlsafe_b64encode(blob).decode("ascii"),
    )

    with pytest.raises(
        IntegrationCredentialDecryptionError,
        match="authentication failed",
    ):
        cipher.decrypt(context, tampered)
    with pytest.raises(
        IntegrationCredentialDecryptionError,
        match="authentication failed",
    ):
        cipher.decrypt(_context("another-account"), encrypted)


def test_missing_key_and_unsupported_version_fail_without_secret_in_error():
    encrypted = _cipher().encrypt(_context(), _payload())
    old_only = IntegrationTokenCipher({"key-2026-06": _key(1)}, "key-2026-06")

    with pytest.raises(
        IntegrationCredentialDecryptionError,
        match="key is unavailable",
    ) as missing:
        old_only.decrypt(_context(), encrypted)
    assert "access-secret" not in str(missing.value)

    with pytest.raises(
        IntegrationCredentialDecryptionError,
        match="version is unsupported",
    ):
        _cipher().decrypt(_context(), replace(encrypted, version=2))


@pytest.mark.parametrize(
    ("keyring", "active", "message"),
    [
        ({}, "key-1", "absent"),
        ({"key-1": b"short"}, "key-1", "32 bytes"),
        ({"invalid key": _key(1)}, "invalid key", "ACTIVE_KEY_ID is invalid"),
    ],
)
def test_keyring_validation_is_strict(keyring, active, message):
    with pytest.raises(IntegrationCredentialConfigurationError, match=message):
        IntegrationTokenCipher(keyring, active)


def test_keyring_env_requires_valid_urlsafe_base64_and_active_key():
    encoded = base64.urlsafe_b64encode(_key(7)).decode("ascii")
    cipher = IntegrationTokenCipher.from_env(
        {
            "INTEGRATION_TOKEN_KEYRING_JSON": json.dumps({"key-1": encoded}),
            "INTEGRATION_TOKEN_ACTIVE_KEY_ID": "key-1",
        }
    )
    assert cipher.active_key_id == "key-1"

    with pytest.raises(IntegrationCredentialConfigurationError):
        IntegrationTokenCipher.from_env(
            {
                "INTEGRATION_TOKEN_KEYRING_JSON": '{"key-1":"not base64 !!"}',
                "INTEGRATION_TOKEN_ACTIVE_KEY_ID": "key-1",
            }
        )


class _Response:
    def __init__(self, data: list[dict[str, Any]]):
        self.data = data


class _Query:
    def __init__(self, records: list[dict[str, Any]], history: list[str]):
        self.records = records
        self.history = history
        self.columns = "*"
        self.filters: list[tuple[str, Any]] = []
        self.row_limit: int | None = None

    def select(self, columns: str):
        self.columns = columns
        self.history.append(columns)
        return self

    def eq(self, field: str, value: Any):
        self.filters.append((field, value))
        return self

    def limit(self, value: int):
        self.row_limit = value
        return self

    def execute(self):
        selected = [
            row
            for row in self.records
            if all(row.get(field) == value for field, value in self.filters)
        ]
        if self.row_limit is not None:
            selected = selected[: self.row_limit]
        fields = self.columns.split(",")
        return _Response(
            [{field: copy.deepcopy(row.get(field)) for field in fields} for row in selected]
        )


class _Db:
    def __init__(self, records: list[dict[str, Any]]):
        self.records = records
        self.select_history: list[str] = []

    def table(self, name: str):
        assert name == "direct_publish_accounts"
        return _Query(self.records, self.select_history)


def _legacy_row() -> dict[str, Any]:
    return {
        "id": _context().row_id,
        "account_id": _context().account_id,
        "platform": _context().platform,
        "access_token": "legacy-access",
        "refresh_token": "legacy-refresh",
        "platform_user_id": "legacy-user",
        "extra_data": {
            "ig_user_id": "ig-legacy",
            "access_token": "must-not-override",
        },
        "is_active": True,
    }


def test_legacy_store_preserves_rollout_path_and_prevents_extra_token_override():
    db = _Db([_legacy_row()])

    credentials = IntegrationCredentialStore(
        db,
        encrypted_tokens_v2=False,
    ).get("account-1", "instagram", active_only=True)

    assert credentials == {
        "ig_user_id": "ig-legacy",
        "access_token": "legacy-access",
        "refresh_token": "legacy-refresh",
    }
    assert "credentials_ciphertext" not in db.select_history[-1]
    assert "access_token" in db.select_history[-1]


def test_encrypted_store_never_selects_plaintext_columns():
    cipher = _cipher()
    row = _legacy_row()
    encrypted = cipher.encrypt(_context(), _payload())
    row.update(
        {
            "credentials_ciphertext": encrypted.ciphertext,
            "credentials_key_id": encrypted.key_id,
            "credentials_version": encrypted.version,
        }
    )
    db = _Db([row])

    credentials = IntegrationCredentialStore(
        db,
        encrypted_tokens_v2=True,
        cipher=cipher,
    ).get("account-1", "instagram", active_only=True)

    assert credentials["access_token"] == "access-secret"
    assert credentials["ig_user_id"] == "ig-1"
    assert "access_token" not in db.select_history[-1]
    assert "refresh_token" not in db.select_history[-1]
    assert "extra_data" not in db.select_history[-1]


def test_encrypted_store_has_no_per_row_plaintext_fallback():
    db = _Db([_legacy_row()])

    with pytest.raises(
        IntegrationCredentialDecryptionError,
        match="unavailable",
    ):
        IntegrationCredentialStore(
            db,
            encrypted_tokens_v2=True,
            cipher=_cipher(),
        ).get("account-1", "instagram", active_only=True)
