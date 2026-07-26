"""Migrate, verify, rotate, and replace encrypted integration credentials."""
from __future__ import annotations

import argparse
import json
import os
import sys
import uuid
from collections.abc import Iterable, Mapping
from datetime import datetime, timezone
from typing import Any

from ubt_os.core.database import get_db
from ubt_os.services.integration_credentials import (
    MIGRATION_CREDENTIAL_COLUMNS,
    CredentialContext,
    CredentialPayload,
    IntegrationCredentialError,
    IntegrationTokenCipher,
    encrypted_credential_from_row,
)
from ubt_os.utils.supabase_utils import rows

_PAGE_SIZE = 500


class IntegrationTokenCommandError(RuntimeError):
    """An operational error whose message contains no credentials."""


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _all_rows(db: Any) -> Iterable[dict[str, Any]]:
    start = 0
    while True:
        batch = rows(
            db.table("direct_publish_accounts")
            .select(MIGRATION_CREDENTIAL_COLUMNS)
            .order("id")
            .range(start, start + _PAGE_SIZE - 1)
            .execute()
        )
        yield from batch
        if len(batch) < _PAGE_SIZE:
            return
        start += _PAGE_SIZE


def _has_encrypted_payload(row: Mapping[str, Any]) -> bool:
    return all(
        row.get(field) is not None
        for field in (
            "credentials_ciphertext",
            "credentials_key_id",
            "credentials_version",
            "credentials_encrypted_at",
        )
    )


def _write_encrypted(
    db: Any,
    row_id: str,
    update: Mapping[str, Any],
) -> None:
    db.table("direct_publish_accounts").update(dict(update)).eq(
        "id",
        row_id,
    ).execute()


def status(db: Any, cipher: IntegrationTokenCipher | None) -> dict[str, int]:
    summary = {
        "total": 0,
        "encrypted": 0,
        "unencrypted": 0,
        "active_key": 0,
        "stale_key": 0,
        "unknown_key": 0,
        "encrypted_only": 0,
    }
    for row in _all_rows(db):
        summary["total"] += 1
        if not _has_encrypted_payload(row):
            summary["unencrypted"] += 1
            continue
        summary["encrypted"] += 1
        if row.get("credentials_legacy_compatible") is False:
            summary["encrypted_only"] += 1
        if cipher is None:
            continue
        key_id = row.get("credentials_key_id")
        if key_id not in cipher.key_ids:
            summary["unknown_key"] += 1
        elif key_id == cipher.active_key_id:
            summary["active_key"] += 1
        else:
            summary["stale_key"] += 1
    return summary


def backfill(
    db: Any,
    cipher: IntegrationTokenCipher,
    *,
    apply: bool,
) -> dict[str, int]:
    summary = {"total": 0, "already_encrypted": 0, "planned": 0, "updated": 0}
    for row in _all_rows(db):
        summary["total"] += 1
        if _has_encrypted_payload(row):
            summary["already_encrypted"] += 1
            continue
        context = CredentialContext.from_row(row)
        payload = CredentialPayload.from_legacy_row(row)
        encrypted = cipher.encrypt(context, payload)
        cipher.decrypt(context, encrypted)
        summary["planned"] += 1
        if apply:
            update = encrypted.as_update(_utc_now())
            update["credentials_legacy_compatible"] = True
            _write_encrypted(db, context.row_id, update)
            summary["updated"] += 1
    return summary


def verify(
    db: Any,
    cipher: IntegrationTokenCipher,
) -> tuple[dict[str, int], bool]:
    summary = {
        "total": 0,
        "verified": 0,
        "missing": 0,
        "decrypt_failed": 0,
        "legacy_mismatch": 0,
        "stale_key": 0,
    }
    for row in _all_rows(db):
        summary["total"] += 1
        if not _has_encrypted_payload(row):
            summary["missing"] += 1
            continue
        try:
            context = CredentialContext.from_row(row)
            encrypted = encrypted_credential_from_row(row)
            decrypted = cipher.decrypt(context, encrypted)
            if row.get("credentials_legacy_compatible") is not False:
                legacy = CredentialPayload.from_legacy_row(row)
                if decrypted != legacy:
                    summary["legacy_mismatch"] += 1
                    continue
            if encrypted.key_id != cipher.active_key_id:
                summary["stale_key"] += 1
            summary["verified"] += 1
        except IntegrationCredentialError:
            summary["decrypt_failed"] += 1
    valid = (
        summary["missing"] == 0
        and summary["decrypt_failed"] == 0
        and summary["legacy_mismatch"] == 0
    )
    return summary, valid


def rotate(
    db: Any,
    cipher: IntegrationTokenCipher,
    *,
    apply: bool,
) -> dict[str, int]:
    summary = {
        "total": 0,
        "active_key": 0,
        "planned": 0,
        "updated": 0,
        "missing": 0,
    }
    for row in _all_rows(db):
        summary["total"] += 1
        if not _has_encrypted_payload(row):
            summary["missing"] += 1
            continue
        context = CredentialContext.from_row(row)
        current = encrypted_credential_from_row(row)
        payload = cipher.decrypt(context, current)
        if current.key_id == cipher.active_key_id:
            summary["active_key"] += 1
            continue
        replacement = cipher.encrypt(context, payload)
        cipher.decrypt(context, replacement)
        summary["planned"] += 1
        if apply:
            _write_encrypted(
                db,
                context.row_id,
                replacement.as_update(_utc_now()),
            )
            summary["updated"] += 1
    return summary


