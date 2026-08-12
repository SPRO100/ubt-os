from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from ubt_os.api.publication_calendar_contracts import CalendarReadResponse

ROOT = Path(__file__).parents[1]


def _response(data: dict) -> dict:
    return {
        "status": "ready",
        "workspace_id": "11111111-1111-4111-8111-111111111111",
        "project_id": "22222222-2222-4222-8222-222222222222",
        "items": [{
            "entry_id": "33333333-3333-4333-8333-333333333333",
            "entry_kind": "edition",
            "version": 3,
            "data": data,
        }],
    }


def test_matching_binding_is_typed_and_canonical() -> None:
    response = CalendarReadResponse.model_validate(_response({
        "account_id": "44444444-4444-4444-8444-444444444444",
        "account_edition_ref": "55555555-5555-4555-8555-555555555555",
        "account_edition_binding": {
            "status": "available",
            "binding_id": "66666666-6666-4666-8666-666666666666",
            "account_id": "44444444-4444-4444-8444-444444444444",
            "account_edition_id": "55555555-5555-4555-8555-555555555555",
            "version": 2,
            "provenance": "account_edition_bindings",
            "reason": None,
        },
    }))
    assert response.items[0].data["account_edition_binding"]["status"] == "available"


def test_missing_binding_is_partial_not_success() -> None:
    response = CalendarReadResponse.model_validate(_response({
        "account_edition_ref": "55555555-5555-4555-8555-555555555555",
        "account_edition_binding": {
            "status": "partial",
            "binding_id": None,
            "account_id": None,
            "account_edition_id": "55555555-5555-4555-8555-555555555555",
            "version": None,
            "provenance": "account_edition_bindings",
            "reason": "canonical_binding_missing",
        },
    }))
    assert response.items[0].data["account_edition_binding"]["reason"] == "canonical_binding_missing"


def test_unavailable_binding_requires_typed_reason() -> None:
    with pytest.raises(ValidationError):
        CalendarReadResponse.model_validate(_response({
            "account_edition_binding": {"status": "unavailable"},
        }))


def test_master_binding_is_not_applicable_and_legacy_fields_are_not_identity() -> None:
    response = CalendarReadResponse.model_validate({
        "status": "ready",
        "workspace_id": "11111111-1111-4111-8111-111111111111",
        "project_id": "22222222-2222-4222-8222-222222222222",
        "items": [{
            "entry_id": "33333333-3333-4333-8333-333333333333",
            "entry_kind": "master",
            "version": 1,
            "data": {
                "account_edition_ref": "legacy-only",
                "account_edition_binding": {
                    "status": "not_applicable",
                    "provenance": "account_edition_bindings",
                    "reason": "not_applicable",
                },
            },
        }],
    })
    assert response.items[0].data["account_edition_binding"]["status"] == "not_applicable"


def test_migration_does_not_add_calendar_registry_or_backfill() -> None:
    migration = (ROOT / "deploy/38_calendar_canonical_account_edition_binding.sql").read_text(encoding="utf-8")
    assert "CREATE TABLE" not in migration
    assert "insert into account_edition_bindings select" not in migration.lower()
    assert "account_reference" not in migration
    assert "account_edition_bindings" in migration
