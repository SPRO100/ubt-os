# Project-Scoped Action Decision Contract

Status: **PROPOSED CONTRACT — NOT IMPLEMENTED** (design-only; no migration, RPC,
route, or handler in this repository yet)

This defines one narrow, decision-only surface for the three safe actions a
recommendation offers today's operator: **approve**, **revise**, **reject**.
It does not define proposing an action (already covered by
`propose_action_c1_with_scale` / `POST .../orchestrator/actions`) and it does
not define executing one (deliberately out of scope — see §5).

## 0. Why this contract exists

Dashboard V4 Today already reads a recommendation from `action_proposals` via
`GET /api/v1/workspaces/{id}/projects/{id}/today` (migration 26,
`today_read_model.py`). The dashboard cannot act on it yet: the only existing
decision surface, `decide_action_c1` (migration 26,
`POST /workspaces/{id}/orchestrator/actions/{id}/approve|reject`), differs
from what Today's recommendation needs in three ways this contract corrects:

1. it is **workspace-scoped**, not project-scoped — the URL never names the
   project, so a caller cannot get a clean 404 for "this action exists, but
   not in the project you asked about";
2. approving **enqueues an execution job** (`enqueue_action_job_c1`) in the
   same transaction — Today's recommendation card must be able to record a
   decision without also being the trigger that starts execution;
3. there is **no revise transition** — `approvals.decision` only allows
   `approved`/`rejected`, even though the dashboard's own `ActionLifecycle`
   enum (`dashboard/src/v4/contracts.js`) already carries
   `REVISION_REQUESTED = 'revision_requested'` with the comment "mirrored
   from the control-surface core" — the core does not actually have it yet.

This contract does not touch `decide_action_c1` or its callers. It adds a
parallel, project-scoped, decision-only surface; the existing
workspace-scoped execute-on-approve surface keeps working unchanged for its
existing callers.

## 1. API shape

Three routes, one per decision, mirroring the existing approve/reject
naming exactly but adding the project segment and a third verb:

```text
POST /api/v1/workspaces/{workspace_id}/projects/{project_id}/actions/{action_id}/approve
POST /api/v1/workspaces/{workspace_id}/projects/{project_id}/actions/{action_id}/revise
POST /api/v1/workspaces/{workspace_id}/projects/{project_id}/actions/{action_id}/reject
```

Same BFF boundary as every other canonical route: `require_dashboard_session`
(cookie auth), `require_orchestrator_v3_enabled` (the flag `project_today`
already sits behind — this is additive to the same gate, not a new one),
`require_trusted_origin` on the mutation router, and a required
`Idempotency-Key` header (`8`–`200` chars,
`^[A-Za-z0-9._:-]+$`) — identical constraints to every existing mutation.

### Request — `ProjectActionDecisionRequest`

```python
class ProjectActionDecisionRequest(ControlModel):
    expected_status: Literal["needs_approval"] = "needs_approval"
    reason: str = Field(min_length=1, max_length=2000)
    # approve/reject: justification. revise: the revision note the author
    # sees. One field, not two -- see §10 on why this reuses `reason` rather
    # than adding a `revision_note` column.
```

