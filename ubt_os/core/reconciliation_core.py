"""Legacy-to-canonical reconciliation reports (C11).

A cutover cannot be trusted on the strength of "the new system looks right"
alone -- it has to be checked against what the legacy system actually holds,
row by row, for every domain the parity matrix marks as having a canonical
successor. This module is the generic engine that comparison runs on.

It is read-only *by construction*, not by convention: there is no write path
anywhere in this file, so "reconciliation queries are read-only by default"
(C11 E1 acceptance criterion 3) is not a policy someone could forget to
apply -- the module simply has no way to mutate anything. Both sides of a
comparison are supplied as already-fetched mappings; this module performs no
I/O of its own; and it never generates the fixed-key domain snapshots -- a
Runtime adapter reads the legacy table and the canonical route and hands both
maps to :func:`reconcile`, unchanged.

A `ReconciliationReport` *is* the dry-run report C11 also names: producing
one changes nothing, by the same construction argument.
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any


class ReconciliationStatus(StrEnum):
    #: Present on both sides with the same compared fields.
    MATCHED = "matched"
    #: Present only in the legacy snapshot.
    ONLY_LEGACY = "only_legacy"
    #: Present only in the canonical snapshot.
    ONLY_CANONICAL = "only_canonical"
    #: Present on both sides, but at least one compared field disagrees.
    MISMATCHED = "mismatched"


@dataclass(frozen=True, slots=True)
class ReconciliationDifference:
    """One key's outcome. `legacy_value`/`canonical_value` are the raw
    records as supplied, not just the fields that were compared -- an
    operator resolving a mismatch needs the whole row, not only the field
    that disagreed."""

    key: str
    status: ReconciliationStatus
    legacy_value: Mapping[str, Any] | None
    canonical_value: Mapping[str, Any] | None
    mismatched_fields: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class ReconciliationReport:
    """A dry-run reconciliation report. Producing one never writes
    anything -- there is no method on this type, or anywhere in this module,
    that could."""

    domain: str
    total_legacy: int
    total_canonical: int
    matched: int
    only_legacy: tuple[str, ...] = ()
    only_canonical: tuple[str, ...] = ()
    mismatched: tuple[ReconciliationDifference, ...] = field(default_factory=tuple)

    @property
    def fully_reconciled(self) -> bool:
        """True only when every key on both sides matched exactly.

        A domain that is empty on both sides is vacuously reconciled -- there
        is nothing to disagree about -- and that is the honest reading:
        `only_legacy`/`only_canonical`/`mismatched` are all empty either way.
        """
        return not self.only_legacy and not self.only_canonical and not self.mismatched

    @property
    def differences(self) -> tuple[ReconciliationDifference, ...]:
        """Every key whose outcome was not a clean match, in one sequence.

        The three categories are mutually exclusive by construction --
        `reconcile` only ever puts a key in one of `only_legacy`,
        `only_canonical`, or `mismatched` -- so this only has to concatenate
        and sort, never merge.
        """
        combined = [
            *(ReconciliationDifference(key, ReconciliationStatus.ONLY_LEGACY, None, None) for key in self.only_legacy),
            *(ReconciliationDifference(key, ReconciliationStatus.ONLY_CANONICAL, None, None) for key in self.only_canonical),
            *self.mismatched,
        ]
        return tuple(sorted(combined, key=lambda item: item.key))


def reconcile(
    domain: str,
    legacy: Mapping[str, Mapping[str, Any]],
    canonical: Mapping[str, Mapping[str, Any]],
    *,
    compare_fields: frozenset[str] | None = None,
) -> ReconciliationReport:
    """Compare two already-fetched snapshots of the same domain, keyed the
    same way on both sides.

    `compare_fields` bounds the comparison to the fields both systems are
    actually expected to agree on -- two records from different schemas
    (the exact shape C11's parity-matrix corrections found: `kb_entries` vs
    `knowledge_items`, `accounts.status` vs a workspace pause flag) will
    disagree on field names by construction, and comparing everything would
    report every row as mismatched regardless of whether the domain is
    actually reconciled. Leaving it unset compares the two records' fields
    verbatim, for the domains where both sides genuinely share a schema.
    """
    legacy_keys = frozenset(legacy)
    canonical_keys = frozenset(canonical)
    common = legacy_keys & canonical_keys

    mismatched: list[ReconciliationDifference] = []
    matched = 0
    for key in sorted(common):
        left = legacy[key]
        right = canonical[key]
        fields = compare_fields if compare_fields is not None else frozenset(left) | frozenset(right)
        differing = tuple(
            sorted(field_name for field_name in fields if left.get(field_name) != right.get(field_name))
        )
        if differing:
            mismatched.append(
                ReconciliationDifference(
                    key=key,
                    status=ReconciliationStatus.MISMATCHED,
                    legacy_value=left,
                    canonical_value=right,
                    mismatched_fields=differing,
                )
            )
        else:
            matched += 1

    return ReconciliationReport(
        domain=domain,
        total_legacy=len(legacy_keys),
        total_canonical=len(canonical_keys),
        matched=matched,
        only_legacy=tuple(sorted(legacy_keys - canonical_keys)),
        only_canonical=tuple(sorted(canonical_keys - legacy_keys)),
        mismatched=tuple(mismatched),
    )
