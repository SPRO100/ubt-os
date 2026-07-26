"""Operational tests for integration-token migration and rotation commands."""
from __future__ import annotations

import copy
import io
from typing import Any

from ubt_os.cli.integration_tokens import backfill, put, rotate, status, verify
from ubt_os.services.integration_credentials import IntegrationTokenCipher


class _Response:
    def __init__(self, data: list[dict[str, Any]]):
        self.data = data


class _Query:
    def __init__(self, records: list[dict[str, Any]]):
        self.records = records
        self.columns = "*"
        self.filters: list[tuple[str, Any]] = []
        self.start = 0
        self.end: int | None = None
        self.limit_value: int | None = None
        self.operation = "select"
        self.payload: dict[str, Any] = {}

    def select(self, columns: str):
        self.operation = "select"
        self.columns = columns
        return self

    def update(self, payload: dict[str, Any]):
        self.operation = "update"
        self.payload = copy.deepcopy(payload)
        return self

    def insert(self, payload: dict[str, Any]):
        self.operation = "insert"
        self.payload = copy.deepcopy(payload)
        return self

    def eq(self, field: str, value: Any):
        self.filters.append((field, value))
        return self

    def order(self, field: str):
        self.records.sort(key=lambda row: str(row.get(field)))
        return self

    def range(self, start: int, end: int):
        self.start = start
        self.end = end
        return self

    def limit(self, value: int):
        self.limit_value = value
        return self

    def execute(self):
        if self.operation == "insert":
            self.records.append(copy.deepcopy(self.payload))
            return _Response([copy.deepcopy(self.payload)])

        matches = [
            row
            for row in self.records
            if all(row.get(field) == value for field, value in self.filters)
        ]
        if self.operation == "update":
            for row in matches:
                row.update(copy.deepcopy(self.payload))
            return _Response([copy.deepcopy(row) for row in matches])

        if self.end is not None:
            matches = matches[self.start : self.end + 1]
        if self.limit_value is not None:
            matches = matches[: self.limit_value]
        fields = self.columns.split(",")
        return _Response(
            [{field: copy.deepcopy(row.get(field)) for field in fields} for row in matches]
        )


class _Db:
    def __init__(self, records: list[dict[str, Any]]):
        self.records = records

    def table(self, name: str):
        assert name == "direct_publish_accounts"
        return _Query(self.records)


def _legacy_row() -> dict[str, Any]:
    return {
        "id": "00000000-0000-0000-0000-000000000001",
        "account_id": "account-1",
        "platform": "instagram",
        "access_token": "legacy-access",
        "refresh_token": "legacy-refresh",
        "platform_user_id": "platform-user",
        "extra_data": {"ig_user_id": "ig-1"},
        "credentials_ciphertext": None,
        "credentials_key_id": None,
        "credentials_version": None,
        "credentials_encrypted_at": None,
        "credentials_legacy_compatible": True,
    }


def _cipher(active: str) -> IntegrationTokenCipher:
    return IntegrationTokenCipher(
        {
            "old-key": bytes([1]) * 32,
            "new-key": bytes([2]) * 32,
        },
        active,
    )


def test_backfill_is_dry_run_by_default_and_verify_checks_legacy_parity():
    db = _Db([_legacy_row()])

    dry_run = backfill(db, _cipher("old-key"), apply=False)
    assert dry_run == {
        "total": 1,
        "already_encrypted": 0,
        "planned": 1,
        "updated": 0,
    }
    assert db.records[0]["credentials_ciphertext"] is None

    applied = backfill(db, _cipher("old-key"), apply=True)
    assert applied["updated"] == 1
    summary, valid = verify(db, _cipher("old-key"))
    assert valid is True
    assert summary["verified"] == 1
    assert summary["legacy_mismatch"] == 0


def test_rotation_rewraps_only_stale_rows_and_preserves_legacy_marker():
    db = _Db([_legacy_row()])
    backfill(db, _cipher("old-key"), apply=True)
    original = db.records[0]["credentials_ciphertext"]

    dry_run = rotate(db, _cipher("new-key"), apply=False)
    assert dry_run["planned"] == 1
    assert db.records[0]["credentials_key_id"] == "old-key"

    applied = rotate(db, _cipher("new-key"), apply=True)
    assert applied["updated"] == 1
    assert db.records[0]["credentials_key_id"] == "new-key"
    assert db.records[0]["credentials_ciphertext"] != original
    assert db.records[0]["credentials_legacy_compatible"] is True
    _, valid = verify(db, _cipher("new-key"))
    assert valid is True


def test_put_reads_secret_from_stdin_and_marks_encrypted_only(monkeypatch):
    db = _Db([])
    monkeypatch.setattr(
        "sys.stdin",
        io.StringIO(
            '{"access_token":"new-secret","refresh_token":null,'
            '"platform_user_id":"user-1","extra_data":{"page_id":"page-1"}}'
        ),
    )

    summary = put(
        db,
        _cipher("new-key"),
        account_id="account-2",
        platform="facebook",
        keep_legacy_copy=False,
    )

    assert summary == {"inserted": 1, "updated": 0, "legacy_copy": 0}
    assert db.records[0]["access_token"] is None
    assert db.records[0]["extra_data"] == {}
    assert db.records[0]["credentials_legacy_compatible"] is False
    assert "new-secret" not in db.records[0]["credentials_ciphertext"]
    coverage = status(db, _cipher("new-key"))
    assert coverage["encrypted_only"] == 1