def _read_payload_from_stdin() -> tuple[CredentialPayload, dict[str, Any]]:
    if sys.stdin.isatty():
        raise IntegrationTokenCommandError(
            "Credential JSON must be piped through stdin"
        )
    try:
        value = json.load(sys.stdin)
    except json.JSONDecodeError as exc:
        raise IntegrationTokenCommandError(
            "Credential stdin is not valid JSON"
        ) from exc
    if not isinstance(value, dict):
        raise IntegrationTokenCommandError(
            "Credential stdin must contain one JSON object"
        )
    allowed = {
        "access_token",
        "refresh_token",
        "platform_user_id",
        "extra_data",
        "platform_username",
        "token_expires_at",
    }
    if set(value) - allowed:
        raise IntegrationTokenCommandError(
            "Credential stdin contains unsupported fields"
        )
    payload = CredentialPayload.from_legacy_row(value)
    metadata = {
        field: value[field]
        for field in ("platform_username", "token_expires_at")
        if field in value
    }
    return payload, metadata


def put(
    db: Any,
    cipher: IntegrationTokenCipher,
    *,
    account_id: str,
    platform: str,
    keep_legacy_copy: bool,
) -> dict[str, int]:
    payload, metadata = _read_payload_from_stdin()
    matches = rows(
        db.table("direct_publish_accounts")
        .select("id")
        .eq("account_id", account_id)
        .eq("platform", platform)
        .limit(2)
        .execute()
    )
    if len(matches) > 1:
        raise IntegrationTokenCommandError(
            "Multiple credential rows match account and platform"
        )

    row_id = str(matches[0]["id"]) if matches else str(uuid.uuid4())
    context = CredentialContext(
        row_id=row_id,
        account_id=account_id,
        platform=platform,
    )
    encrypted = cipher.encrypt(context, payload)
    cipher.decrypt(context, encrypted)
    update = encrypted.as_update(_utc_now())
    update.update(metadata)
    update["credentials_legacy_compatible"] = keep_legacy_copy
    if keep_legacy_copy:
        update.update(
            {
                "access_token": payload.access_token,
                "refresh_token": payload.refresh_token,
                "platform_user_id": payload.platform_user_id,
                "extra_data": payload.extra_data,
            }
        )
    else:
        update.update(
            {
                "access_token": None,
                "refresh_token": None,
                "platform_user_id": None,
                "extra_data": {},
            }
        )

    if matches:
        _write_encrypted(db, row_id, update)
        return {"inserted": 0, "updated": 1, "legacy_copy": int(keep_legacy_copy)}

    update.update(
        {
            "id": row_id,
            "account_id": account_id,
            "platform": platform,
            "is_active": True,
        }
    )
    db.table("direct_publish_accounts").insert(update).execute()
    return {"inserted": 1, "updated": 0, "legacy_copy": int(keep_legacy_copy)}


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Operate encrypted direct-publishing credentials",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("status", help="Report encryption coverage counts")

    backfill_parser = subparsers.add_parser(
        "backfill",
        help="Encrypt legacy credential rows; dry-run unless --apply is set",
    )
    backfill_parser.add_argument("--apply", action="store_true")

    subparsers.add_parser("verify", help="Decrypt and validate every row")

    rotate_parser = subparsers.add_parser(
        "rotate",
        help="Re-encrypt stale rows with the active key; dry-run by default",
    )
    rotate_parser.add_argument("--apply", action="store_true")

    put_parser = subparsers.add_parser(
        "put",
        help="Read one credential JSON object from stdin and encrypt it",
    )
    put_parser.add_argument("--account-id", required=True)
    put_parser.add_argument("--platform", required=True)
    put_parser.add_argument(
        "--keep-legacy-copy",
        action="store_true",
        help="Also write plaintext columns during the parity window",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        db = get_db()
        if args.command == "status":
            has_keyring_setting = bool(
                os.getenv("INTEGRATION_TOKEN_KEYRING_JSON")
                or os.getenv("INTEGRATION_TOKEN_ACTIVE_KEY_ID")
            )
            cipher = (
                IntegrationTokenCipher.from_env()
                if has_keyring_setting
                else None
            )
        else:
            cipher = IntegrationTokenCipher.from_env()
        if args.command == "status":
            summary = status(db, cipher)
            valid = True
        elif args.command == "backfill":
            assert cipher is not None
            summary = backfill(db, cipher, apply=args.apply)
            valid = True
        elif args.command == "verify":
            assert cipher is not None
            summary, valid = verify(db, cipher)
        elif args.command == "rotate":
            assert cipher is not None
            summary = rotate(db, cipher, apply=args.apply)
            valid = summary["missing"] == 0
        else:
            assert cipher is not None
            account_id = args.account_id.strip()
            platform = args.platform.strip().lower()
            if not account_id or not platform:
                raise IntegrationTokenCommandError(
                    "Account ID and platform must be non-empty"
                )
            summary = put(
                db,
                cipher,
                account_id=account_id,
                platform=platform,
                keep_legacy_copy=args.keep_legacy_copy,
            )
            valid = True
        print(json.dumps(summary, separators=(",", ":"), sort_keys=True))
        return 0 if valid else 2
    except (IntegrationCredentialError, IntegrationTokenCommandError) as exc:
        print(f"integration-token operation failed: {exc}", file=sys.stderr)
        return 1
    except Exception:
        print(
            "integration-token operation failed: database operation failed",
            file=sys.stderr,
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
