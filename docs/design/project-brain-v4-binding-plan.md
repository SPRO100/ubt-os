# Project Brain V4 Binding Plan

Status: **DESIGN-ONLY — NO PRODUCTION IMPLEMENTATION**
Sole source of domain logic: PR #156 /
`docs/design/project-brain-knowledge-core-design.md` (`codex/project-brain-
knowledge-design`, merged into `codex/repository-first-core`)

This document maps PR #156's Project Brain Knowledge Core design to a future
**Project Brain** Dashboard V4 section. It adds no route, schema, migration,
worker, provider/LLM call, CSS, mock knowledge item, or Dashboard component.
Every field and endpoint below is either cited from PR #156, cited from the
already-real code PR #156 itself is grounded in (`ubt_os/services/
project_brain.py`, `ubt_os/api/routers/project_brain.py`, `ubt_os/api/
project_brain_contracts.py`, `deploy/19_project_brain.sql`), or explicitly
marked `backend-confirmation-required` — nothing here is invented to fill a
gap.

## 1. The existing Project Brain V4 UI — checked, not touched

`dashboard/src/v4/sections/ProjectBrain.jsx` already exists and is **not
modified by this plan**. It has four cards, and they are not uniformly
"legacy" — two different binding states coexist today:

- **"Знания проекта" (knowledge search) — real and authoritative.** Its
  `KnowledgeSearch` form calls `onSearchKnowledge`, wired in `V4Root.jsx`'s
  `searchKnowledge` handler to `canonical.knowledgeSearch({...scope, query})`
  → `GET /api/v1/workspaces/{workspace_id}/projects/{project_id}/knowledge/
  search` → `search_knowledge()` (`routers/project_brain.py`) →
  `ProjectBrainStore.search()` → the real `search_project_knowledge_v4` SQL
  function (`deploy/19_project_brain.sql`). This is a live, already-shipped
  binding, not a placeholder — the file's own comment already documents that
  it was deliberately pointed at the real `ProjectBrainStore`, not the
  separate, less mature `project_brain_core.py` engine (`deploy/
  28_project_brain_core.sql`, `brain_documents`/`brain_candidates`/
  `brain_data_gaps`/`brain_runs`) that PR #156 §1 also explicitly says must
  not become a second retrieval authority.
- **"Пробелы в знаниях" (gaps), "Конфликты источников" (conflicts), "Ночные
  прогоны" (nightly runs) — non-authoritative placeholders.** `V4Root.jsx`'s
  `UNSERVED_KEYS` includes `gaps`, `conflicts`, `brainRuns` verbatim — all
  three always render the generic `envelope(DataState.UNAVAILABLE, {reason:
  'no_canonical_endpoint'})`, never real data. This is not a wiring bug to
  fix here: **no list-read endpoint exists in the codebase for any of the
  three today.** `routers/project_brain.py` (read in full for this plan)
  defines exactly one write and one single-resource read for runs
  (`POST .../learning-runs`, `GET .../learning-runs/{run_id}`) and nothing at
  all for gaps or conflicts as a queryable list, even though their backing
  tables (`knowledge_conflicts`, `knowledge_relations`) exist in `deploy/
  19_project_brain.sql`.

**Conclusion for this plan:** the future V4 Project Brain section described
below is an *evolution* of the knowledge-search binding (extending what a
`KnowledgeSearchItem` already carries, per §4) plus new cards for the
still-unserved concepts (gaps, conflicts, generalized lessons, learning
runs) — not a wholesale replacement. Whether the future section keeps
`ProjectBrain.jsx`'s file/exports or replaces it is an implementation-PR
decision this design-only plan does not make.

## 2. Private knowledge scope

PR #156 §3's canonical retrieval key is `(workspace_id, project_id, query,
language, geo)`, with `PROJECT`/`MARKET`/`CAMPAIGN`/`SOURCE`/`ACCOUNT` scope
private to their project, `WORKSPACE` shared in-workspace only after
verification, and `NICHE`/`GLOBAL` safe to reuse only after an explicit
generalization step (never an automatic cross-project copy).

The real `KnowledgeScope` enum (`project_brain_contracts.py`) is `GLOBAL`,
`NICHE`, `WORKSPACE`, `PROJECT`, `MARKET`, `CAMPAIGN`, `PLATFORM`, `SOURCE`,
`ACCOUNT` — **`PLATFORM` is not covered by PR #156 §3's scope table at all.**
Whether a `PLATFORM`-scope item is private-like (`PROJECT`) or shared-like
(`WORKSPACE`) for UI purposes is `backend-confirmation-required`.

RLS and the existing workspace/project checks run before retrieval (§3);
scope mismatch fails closed with a not-found/unauthorized shape revealing no
data existence — the same fail-closed convention every other V4 section's
binding plan in this series has already followed.

## 3. Findings / hypotheses / lessons vocabulary

PR #156 §2 introduces no new enum — it maps product language onto the real
`KnowledgeType` values already in `project_brain_contracts.py`:

| Product term | `KnowledgeType` | Rule (PR #156 §2) |
|---|---|---|
| finding | `OBSERVATION`, `FACT`, `FAILURE` | an observed result; cannot be presented as a rule without verification |
| hypothesis | `HYPOTHESIS` | testable and unverified until supported by later evidence |
| lesson | `PATTERN`, `PLAYBOOK`, `DECISION` | a derived reusable statement; must retain supporting item IDs and confidence |
| experiment result | `experiment_learning_events` linked to a knowledge item | stays `PROJECT` scoped; one result cannot become a global rule automatically |

The real enum also has `RULE`, `TERM`, and `CLAIM_EVIDENCE` — **none of the
three has a product-term mapping in PR #156 §2.** Until the design is
extended, a UI encountering one of these three types should render the raw
type name honestly (the same "unknown value, show it literally" convention
`StatusPill`/`StatePill` already use elsewhere in this codebase for an
unmapped status) rather than inventing a product label for it. Marked
`backend-confirmation-required`.

## 4. Provenance, freshness, confidence, verification, invalidation

These are not `backend-confirmation-required` — `KnowledgeSearchItem`
(`project_brain_contracts.py`, the real response shape `search_knowledge()`
already returns today) is a fully typed, already-shipped contract:

```text
KnowledgeSearchItem {
  id, workspace_id, project_id?, source_id
  scope, knowledge_type, title, normalized_content
  confidence: float [0,1]
  status: candidate | active | verified | rejected
  language, geo?
  tags[]
  captured_at, valid_from?, expires_at?, review_at?
  policy_critical: bool
  approved_by_auth_user_id?
  conflict_status: "open" | null
  source_type?, source_reference?, source_title?, source_metadata?   -- only when include_sources=true (default true)
  is_stale: bool
}
```

- **Provenance**: `source_id` plus, when sources are included, `source_type`/
  `source_reference`/`source_title`/`source_metadata` — always render at
  least the source title/reference next to a claim, per PR §6's "knowledge
  without provenance is rumour" framing already in `ProjectBrain.jsx`'s own
  header comment.
- **Freshness**: `captured_at`/`valid_from`/`expires_at`/`review_at` plus the
  server-computed `is_stale` boolean — bind `is_stale` verbatim rather than
  recomputing staleness client-side from the timestamps (the same
  never-recompute-server-truth discipline the calendar/MSK-time binding plan
  already established for this codebase).
- **Confidence**: a bare `float` 0–1, no bucketing (`low`/`medium`/`high`) is
  defined anywhere in the real contract or in PR §2 — a UI that wants a
  qualitative label would be inventing a threshold PR #156 never specifies.
  Render the number (e.g. "0.82"), not a fabricated tier.
- **Verification / conflict**: `status` and `conflict_status` — `"open"`
  means this item is one side of an unresolved row in `knowledge_conflicts`;
  PR §10 ("Conflicts are shown unresolved... turning a disagreement into a
  fact") — `ProjectBrain.jsx`'s own "Конфликты источников" card already
  follows this rule for the (currently unserved) conflicts list, and any
  future knowledge-item row showing `conflict_status: "open"` must follow it
  the same way: name both sides, pick no winner.
- **Invalidation**: the search RPC (`search_project_knowledge_v4`, read in
  full for this plan) already excludes a superseded item server-side (`NOT
  EXISTS ... newer.supersedes_id = item.id AND newer.status IN
  ('active','verified')`) — a UI never needs to resolve supersession chains
  itself; what the search returns is already the current version. History
  itself (the whole chain) has no read endpoint yet — `backend-confirmation-
  required`.

## 5. "Reusable lesson only after approved promotion" — already real, with one real gap

The exact requirement is **already enforced server-side today**, not merely
designed: `search_project_knowledge_v4`'s `WHERE` clause is `item.status IN
('active', 'verified')` and `(NOT item.policy_critical OR
item.approved_by_auth_user_id IS NOT NULL)` — a `candidate` or `rejected`
item, or an unapproved `policy_critical` item, is **structurally never
returned** by the read path a UI would use. `POST /workspaces/{workspace_id}/
knowledge/{candidate_id}/verify` (`verify_knowledge()`) is the real approval
action — it requires `owner`/`admin` role (403 `knowledge_verification_denied`
otherwise) and records `reason`, `approved_by_auth_user_id`, and an audit
event. A future "promote to verified" UI control binds directly to this
endpoint; no new backend work is needed for plain candidate→verified
promotion.

**The real gap is generalization, not verification.** PR §3's "safe
generalized lesson" (a `PROJECT`-scope item becoming a `NICHE`/`GLOBAL` one
with private fields stripped, provenance retained) has no dedicated mutation
in the current code — `verify_knowledge` only flips `status`, it does not
rescope an item or strip private fields, and `record_knowledge` (create) has
no field connecting a new item to the private item(s) it was generalized
*from* beyond the generic `related_entities`/`tags` free-form fields (no
typed "generalized-from" reference exists). The exact mutation, request
shape, and required role for turning a private lesson into a reusable one is
`backend-confirmation-required`. A future UI must not synthesize this action
by client-side re-calling `record_knowledge` with a guessed `scope` and a
copied `normalized_content` — that would be exactly the "automatic
cross-project copy" PR §3 explicitly forbids.

## 6. Language / GEO boundaries — designed, not yet server-filterable

PR §3 states language and GEO are independent filters with no fallback to
another locale, and GEO is never inferred from a provider/browser default.
`KnowledgeSearchItem` does carry `language`/`geo` per item, so a UI can
*display* them today. But **the real `search_project_knowledge_v4` RPC
signature has no `p_language`/`p_geo` parameter at all** (verified by
reading the full function signature and `WHERE` clause in `deploy/
19_project_brain.sql`) — the server does not filter by language/GEO today,
only by free-text query and staleness/status/scope.

A future UI must not treat client-side filtering of an already-fetched
result set as equivalent to PR §3's designed server-side scoped retrieval —
that would silently narrow what "no results" means (a client-side-filtered
empty state looks identical to a genuine empty search, but the two are not
the same claim) and would still have fetched and briefly held items outside
the requested language/GEO in memory. The exact query parameter names and
whether "no match in the requested language/GEO" becomes `partial` or
`empty` is `backend-confirmation-required`.

## 7. Empty / partial / unavailable states

Maps directly onto the existing `DataState`/`Envelope`/`StateBlock`
machinery already used by every other V4 section:

- **Knowledge search**: `V4Root.jsx` already distinguishes "no query typed
  yet" (`NO_KNOWLEDGE_SEARCH_YET`, a `READY` envelope with `items: []` —
  correctly *not* the same claim as a completed, zero-result search) from a
  real search's own result. A genuinely empty result for a real query should
  be `DataState.EMPTY` (or `READY` with an empty list and an honest
  "ничего не найдено" — `ProjectBrain.jsx` already renders this distinction
  today via `onSearchKnowledge ? 'Ничего не найдено.' : 'Записей нет.'`).
  `unavailable` (403/`workspace_access_denied`, 5xx) must stay distinguishable
  from both.
- **Gaps / conflicts / learning runs (list views)**: honestly `unavailable`
  with `reason: 'no_canonical_endpoint'` until a real list-read endpoint
  exists — exactly what `UNSERVED_KEYS` already does. A future implementation
  PR that adds these reads must replace the *reason*, not the *shape*: a
  genuinely empty gaps list is `empty`, a genuinely empty conflicts list is
  `empty`, never conflated with "the read failed."
- **Generalized/reusable lessons**: no read endpoint exists yet at all (§5);
  until one does, this card (if built) is `unavailable` with a distinct
  reason naming the missing capability, never silently omitted or shown as
  an empty list (which would claim "we checked and there are none," a claim
  nothing here can back up yet).

## 8. What must not be shown before research/LLM/worker integration

Directly from PR §5, §7 and §9:

- No LLM-authored conclusion may be presented as a system fact — the
  responder can cite item IDs, confidence and data gaps but "cannot
  manufacture a fact, approval, action result or missing KPI" (§4). A future
  Strategy Lab retrieval UI must render exactly the cited item IDs and their
  real fields, never a paraphrase presented as if it were itself a stored,
  provenanced item.
- No nightly-run evidence may be shown as proof a real learning run executed.
  `LearningRunResponse` is a fully typed, real contract (`id`, `status`,
  `scheduled_for`, `started_at`, `completed_at`, `elapsed_seconds`,
  `spent_minor`/`cost_cap_minor`/`currency`, `significant_changes`, `digest`,
  `error_summary`) — but §7 and §9 are explicit that "no scheduler or worker
  is enabled by this document. Until a runtime worker exists, the window is a
  stored policy... not evidence that learning ran," and repository-only
  tests/fixtures are not E2/E3/E4 evidence. A future "Ночные прогоны" card
  must render whatever real rows exist (a manually `POST`-scheduled run is
  real, typed data) but must not imply nightly automation is active unless a
  real scheduler exists — `run_kind`/`status` should be shown as literal
  values, not translated into an "automation is running" narrative.
- No generalized (`NICHE`/`GLOBAL`) lesson may be shown without a real
  verification/generalization record behind it (§5's gap) — there is
  currently no way to produce one at all, so this card, if built ahead of
  that mutation existing, has nothing honest to show but "unavailable."
- Registering a new research source, external spend, or an out-of-scope
  action requires explicit owner approval (§5) — a future UI must not offer
  a control that silently enables any of the three; if these ever get a
  control, it must be gated the same way calendar transitions and media
  operations already gate every mutation in this codebase (explicit action,
  real server confirmation, no optimistic success).

## 9. Field / endpoint map for the UI

| UI need | Status | Source |
|---|---|---|
| `GET .../projects/{project_id}/knowledge/search` (query, `include_stale`, `include_sources`, `limit`) | **Defined, real, already bound** | `routers/project_brain.py`, `canonicalClient.js`'s `knowledgeSearch()` |
| `KnowledgeSearchItem` full field set (§4 above) | **Defined, real** | `project_brain_contracts.py` |
| `POST .../workspaces/{workspace_id}/knowledge/{candidate_id}/verify` (approval) | **Defined, real, not yet UI-bound** | `routers/project_brain.py` |
| `POST .../workspaces/{workspace_id}/knowledge` (record a new item/finding/hypothesis) | **Defined, real, not yet UI-bound** | `routers/project_brain.py` |
| `POST/GET .../projects/{project_id}/knowledge/passport` (niche passport snapshot) | **Defined, real, not yet UI-bound** | `routers/project_brain.py` |
| `PUT/GET .../workspaces/{workspace_id}/knowledge/learning-settings` (03:00 Europe/Moscow window policy, §5) | **Defined, real, not yet UI-bound** | `routers/project_brain.py` |
| `POST .../workspaces/{workspace_id}/knowledge/learning-runs` + `GET .../learning-runs/{run_id}` | **Defined, real, not yet UI-bound**; **no list-read exists** | `routers/project_brain.py` |
| `POST .../projects/{project_id}/knowledge/experiments` (experiment result) | **Defined, real, not yet UI-bound** | `routers/project_brain.py` |
| Language/GEO filter query params on search | Designed (§3) | **`backend-confirmation-required`** — no `p_language`/`p_geo` param exists |
| Gaps list read | Referenced by concept only (§1, existing `knowledge_relations`/no gaps table found) | **`backend-confirmation-required`** — no endpoint |
| Conflicts list read | Table (`knowledge_conflicts`) exists, no list endpoint | **`backend-confirmation-required`** |
| Learning runs list read (plural) | Only single-resource `GET .../{run_id}` exists | **`backend-confirmation-required`** |
| Safe-generalization mutation (private → `NICHE`/`GLOBAL`, §5) | Rule designed, no mutation exists | **`backend-confirmation-required`** |
| `ProjectBrainContext` Strategy Lab retrieval projection (PR §4) | Explicitly "a future typed context projection may be shaped as..." — provisional in the design itself | **`backend-confirmation-required`** |
| `PLATFORM` scope UI treatment | Enum value exists, no §3 rule | **`backend-confirmation-required`** |
| `RULE`/`TERM`/`CLAIM_EVIDENCE` product-term labels | Enum values exist, no §2 mapping | **`backend-confirmation-required`** |

## 10. Frontend acceptance / test plan for the next implementation PR

Once every `backend-confirmation-required` row above is resolved (or the
implementation PR deliberately scopes around the ones still open, the same
way the calendar lifecycle round excluded `published` for a verified reason),
the minimum test set for the paired Dashboard V4 implementation PR — mirroring
the fixture-driven (`CanonicalV4App.test.jsx`) + client-mocked
(`V4Root.test.jsx`) two-tier pattern already established in this codebase:

1. Extends, rather than duplicates, the existing knowledge-search tests: the
   real `KnowledgeSearchItem` fields (provenance, freshness, `is_stale`,
   `conflict_status`, confidence as a bare number) render as given, never
   recomputed or bucketed client-side.
2. Findings/hypotheses/lessons render with the §2 product-term labels for
   every mapped `KnowledgeType`, and an unmapped type (`RULE`/`TERM`/
   `CLAIM_EVIDENCE`) renders its literal type name rather than a guessed
   label — once §3's open question is resolved either way.
3. A `policy_critical` item without `approved_by_auth_user_id` never
   appears in results (already true server-side; a regression test pins that
   the UI doesn't defeat it by rendering a fixture shaped that way as if it
   were valid).
4. An `"open"` `conflict_status` renders both conflicting claims, picks no
   winner, and is visually distinguishable by text, not color alone.
5. A verify/approve action (once wired) calls the real `verify` endpoint
   with a required, non-empty `reason`, requires `owner`/`admin` (a `viewer`-
   role fixture shows the control disabled or the request refused, never
   silently allowed), and re-reads rather than optimistically flipping the
   item's status locally.
6. No generalized (`NICHE`/`GLOBAL`) lesson card renders any content until
   the generalization mutation exists and a real response confirms it —
   until then, an explicit `unavailable` state, never an empty list implying
   "checked, none exist."
7. Language/GEO: once server filtering exists, no cross-locale fallback is
   ever silently substituted; until then, no client-side filter is
   presented as if it were the server's own scoped result.
8. Gaps/conflicts/learning-runs list cards: honest `unavailable` with a
   named reason today; once real list endpoints exist, `empty`/`partial`/
   `unavailable` distinguished the same way every other section's tests
   already require.
9. No control anywhere lets an operator register a new research source,
   authorize external spend, or take an out-of-scope action without an
   explicit, server-confirmed approval step.
10. Full dashboard suite green, eslint clean, build + `check:v4-bundle`
    clean, CSS bundle hash unchanged (this plan and its paired
    implementation PR touch no CSS), and `ProjectBrain.jsx`'s existing
    tests continue to pass unmodified if the implementation PR extends
    rather than replaces the file.
