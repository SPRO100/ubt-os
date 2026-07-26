"""Server-side encrypted storage for direct publishing credentials."""
from __future__ import annotations

import base64
import binascii
import json
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from ubt_os.core.feature_flags import env_flag
from ubt_os.utils.supabase_utils import rows

_KEY_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_NONCE_BYTES = 12
_TAG_BYTES = 16
_VERSION = 1

LEGACY_CREDENTIAL_COLUMNS = (
    "id,account_id,platform,access_token,refresh_token,"
    "platform_user_id,extra_data"
)
ENCRYPTED_CREDENTIAL_COLUMNS = (
    "id,account_id,platform,credentials_ciphertext,"
    "credentials_key_id,credentials_version"
)
MIGRATION_CREDENTIAL_COLUMNS = (
    f"{LEGACY_CREDENTIAL_COLUMNS},credentials_ciphertext,"
    "credentials_key_id,credentials_version,credentials_encrypted_at,"
    "credentials_legacy_compatible"
)


class IntegrationCredentialError(RuntimeError):
    """Base error that never includes secret material."""


class IntegrationCredentialConfigurationError(IntegrationCredentialError):
    """The server-side encryption keyring is absent or malformed."""


class IntegrationCredentialDecryptionError(IntegrationCredentialError):
    """Encrypted credentials are absent, malformed, or fail authentication."""


@dataclass(frozen=True, slots=True)
class CredentialContext:
    """Stable database identity bound into the AEAD associated data."""

    row_id: str
    account_id: str
    platform: str

    @classmethod
    def from_row(cls, row: Mapping[str, Any]) -> CredentialContext:
        row_id = row.get("id")
        account_id = row.get("account_id")
        platform = row.get("platform")
        if not isinstance(row_id, str) or not row_id:
            raise IntegrationCredentialDecryptionError(
                "Credential row identity is incomplete"
            )
        if not isinstance(account_id, str) or not account_id:
            raise IntegrationCredentialDecryptionError(
                "Credential row identity is incomplete"
            )
        if not isinstance(platform, str) or not platform:
            raise IntegrationCredentialDecryptionError(
                "Credential row identity is incomplete"
            )
        return cls(row_id=row_id, account_id=account_id, platform=platform)

    def associated_data(self) -> bytes:
        value = {
            "account_id": self.account_id,
            "platform": self.platform,
            "row_id": self.row_id,
            "scope": "direct_publish_accounts",
            "version": _VERSION,
        }
        return json.dumps(
            value,
            ensure_ascii=True,
            separators=(",", ":"),
            sort_keys=True,
        ).encode("ascii")


@dataclass(frozen=True, slots=True)
class CredentialPayload:
    """Credential material encrypted as one authenticated document."""

    access_token: str | None
    refresh_token: str | None
    platform_user_id: str | None
    extra_data: dict[str, Any]

    @classmethod
    def from_legacy_row(cls, row: Mapping[str, Any]) -> CredentialPayload:
        access_token = _optional_string(row.get("access_token"), "access_token")
        refresh_token = _optional_string(row.get("refresh_token"), "refresh_token")
        platform_user_id = _optional_string(
            row.get("platform_user_id"),
            "platform_user_id",
        )
        extra_data = row.get("extra_data")
        if extra_data is None:
            normalized_extra: dict[str, Any] = {}
        elif isinstance(extra_data, Mapping):
            normalized_extra = dict(extra_data)
        else:
            raise IntegrationCredentialError("Credential extra_data must be an object")
        _json_bytes(normalized_extra)
        return cls(
            access_token=access_token,
            refresh_token=refresh_token,
            platform_user_id=platform_user_id,
            extra_data=normalized_extra,
        )

    @classmethod
    def from_json_bytes(cls, value: bytes) -> CredentialPayload:
        try:
            parsed = json.loads(value)
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise IntegrationCredentialDecryptionError(
                "Credential payload is not valid JSON"
            ) from exc
        if not isinstance(parsed, dict):
            raise IntegrationCredentialDecryptionError(
                "Credential payload must be an object"
            )
        try:
            return cls.from_legacy_row(parsed)
        except IntegrationCredentialError as exc:
            raise IntegrationCredentialDecryptionError(
                "Credential payload has an invalid schema"
            ) from exc

    def json_bytes(self) -> bytes:
        return _json_bytes(
            {
                "access_token": self.access_token,
                "extra_data": self.extra_data,
                "platform_user_id": self.platform_user_id,
                "refresh_token": self.refresh_token,
            }
        )

    def as_client_credentials(self) -> dict[str, Any]:
        credentials = dict(self.extra_data)
        credentials.pop("access_token", None)
        credentials.pop("refresh_token", None)
        credentials["access_token"] = self.access_token
        credentials["refresh_token"] = self.refresh_token
        return credentials


