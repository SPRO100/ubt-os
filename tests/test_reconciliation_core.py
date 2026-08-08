"""Legacy-to-canonical reconciliation reports (C11).

Every test here runs entirely on fixtures -- deterministic in-memory
mappings, never a live database -- because C11's own E1 acceptance
criterion 3 asks for exactly that: reconciliation queries tested on
fixtures, read-only by default.
"""
from __future__ import annotations

from ubt_os.core.reconciliation_core import (
    ReconciliationDifference,
    ReconciliationStatus,
    reconcile,
)


def test_identical_snapshots_are_fully_reconciled() -> None:
    snapshot = {"a": {"status": "active"}, "b": {"status": "paused"}}
    report = reconcile("accounts", snapshot, snapshot)
    assert report.fully_reconciled is True
    assert report.matched == 2
    assert report.only_legacy == report.only_canonical == ()
    assert report.mismatched == ()


def test_two_empty_snapshots_are_vacuously_reconciled() -> None:
    report = reconcile("accounts", {}, {})
    assert report.fully_reconciled is True
    assert report.total_legacy == report.total_canonical == 0


def test_a_key_missing_from_canonical_is_reported_not_silently_dropped() -> None:
    legacy = {"a": {"status": "active"}, "b": {"status": "active"}}
    canonical = {"a": {"status": "active"}}
    report = reconcile("accounts", legacy, canonical)
    assert report.only_legacy == ("b",)
    assert report.only_canonical == ()
    assert report.fully_reconciled is False


def test_a_key_present_only_in_canonical_is_reported() -> None:
    legacy = {"a": {"status": "active"}}
    canonical = {"a": {"status": "active"}, "b": {"status": "active"}}
    report = reconcile("accounts", legacy, canonical)
    assert report.only_canonical == ("b",)
    assert report.only_legacy == ()


def test_a_field_disagreement_is_reported_with_both_full_records() -> None:
    legacy = {"a": {"status": "paused", "risk": "low"}}
    canonical = {"a": {"status": "active", "risk": "low"}}
    report = reconcile("accounts", legacy, canonical)
    assert len(report.mismatched) == 1
    diff = report.mismatched[0]
    assert diff.status is ReconciliationStatus.MISMATCHED
    assert diff.mismatched_fields == ("status",)
    # the whole record travels with the difference, not just the field that disagreed
    assert diff.legacy_value == {"status": "paused", "risk": "low"}
    assert diff.canonical_value == {"status": "active", "risk": "low"}


def test_compare_fields_bounds_the_comparison_to_a_shared_subset() -> None:
    """Two systems with genuinely different schemas -- the exact shape the
    parity-matrix audit found for kb_entries vs knowledge_items -- must not
    be reported as mismatched on every row just because the schemas differ."""
    legacy = {"a": {"status": "active", "legacy_only_field": "x"}}
    canonical = {"a": {"status": "active", "canonical_only_field": "y"}}

    unbounded = reconcile("mixed_schema", legacy, canonical)
    assert unbounded.fully_reconciled is False  # every field looks mismatched

    bounded = reconcile("mixed_schema", legacy, canonical, compare_fields=frozenset({"status"}))
    assert bounded.fully_reconciled is True


def test_a_missing_field_on_one_side_counts_as_a_mismatch() -> None:
    legacy = {"a": {"status": "active", "risk": "low"}}
    canonical = {"a": {"status": "active"}}
    report = reconcile("accounts", legacy, canonical, compare_fields=frozenset({"status", "risk"}))
    assert report.mismatched
    assert report.mismatched[0].mismatched_fields == ("risk",)


def test_differences_concatenates_all_three_categories_sorted_by_key() -> None:
    legacy = {"a": {"status": "active"}, "c": {"status": "active"}}
    canonical = {"a": {"status": "paused"}, "b": {"status": "active"}}
    report = reconcile("accounts", legacy, canonical)
    keys = [item.key for item in report.differences]
    assert keys == ["a", "b", "c"]
    statuses = {item.key: item.status for item in report.differences}
    assert statuses == {
        "a": ReconciliationStatus.MISMATCHED,
        "b": ReconciliationStatus.ONLY_CANONICAL,
        "c": ReconciliationStatus.ONLY_LEGACY,
    }


def test_differences_is_empty_when_fully_reconciled() -> None:
    snapshot = {"a": {"status": "active"}}
    report = reconcile("accounts", snapshot, snapshot)
    assert report.differences == ()


def test_the_report_is_a_pure_value_with_no_write_method() -> None:
    """Read-only by construction, not by convention: nothing on the report,
    or anywhere in the module, can mutate either snapshot."""
    import ubt_os.core.reconciliation_core as module

    for name in dir(module):
        assert not name.startswith("write"), name
        assert not name.startswith("apply"), name
        assert not name.startswith("mutate"), name
    write_like = {name for name in dir(ReconciliationDifference) if not name.startswith("_")}
    assert write_like <= {"key", "status", "legacy_value", "canonical_value", "mismatched_fields"}