`expected_status` defaults to `"needs_approval"` and is typed as a single
literal on purpose: **§2 below is not optional** — this contract only ever
accepts a decision against a proposal that is currently `needs_approval`.
The field exists so the client states its assumption explicitly (matching
`ApprovalDecisionRequest`'s existing `expected_status` field) even though
there is exactly one legal value; a future contract revision that allows
deciding from a second source status would widen this type, not remove it.

### Response — `ProjectActionDecisionResponse`

```python
class ProjectActionDecisionResponse(ControlModel):
    action_id: UUID
    workspace_id: UUID
    project_id: UUID
    status: Literal["approved", "rejected", "revision_requested"]
    previous_status: str
    decided_by_auth_user_id: UUID
    decided_at: datetime
    reason: str
    replayed: bool
```

Deliberately **not** `ActionResponse` (the 20-field read shape
`GET .../orchestrator/actions/{id}` returns). A decision confirmation does
not need `rationale`/`expected_effect`/`payload`/`policy_decision`/
`evidence`/`rollback_plan` — Today already re-reads the full recommendation
after a decision (`V4Root.jsx`'s `decide()`: "Send one decision, then
re-read rather than patching local state" — the server is the authority on
what the decision did). `replayed: true` tells the caller this exact
decision was already recorded and it received the original result, not a
new one — useful for a client that wants to distinguish "your click
succeeded" from "your click succeeded again."

## 2. Preconditions: source status

The **only** legal source status for approve, revise, or reject is
`needs_approval`. No other status may be decided through this contract —
not `approved` (already decided), not `queued`/`running` (already past
decision), not `rejected`/`revision_requested` (already decided the other
way), not `succeeded`/`failed`/etc. This is enforced twice, matching the
existing `decide_action_c1` defense-in-depth pattern:

- **API pre-check** (Python, fast-fail, mirrors `require_action_decision_role`):
  reads the current row and rejects before opening a transaction if
  `status != 'needs_approval'`.
- **RPC check** (SQL, authoritative, under a row lock): re-verifies
  `status = p_expected_status` after `SELECT ... FOR UPDATE`, so a status
  change that raced between the pre-check and the transaction is still
  caught. See §4 and §8.

## 3. State transitions

```mermaid
stateDiagram-v2
    [*] --> needs_approval : propose_action_c1_with_scale (unchanged, out of scope)
    needs_approval --> approved : approve (this contract)
    needs_approval --> revision_requested : revise (this contract)
    needs_approval --> rejected : reject (this contract)
    approved --> [*] : (execution-track transition -- separate contract, not this one)
    revision_requested --> [*] : author re-proposes via propose_action_c1_with_scale (new row, supersedes this one -- separate contract, not this one)
    rejected --> [*]
```

All three transitions are **terminal for this proposal row** within this
contract's scope — `approved`, `rejected`, and `revision_requested` are none
of them `needs_approval` again, so none of them can be decided a second time
through this contract (§2). This mirrors the existing repository convention
(`control_surfaces_core.py`'s `ActionProposal.supersedes`: "The proposal
this one replaces, when an author answered a revision") — a revision does
not mutate the original proposal back to a pending state; a new proposal,
created later through the *existing, unchanged* `propose_action_c1_with_scale`
RPC, is what supersedes it. This contract only records that a revision was
requested and why; it does not create the replacement proposal.

## 4. Approve does not enqueue execution

`decide_action_c1` calls `PERFORM enqueue_action_job_c1(...)` inside the same
transaction when `p_decision = 'approved'`, writing a `jobs` row with
`status = 'queued'` that a worker will later claim and execute.

This contract's approve transition does **not** call `enqueue_action_job_c1`,
does not insert into `jobs`, and does not call any provider, webhook, or
external API. It performs exactly two writes: `UPDATE action_proposals SET
status = 'approved', updated_at = NOW()` and one `INSERT INTO audit_events`
(§6). The proposal sits at `approved` — a status the existing `ActionStatus`
enum and `action_proposals.status` CHECK constraint already both define but
that `decide_action_c1` currently skips straight past on its way to
`queued` — until a **separate, later, execution-track contract** (explicitly
out of scope here) decides whether and how `approved` becomes `queued`. That
follow-on contract is not designed in this document; this document only
guarantees that deciding is not executing.

## 5. Scope: workspace + project + action proposal

The RPC's row lookup is three-way, not two-way:

```sql
SELECT * FROM action_proposals
WHERE id = p_action_id
  AND workspace_id = p_workspace_id
  AND project_id = p_project_id
FOR UPDATE;
```

A correct `action_id` under the correct `workspace_id` but a **different**
`project_id` than the one in the URL matches zero rows — the same "cannot
distinguish forbidden from nonexistent" 404 the repository already uses for
`get_action` (workspace-scoped) and `project_today` (`project_scope_not_found`,
§8). The API layer additionally requires the caller's session to hold an
active `workspace_members` row for `workspace_id` with a role of `owner` or
`admin` (§7) before it ever queries the action — matching
`require_action_decision_role`'s existing thresholds, reused verbatim, not
reinvented:

- `risk_score >= 80`, or `autonomy_level = 'L3_EMERGENCY_CONTROL'`, or
  `action_type` in the existing owner-only set → **owner only**;
- otherwise → **owner or admin**.

## 6. Actor, occurred_at, append-only audit

Every decision writes exactly one row to the **existing, unmodified**
`audit_events` table — the same table `today_read_model.py`'s
`decision_audit` already reads (`services/phase8.py`'s `project_today()`
query: `workspace_id`, `project_id`, ordered `created_at DESC`, limit 50).
No new audit table, no schema change here:

```sql
INSERT INTO audit_events (
    workspace_id, project_id, action_proposal_id, event_type,
    actor_type, actor_id, explanation, metadata
) VALUES (
    p_workspace_id, p_project_id, p_action_id,
    'action.' || p_decision,          -- 'action.approved' | 'action.rejected' | 'action.revision_requested'
    'user', p_auth_user_id::TEXT, btrim(p_reason),
    jsonb_build_object('decision_id', p_decision_id, 'previous_status', 'needs_approval')
);
```

`actor_type = 'user'`, `actor_id = auth_user_id` (never a session token, never
a role name alone — the same immutable identity `security_audit_events`
already requires). `occurred_at` is `audit_events.created_at`,
server-clock, set once, inside the same transaction as the status update —
never the API request time, never a client-supplied timestamp
(`today_read_model.py` already documents this exact rule for the read side:
"`audit_events.created_at` is the durable event occurrence time; the API
contract calls it `occurred_at` and never substitutes the current clock or
an action's `updated_at`" — this contract is the write side of that same
promise). `audit_events` has no `UPDATE`/`DELETE` grant in this design —
append-only by omission, the same way `approvals` already is.

## 7. Optimistic concurrency and idempotency

Two independent layers, both reused patterns, not new mechanisms:

**Optimistic concurrency** — `expected_status` (§1) compared against the
row's actual `status` **after** `SELECT ... FOR UPDATE` takes the row lock.
A caller whose view of the proposal is stale (someone else decided it, or a
status-changing event happened, between the client's read and this request)
gets `409 action_status_changed` (§8), never a silent overwrite. This is
`decide_action_c1`'s own existing check, reused unmodified: no new
concurrency primitive, no new column (`action_proposals` has no `version`
integer and does not need one — `status` plus the row lock already is the
compare-and-swap key, matching the precedent).

**Idempotency**, two layers stacked, identical to every existing mutation
(`execute_audited_idempotent` + the RPC's own second check):

1. **API layer** (`RedisIdempotencyStore`, unchanged): `SET NX EX` on
   `sha256(route + Idempotency-Key)`, TTL-bound. A retried request with the
   same key and the same body replays the cached response. A retried
   request with the same key and a **different** body → `409
   idempotency_conflict`. A request still in flight → `409
   request_in_progress` with `Retry-After: 5`.
2. **RPC layer** (new, mirrors `decide_action_c1`'s `approvals` lookup):
   a deterministic `decision_id` — `uuid5(namespace, action_id \0 actor
   \0 idempotency_key)`, computed the same way `_resource_id()` already
   computes `approval_id` — is looked up in `approvals` before deciding
   anything. If it exists and its `action_proposal_id`/`decision`/`reason`/
   `decided_by_auth_user_id` match the incoming request exactly, the RPC
   returns the **current** row unchanged and `replayed = true` — no second
   status transition, no second audit row. If it exists with **different**
   details, `RAISE EXCEPTION 'decision idempotency conflict'` (§8).

Layer 2 exists because layer 1's Redis reservation is best-effort
availability, not a durable constraint — the RPC layer is the one that
still holds even if Redis were bypassed or evicted early, the same
defense-in-depth reasoning `decide_action_c1` already applies.

## 8. Error catalog

| Condition | HTTP | `error_code` | Notes |
|---|---|---|---|
| No session cookie | 401 | `session_required` | Existing `require_dashboard_session` behavior, unchanged. |
| `ORCHESTRATOR_V3=false` | 404 | `orchestrator_v3_disabled` | Existing `require_orchestrator_v3_enabled` behavior, unchanged — production default. |
| Caller has no active role in `workspace_id` | 403 | `workspace_role_forbidden` | Existing `require_workspace_role` behavior, unchanged. |
| Caller's role is below the action's threshold | 403 | `orchestrator_owner_approval_required` / `orchestrator_final_decision_denied` | Existing `require_action_decision_role`, reused verbatim (§5). |
| Action does not exist, or exists in a **different workspace** | 404 | `action_not_found` | Existing `get_action` pattern: two-way scope means a wrong workspace looks identical to nonexistent. |
| Action exists in this workspace but a **different project** ("cross-project") | 404 | `action_not_found` | Same code as the line above, deliberately: the three-way scope (§5) makes "wrong project" and "does not exist" indistinguishable to the caller, matching `project_scope_not_found`'s own reasoning in `services/phase8.py` — never a 403 that would confirm the action's existence outside the caller's stated project. |
| Action exists, correct scope, but `status != 'needs_approval'` ("already-decided") | 409 | `action_status_changed` | Same message/code `decide_action_c1` already raises; this contract's own pre-check (§2) also short-circuits to this before opening a transaction where possible. |
| Same as above, but the client's `expected_status` was simply wrong/stale from the start ("stale-status") | 409 | `action_status_changed` | Same code — the contract does not distinguish "raced" from "was already wrong," both are "your view is not current," and the caller's remedy (re-read Today, decide again) is identical either way. |
| Same `Idempotency-Key`, different request body | 409 | `idempotency_conflict` | Existing `RedisIdempotencyStore` behavior, unchanged (§7 layer 1). |
| Same `decision_id`, different decision details | 409 | `decision_idempotency_conflict` | New at the RPC layer, same shape as `decide_action_c1`'s existing `'approval idempotency conflict'` (§7 layer 2). |
| Malformed `reason` (empty, or over 2000 chars) | 422 | (FastAPI/Pydantic validation) | `ProjectActionDecisionRequest` field constraint, standard. |
| Redis unavailable | 503 | `idempotency_unavailable` | Existing `RedisIdempotencyStore` behavior — fail closed, never silently skip the reservation. |

## 9. Minimal schema change

Two additive `ALTER TABLE` statements, no new tables, no destructive change
to `decide_action_c1`, `approvals`, or any existing row:

```sql
-- action_proposals: the ActionStatus value already exists in Python
-- (orchestrator_contracts.py's ActionStatus does not actually list it
-- either -- both need the same one-line addition) and in the dashboard
-- (ActionLifecycle.REVISION_REQUESTED, contracts.js) but not in the DB
-- constraint yet.
ALTER TABLE action_proposals DROP CONSTRAINT action_proposals_status_check;
ALTER TABLE action_proposals ADD CONSTRAINT action_proposals_status_check
    CHECK (status IN (
        'needs_approval', 'approved', 'queued', 'running', 'succeeded',
        'partially_succeeded', 'failed', 'paused', 'evaluated', 'blocked',
        'rejected', 'cancelled', 'revision_requested'
    ));

-- approvals: reuse the existing `reason` column for the revision note
-- (§1) rather than adding a revision_note column -- one third value on an
-- already-NOT-NULL, already-bounded VARCHAR(2000) column is the whole
-- change.
ALTER TABLE approvals DROP CONSTRAINT approvals_decision_check;
ALTER TABLE approvals ADD CONSTRAINT approvals_decision_check
    CHECK (decision IN ('approved', 'rejected', 'revised'));
```

Plus, outside SQL: `ActionStatus` (Python enum, `orchestrator_contracts.py`)
gains `REVISION_REQUESTED = "revision_requested"` — a one-line addition, no
existing value renumbered or removed. The dashboard needs **no** change:
`ActionLifecycle.REVISION_REQUESTED` already exists and already has a label
("На доработке") wired in `LIFECYCLE_LABELS`.

The new RPC (`decide_project_scoped_action_v1`, working name — final name
is an implementation-PR decision, not this document's) is itself pure
addition: a new `CREATE FUNCTION`, zero edits to `decide_action_c1` or any
existing function.

## 10. Rollback and migration safety

Same discipline as every migration in `deploy/`: additive-only, and the
paired `.rollback.sql` refuses to run if it would discard data, mirroring
migration 26's own rollback guard (`has_extended_currency`/`has_c1_data`
checks in `26_orchestrator_integration_spine.rollback.sql`).

- **Forward migration** (proposed number: **32**, next after
  `31_project_brain_currency_codes.sql` — not created in this PR): the two
  `ALTER TABLE ... CHECK` swaps above, plus `CREATE OR REPLACE FUNCTION
  decide_project_scoped_action_v1(...)`. Both `CHECK` swaps are backward
  compatible — every row that satisfied the old constraint still satisfies
  the new one, since the new constraint is strictly the old list plus one
  value.
- **Rollback**: reversing the `CHECK` swap is safe **only** while no row
  actually has `status = 'revision_requested'` or `approvals.decision =
  'revised'` yet. The rollback script must check for both and `RAISE
  EXCEPTION` (refuse) if either exists — the same pattern migration 26's
  own rollback already uses for `action_proposals.currency`/
  `conversation_messages.metadata`. Dropping the new RPC function is always
  safe (no table depends on its existence); it is simply not called anymore
  once the API route is removed.
- **Deploy order**: apply the migration, deploy the API with the new routes
  behind the existing `ORCHESTRATOR_V3` flag (already `false` by default —
  no new flag needed, §1), verify against a canary workspace, then treat
  wiring the dashboard's Approve/Revise/Reject buttons to these routes as a
  **separate**, later change (this document does not authorize or include
  that wiring).

## 11. How the Today read model returns the updated status

No change to `today_read_model.py` or `services/phase8.py`'s
`project_today()` query — both keep reading `action_proposals` and
`audit_events` exactly as they do today. What changes is only the data
those unchanged queries see on the *next* read, since Today is a read
model, not a subscription — the dashboard's own re-read-after-decide
pattern (`V4Root.jsx`) is what surfaces it, not a push:

- **Reject**: `status` moves to `'rejected'`, which is outside
  `project_today()`'s `action_rows` filter
  (`status in.(needs_approval,approved,queued,running)`). The next Today
  read finds no row for this action in that filter, so
  `_select_recommendation()` falls through to the next-most-recent
  candidate (or `no_saved_typed_action` if none exists) — the decided
  proposal stops being "the recommendation" automatically, no code change.
- **Revise**: `status` moves to `'revision_requested'` — also outside the
  filter (§9 adds the value to the DB constraint, not to
  `project_today()`'s status list) — same automatic drop-out as reject.
- **Approve**: `status` moves to `'approved'`, which **is already inside**
  the existing filter. The same proposal can still be selected as "the"
  recommendation on the next read (now carrying `status='approved'`)
  until either a newer proposal is created or `project_today()`'s filter
  is deliberately narrowed to exclude `approved` from "still needs
  attention." That filter change is a **follow-up to `today_read_model.py`
  itself**, not part of this decision contract, and is called out here
  precisely so it is not silently assumed — see §12.
- **Decision audit**: the new `audit_events` row has no status filter
  applied by `project_today()` at all (`order: created_at.desc,id.desc`,
  `limit: 50`) — it appears at the top of `decision_audit` on the very
  next Today read, unconditionally.

## 12. Explicitly out of scope (flagged, not designed here)

- Wiring the dashboard's Approve/Revise/Reject buttons to these routes
  (Dashboard V4, no code change — this PR is design-only).
- The execution-track contract for `approved → queued → running → ...`
  (§4) — a separate document.
- Narrowing `project_today()`'s recommendation filter to drop `approved`
  proposals from "still needs a decision" (§11) — a separate, small,
  code-bearing change to `today_read_model.py` once someone decides
  whether an approved-but-not-yet-executing recommendation should keep
  showing as "the" recommendation or hand off to a different Today block.
- The new proposal that supersedes a revised one (§3) — created through
  the existing, unchanged `propose_action_c1_with_scale` RPC.
- Any provider call, credential, external webhook, or job handler.

## 13. Sequence: approve, with a stale-status retry

```mermaid
sequenceDiagram
    participant UI as Dashboard (Today)
    participant API as POST .../actions/{id}/approve
    participant Idem as RedisIdempotencyStore
    participant RPC as decide_project_scoped_action_v1
    participant DB as action_proposals / approvals / audit_events

    UI->>API: approve(expected_status=needs_approval, reason, Idempotency-Key=K1)
    API->>Idem: SET NX EX sha256(route+K1)
    Idem-->>API: reserved (pending)
    API->>RPC: p_expected_status='needs_approval', p_decision_id=uuid5(...)
    RPC->>DB: SELECT ... FOR UPDATE
    Note over RPC,DB: status is 'approved' already (someone else decided it first)
    RPC-->>API: RAISE 'action status changed'
    API->>Idem: keep reservation (operation raised)
    API-->>UI: 409 action_status_changed

    UI->>UI: re-read Today (gets the current, already-approved recommendation)
    Note over UI: nothing left to approve -- no retry, no second request
```

## 14. Sequence: revise, idempotent retry after a network timeout

```mermaid
sequenceDiagram
    participant UI as Dashboard (Today)
    participant API as POST .../actions/{id}/revise
    participant Idem as RedisIdempotencyStore
    participant RPC as decide_project_scoped_action_v1
    participant DB as action_proposals / approvals / audit_events

    UI->>API: revise(reason="Уточнить бюджет", Idempotency-Key=K2)
    API->>Idem: SET NX EX sha256(route+K2)
    Idem-->>API: reserved (pending)
    API->>RPC: p_decision='revised', p_decision_id=uuid5(action, actor, K2)
    RPC->>DB: SELECT ... FOR UPDATE (status='needs_approval', matches expected)
    RPC->>DB: INSERT approvals (decision='revised', reason=...)
    RPC->>DB: UPDATE action_proposals SET status='revision_requested'
    RPC->>DB: INSERT audit_events (event_type='action.revision_requested')
    Note over API,UI: response never reaches the client -- connection drops
    API--xUI: (timeout, no response received)

    UI->>API: revise(reason="Уточнить бюджет", Idempotency-Key=K2)  %% same key, same body, retried
    API->>Idem: SET NX EX sha256(route+K2)
    Idem-->>API: not claimed -- existing completed response found, fingerprint matches
    API-->>UI: 200, replayed=true (cached response, no second RPC call)
```

## 15. Consistency check against existing policy/approval/audit contracts

- **Policy**: this contract does not evaluate policy — it only records a
  human decision against a proposal `propose_action_c1_with_scale` already
  policy-checked (ADR 0018: "Every action snapshots the active immutable
  `policy_versions` row and stores the deterministic policy decision" —
  unchanged, untouched by this document).
- **Approval**: reuses the `approvals` table (§9), the `approval_id`/
  `decision_id` deterministic-UUID idempotency pattern (§7), and the
  owner/admin threshold rules (§5) verbatim from `decide_action_c1` — no
  new authorization model introduced.
- **Audit**: reuses `audit_events` (§6) unmodified, with the same
  `actor_type`/`actor_id`/`explanation`/`occurred_at` shape
  `today_read_model.py` already reads and the same append-only-by-omission
  posture the table already has.
- **Idempotency**: reuses `RedisIdempotencyStore` and
  `execute_audited_idempotent` (§7) unmodified — the same
  `Idempotency-Key` header contract every existing mutation route already
  requires.
- **Divergence, stated explicitly** (not an oversight): project scope in
  the URL (§5) and no job enqueue on approve (§4) are deliberate
  differences from `decide_action_c1`, justified in §0, and both leave
  `decide_action_c1` itself completely unchanged for its existing callers.

## 16. Targeted test plan

Backend (`tests/`, mirroring the style of `tests/test_today_read_model.py`
and the existing `decide_action_c1` coverage):

1. **Preconditions** — approve/revise/reject each succeed only from
   `needs_approval`; each is rejected (409) from every other status
   (`approved`, `queued`, `running`, `rejected`, `revision_requested`,
   and at least one terminal status like `succeeded`).
2. **State transitions** — approve → `approved`, revise → `revision_requested`,
   reject → `rejected`; each writes exactly one `approvals` row and exactly
   one `audit_events` row with the correct `event_type`.
3. **Approve does not execute** — after approve, assert zero new rows in
   `jobs` and zero new rows in `action_executions`; assert
   `enqueue_action_job_c1` (or an equivalent spy) is never invoked from this
   code path, even though it is still invoked from `decide_action_c1`'s own
   tests unchanged.
4. **Scope** — workspace scope: a decision request naming a different
   `workspace_id` than the token's active workspace → 403. Project scope:
   a syntactically valid `action_id` that belongs to a different project
   inside the *same* workspace → 404 `action_not_found`, not 403 (cross-project
   case, §8). A `project_id` that does not exist at all → the same 404.
5. **Already-decided** — decide the same action twice with two different
   `Idempotency-Key`s and two different `decision_id`s (simulating two
   independent clicks, not a retry): the second call → 409
   `action_status_changed`, and only one `approvals`/`audit_events` row
   pair exists afterward.
6. **Stale-status** — client sends `expected_status='needs_approval'` but
   the row is already `approved` at request time (pre-check path) and,
   separately, a row that changes status *between* the pre-check and the
   `FOR UPDATE` lock (RPC-path race, exercised via a test that holds the
   lock open in one transaction while a second request runs) — both →
   409 `action_status_changed`.
7. **Idempotent replay** — identical `Idempotency-Key` and identical body,
   sent twice: second response has `replayed=true`, identical payload to
   the first, zero additional `approvals`/`audit_events` rows, zero
   additional status transitions.
8. **Idempotency conflict** — identical `Idempotency-Key`, different
   `reason` → 409 `idempotency_conflict` (API layer) — and, separately, a
   crafted request that reaches the RPC with a matching `decision_id` but a
   different `reason`/`decision` (simulating a Redis-bypass or eviction) →
   409 `decision_idempotency_conflict` (RPC layer, §7 layer 2 exercised
   directly).
9. **401/403/404** — no session → 401; `ORCHESTRATOR_V3=false` → 404
   (verifies the route is inert by default, matching `project_today`'s own
   coverage); authenticated but no workspace role → 403; role below the
   action's owner/admin threshold (both the generic case and the
   owner-only high-risk case) → 403 with the correct distinct `error_code`.
10. **Audit correctness** — `occurred_at` equals the transaction's server
    clock, never the request's wall-clock time or a client-supplied value;
    `actor_id` equals the authenticated user's immutable ID, never a role
    name or display name.
11. **Rollback safety** (`tests/` migration-rollback style, matching the
    existing per-migration rollback tests) — the proposed rollback for
    migration 32 refuses to run once any row has
    `status='revision_requested'` or `decision='revised'`, and succeeds
    cleanly when none exists yet.

Frontend (targeted, once wiring is a separate, later change — asserted here
only so the contract's shape is provably consumable, not implemented):

12. **Contract shape** — `canonicalClient.js`-style test asserting a mocked
    200 response validates against `ProjectActionDecisionResponse`'s field
    set with no extra/missing keys (`ControlModel`'s `extra="forbid"`
    already guarantees this server-side; the client-side test guards
    against the dashboard silently accepting a malformed response).
13. **Today re-read propagation** — after a mocked approve/revise/reject,
    a mocked subsequent `project_today()` read with the new `status`
    renders the change through the existing `todayRecommendationEnvelope`/
    `todayAuditEnvelope` mappers (§11) with no mapper changes required —
    a regression guard that this contract's response shape needs no new
    frontend mapping logic beyond what already exists.