@dataclass(frozen=True, slots=True)
class EncryptedCredential:
    """Database representation of one encrypted credential payload."""

    ciphertext: str
    key_id: str
    version: int = _VERSION

    def as_update(self, encrypted_at: str) -> dict[str, Any]:
        return {
            "credentials_ciphertext": self.ciphertext,
            "credentials_key_id": self.key_id,
            "credentials_version": self.version,
            "credentials_encrypted_at": encrypted_at,
        }


class IntegrationTokenCipher:
    """AES-256-GCM credential cipher backed by a versioned server keyring."""

    def __init__(self, keys: Mapping[str, bytes], active_key_id: str):
        normalized = dict(keys)
        if not _KEY_ID_PATTERN.fullmatch(active_key_id):
            raise IntegrationCredentialConfigurationError(
                "INTEGRATION_TOKEN_ACTIVE_KEY_ID is invalid"
            )
        if active_key_id not in normalized:
            raise IntegrationCredentialConfigurationError(
                "Active integration-token key is absent from the keyring"
            )
        for key_id, key in normalized.items():
            if not _KEY_ID_PATTERN.fullmatch(key_id):
                raise IntegrationCredentialConfigurationError(
                    "Integration-token key ID is invalid"
                )
            if not isinstance(key, bytes) or len(key) != 32:
                raise IntegrationCredentialConfigurationError(
                    "Every integration-token key must contain exactly 32 bytes"
                )
        self._keys = normalized
        self.active_key_id = active_key_id

    @classmethod
    def from_env(
        cls,
        environ: Mapping[str, str] | None = None,
    ) -> IntegrationTokenCipher:
        source = os.environ if environ is None else environ
        raw_keyring = source.get("INTEGRATION_TOKEN_KEYRING_JSON", "").strip()
        active_key_id = source.get("INTEGRATION_TOKEN_ACTIVE_KEY_ID", "").strip()
        if not raw_keyring or not active_key_id:
            raise IntegrationCredentialConfigurationError(
                "Encrypted integration tokens require a keyring and active key ID"
            )
        try:
            encoded_keys = json.loads(raw_keyring)
        except json.JSONDecodeError as exc:
            raise IntegrationCredentialConfigurationError(
                "INTEGRATION_TOKEN_KEYRING_JSON is invalid"
            ) from exc
        if not isinstance(encoded_keys, dict) or not encoded_keys:
            raise IntegrationCredentialConfigurationError(
                "INTEGRATION_TOKEN_KEYRING_JSON must be a non-empty object"
            )

        decoded_keys: dict[str, bytes] = {}
        for key_id, encoded_key in encoded_keys.items():
            if not isinstance(key_id, str) or not isinstance(encoded_key, str):
                raise IntegrationCredentialConfigurationError(
                    "Integration-token keyring entries must be strings"
                )
            try:
                decoded_keys[key_id] = base64.b64decode(
                    encoded_key.encode("ascii"),
                    altchars=b"-_",
                    validate=True,
                )
            except (UnicodeEncodeError, binascii.Error, ValueError) as exc:
                raise IntegrationCredentialConfigurationError(
                    "Integration-token key material must be URL-safe base64"
                ) from exc
        return cls(decoded_keys, active_key_id)

    @property
    def key_ids(self) -> frozenset[str]:
        return frozenset(self._keys)

    def encrypt(
        self,
        context: CredentialContext,
        payload: CredentialPayload,
    ) -> EncryptedCredential:
        nonce = os.urandom(_NONCE_BYTES)
        ciphertext = AESGCM(self._keys[self.active_key_id]).encrypt(
            nonce,
            payload.json_bytes(),
            context.associated_data(),
        )
        blob = base64.urlsafe_b64encode(nonce + ciphertext).decode("ascii")
        return EncryptedCredential(
            ciphertext=blob,
            key_id=self.active_key_id,
        )

    def decrypt(
        self,
        context: CredentialContext,
        encrypted: EncryptedCredential,
    ) -> CredentialPayload:
        if encrypted.version != _VERSION:
            raise IntegrationCredentialDecryptionError(
                "Credential encryption version is unsupported"
            )
        key = self._keys.get(encrypted.key_id)
        if key is None:
            raise IntegrationCredentialDecryptionError(
                "Credential encryption key is unavailable"
            )
        try:
            blob = base64.b64decode(
                encrypted.ciphertext.encode("ascii"),
                altchars=b"-_",
                validate=True,
            )
        except (UnicodeEncodeError, binascii.Error, ValueError) as exc:
            raise IntegrationCredentialDecryptionError(
                "Credential ciphertext is malformed"
            ) from exc
        if len(blob) < _NONCE_BYTES + _TAG_BYTES:
            raise IntegrationCredentialDecryptionError(
                "Credential ciphertext is malformed"
            )
        try:
            plaintext = AESGCM(key).decrypt(
                blob[:_NONCE_BYTES],
                blob[_NONCE_BYTES:],
                context.associated_data(),
            )
        except InvalidTag as exc:
            raise IntegrationCredentialDecryptionError(
                "Credential authentication failed"
            ) from exc
        return CredentialPayload.from_json_bytes(plaintext)


