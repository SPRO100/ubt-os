# Recommendation Decision Mutation Parity — blocker

Status: **BLOCKED — no safe decision-only contract on the current core**

This document records the result of the Lean Ralph Loop review for Dashboard
V4 Today recommendation decisions. It intentionally introduces no endpoint,
database mutation, migration, execution path, provider call, or Dashboard
change.

## Authoritative lifecycle found

The authoritative persisted object is `action_proposals`, not the legacy
control-surfaces projection.

- `deploy/18_orchestrator_control_plane.sql` defines the durable proposal,
  `approvals`, `action_executions`, and append-only `audit_events` tables.
- `action_proposals` has project/workspace composite foreign keys and statuses
  including `needs_approval`, `approved`, `queued`, `running`, terminal result
  states, `blocked`, `rejected`, and `cancelled`.
- Although `approved` is present in the schema status check, the C1 decision
  function transitions an approval directly from `needs_approval` to `queued`;
  a new contract must not treat `approved` as an observed current state without
  an explicit lifecycle decision.
- `approvals.decision` is restricted to `approved` and `rejected`; there is no
  durable `revise` decision or revision payload in the current schema.
- `audit_events` stores `project_id`, `action_proposal_id`, `actor_type`,
  `actor_id`, `explanation`, and durable `created_at` (the Today contract
  exposes this as `occurred_at`).
- `deploy/26_orchestrator_integration_spine.sql` implements
  `decide_action_c1`. It locks the proposal, checks workspace write access,
  enforces owner/admin and owner-only high-risk rules, writes an approval and
  audit event, and uses an expected status plus deterministic approval ID for
  replay protection.

## Exact blockers

1. **Approve is not decision-only.** `decide_action_c1` changes an approved
   proposal to `queued` and calls `enqueue_action_job_c1` in the same function.
   A Today button would therefore create a durable execution job immediately.
   That violates this milestone's prohibition on execution, provider calls,
   publication, and other external side effects.

2. **Revise has no durable action-proposal contract.** The persisted approval
   constraint accepts only `approved` or `rejected`; the existing revise logic
   belongs to the legacy/in-memory control-surface lifecycle and cannot be
   safely applied to an `action_proposals` row without inventing a new
   relationship, state, audit semantics, and idempotency contract.

3. **The existing action decision route is not project-scoped.**
   `ubt_os/api/routers/orchestrator_control.py::_decide` loads an action by
   `workspace_id` and `action_id`, but its route has no `project_id` and does
   not prove that the action belongs to the project currently displayed by
   Today. A Dashboard wrapper that forwards only the action ID would leave a
   same-workspace cross-project decision path.

4. **A thin API wrapper cannot repair the atomicity gap.** Rejecting the
   enqueue after `decide_action_c1`, or writing a separate audit row in the
   API layer, would leave the proposal, approval, audit, and replay state
   non-atomic and would bypass the authoritative policy/RLS function.

5. **The current source-state guard is too broad for a new contract.**
   `decide_action_c1` checks equality with caller-supplied `p_expected_status`,
   but does not itself restrict that value to `needs_approval`. The existing
   API accepts the expected status as input. Without tightening this in the
   authoritative transaction, a caller could attempt to decide a queued,
   running, or terminal proposal.

6. **Existing replay checks are not sufficient for this surface.** The
   duplicate-proposal path does not compare every decision-relevant field,
   and the approval lookup is keyed by approval ID without a workspace
   predicate. The queue idempotency conflict also does not prove that an
   existing job has the same action payload. A Today mutation contract must
   close these gaps before claiming safe duplicate/replay behavior.

## Required unblock before implementation

A future, separately reviewed repository change must provide a durable,
provider-neutral decision contract that:

- accepts `approve`, `revise`, and `reject` for an `action_proposals` row;
- proves `(workspace_id, project_id, action_id)` scope inside the authoritative
  transaction;
- preserves owner/admin and owner-only high-risk authorization;
- records actor, occurred-at, reason, and revision data in the same durable
  transaction;
- uses expected-state plus idempotency/replay protection;
- changes no execution/job state and cannot call providers; and
- makes the subsequent project Today read return the new decision/audit state.

The implementation must also constrain the source state in the database
transaction (not only in request validation), bind every replay lookup to the
workspace/project/action tuple, and reject conflicting idempotency payloads.

That change will require an explicit migration/RPC design review. It must not
reuse the legacy control-surfaces mutation endpoint or silently broaden the
current `approvals` enum.

## Test gate left pending

No new mutation tests are claimed because no mutation was introduced. The
future implementation must add targeted tests for approve, revise, reject,
401/403/404, cross-project access, invalid source states, duplicate/replay,
conflicting idempotency payloads, actor/occurred-at audit, and refreshed Today
state. Existing lifecycle tests remain evidence of the current
`decide_action_c1` behavior only; they do not close this blocker.

## Scope confirmation

Only this documentation file is changed in this Draft PR. No production code,
migrations, Dashboard/CSS, credentials, staging, providers, jobs, or external
side effects are touched. E2/E3/E4 and production readiness remain unchanged.
