# Reconciliation runbook

Status: repository evidence only (E1). `ubt_os/core/reconciliation_core.py`
is real and tested on fixtures; assembling a real snapshot pair from a live
legacy table and a live canonical route is Runtime scope this session has
neither the credentials nor the authorization to perform.

## Scope

Comparing a legacy data source against its canonical successor for one
named domain, and reading the result honestly — including "not yet
reconciled," which is the expected answer for most domains before cutover
(`ubt_os.core.parity_matrix.summary()` names how many).

## Principle

`reconcile()` is read-only by construction, not by convention: the module
has no write method at all. Nothing this runbook describes can accidentally
mutate either side while comparing them.

## Procedure

1. Pick a domain the parity matrix marks `PARTIAL` or `PROVEN` — a
   `PLANNED` or `LEGACY_ONLY` domain has no canonical side yet, so there is
   nothing to reconcile against.
2. Fetch both snapshots independently, keyed the same way on both sides
   (e.g. by a shared id column). Neither fetch is part of
   `reconciliation_core.py` — it takes two already-fetched
   `Mapping[str, Mapping[str, Any]]` values.
3. Decide `compare_fields` **before** running the comparison, not after
   seeing the result. If the two sides use different schemas for the same
   idea (the parity-matrix audit found this for `/knowledge/kb`:
   `kb_entries` vs `knowledge_items`; and for `/system/emergency-pause`:
   `accounts.status` vs a workspace pause flag), name only the fields both
   sides are actually expected to agree on. Comparing everything for a
   `PARTIAL` domain will report it as entirely mismatched by construction,
   which is not new information — it is exactly what `PARTIAL` already
   means, and running an unbounded comparison anyway would waste the
   reader's attention on already-known ground.
4. Run `ubt_os.core.reconciliation_core.reconcile(domain, legacy,
   canonical, compare_fields=...)`.
5. Read the `ReconciliationReport`: `fully_reconciled` (bool),
   `only_legacy`/`only_canonical` (keys missing from one side), and
   `differences` (every non-matching key, sorted, each carrying both full
   records for a mismatch).

## Verification

A `ReconciliationReport` is itself the dry-run report — nothing further to
verify about the report's own honesty beyond what
`tests/test_reconciliation_core.py` already pins on fixtures (identical
snapshots reconcile fully; a missing key is reported, not dropped; a field
disagreement carries both full records, not just the field name).

## Rollback

None applies — producing a report changes nothing on either side. Acting on
a report's findings (e.g. correcting a canonical row to match the legacy
source of truth) is a separate, domain-specific write outside this
runbook's scope, and should follow that domain's own runbook
(`cost.md`'s append-only correction pattern, `project.md`'s policy
versioning, etc.) rather than a generic one.