class IntegrationCredentialStore:
    """Read credentials through either the legacy or encrypted rollout path."""

    def __init__(
        self,
        db: Any,
        *,
        encrypted_tokens_v2: bool | None = None,
        cipher: IntegrationTokenCipher | None = None,
        environ: Mapping[str, str] | None = None,
    ):
        self.db = db
        self.encrypted_tokens_v2 = (
            env_flag("ENCRYPTED_TOKENS_V2", environ=environ)
            if encrypted_tokens_v2 is None
            else encrypted_tokens_v2
        )
        self.cipher = cipher
        if self.encrypted_tokens_v2 and self.cipher is None:
            self.cipher = IntegrationTokenCipher.from_env(environ)

    def get(
        self,
        account_id: str | None,
        platform: str,
        *,
        active_only: bool,
    ) -> dict[str, Any]:
        selected_columns = (
            ENCRYPTED_CREDENTIAL_COLUMNS
            if self.encrypted_tokens_v2
            else LEGACY_CREDENTIAL_COLUMNS
        )
        query = (
            self.db.table("direct_publish_accounts")
            .select(selected_columns)
            .eq("platform", platform)
        )
        if account_id:
            query = query.eq("account_id", account_id)
        if active_only:
            query = query.eq("is_active", True)
        result = rows(query.limit(1).execute())
        if not result:
            return {}
        row = result[0]
        if not self.encrypted_tokens_v2:
            return CredentialPayload.from_legacy_row(row).as_client_credentials()
        if self.cipher is None:
            raise IntegrationCredentialConfigurationError(
                "Integration-token cipher is not configured"
            )
        encrypted = encrypted_credential_from_row(row)
        context = CredentialContext.from_row(row)
        return self.cipher.decrypt(context, encrypted).as_client_credentials()


def encrypted_credential_from_row(
    row: Mapping[str, Any],
) -> EncryptedCredential:
    ciphertext = row.get("credentials_ciphertext")
    key_id = row.get("credentials_key_id")
    version = row.get("credentials_version")
    if (
        not isinstance(ciphertext, str)
        or not ciphertext
        or not isinstance(key_id, str)
        or not key_id
        or not isinstance(version, int)
    ):
        raise IntegrationCredentialDecryptionError(
            "Encrypted credentials are unavailable"
        )
    return EncryptedCredential(
        ciphertext=ciphertext,
        key_id=key_id,
        version=version,
    )


def _optional_string(value: Any, field_name: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise IntegrationCredentialError(f"Credential {field_name} must be a string")
    return value


def _json_bytes(value: Any) -> bytes:
    try:
        return json.dumps(
            value,
            ensure_ascii=False,
            separators=(",", ":"),
            sort_keys=True,
        ).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise IntegrationCredentialError(
            "Credential payload must be JSON serializable"
        ) from exc
