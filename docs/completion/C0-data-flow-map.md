# Phase C0 — Actual Data Flow Map

Baseline: `7aed97b1cf9c051a137eb11bf05708fc182816a0`.

Legend:

- **CANONICAL** — connected repository path through canonical services;
- **LEGACY** — rollback/compatibility path;
- **NOT LINKED** — both sides exist but no production wiring connects them;
- **ABSENT** — required production component is missing;
- **TEST-ONLY** — evidence uses fake/mock/fixture and does not prove E3/E4;
- **BLOCKED** — external/staging/production evidence cannot be inspected with available access.

## 1. Canonical target versus current spine

```mermaid
flowchart LR
    UI["Dashboard / Telegram"] --> API["API v1"]
    API --> Context["Workspace + project auth"]
    Context --> Control["Orchestrator records"]
    Control --> Jobs["Durable jobs"]
    Jobs --> Checklist["Registered: runbook.checklist"]
    Jobs -. "ABSENT" .-> Research["External research"]
    Jobs -. "ABSENT" .-> Content["Content generation"]
    Jobs -. "ABSENT" .-> Publish["Publication adapter"]
    Checklist --> Audit["DB audit/result"]

    LegacyUI["Legacy UI/API"] --> LegacyAgents["Legacy agents/media/publishers"]
    LegacyAgents --> External["External providers"]
    LegacyAgents -. "NOT LINKED" .-> Content
    LegacyAgents -. "NOT LINKED" .-> Publish
```

The canonical control plane records durable state, but its only production orchestrator handler is a checklist. Legacy contains the real provider-facing routines, yet no explicit, reconciled adapter bridge exists.

## 2. Flow status summary

| Flow | Legacy | Canonical | Link status | Highest evidence |
|---|---|---|---|---|
| Orchestrator chat | implemented compatibility chat | thread/message/action persistence + checklist | **NOT LINKED** | E1 |
| Project creation | manual UI/API paths | Domain V2 create project | Strategy conversation does not execute approved action | E1 |
| Nightly learning | ad hoc research/knowledge utilities | scheduled learning + internal snapshots | external researcher **ABSENT** | E1 |
| Content generation | working agent/media routines | schema/API/lineage records | **NOT LINKED** | E1 |
| Publication | Publer/native publishers | durable publication state machine | runtime adapter **ABSENT**; tests only | E1 |
| Lead capture | manual/legacy integrations | signed/manual canonical endpoints | external form/bot/source E3 **BLOCKED** | E1 |
| Attribution | legacy analytics sync | redirect→click→lead/conversion→economics | external DNS/provider canary **BLOCKED** | E1 |
| Cost | provider-specific/ad hoc | canonical content/provider cost records | universal provider-call emission **NOT LINKED** | E1 |
| Report | legacy daily reporting | durable report API/worker | external delivery unproven | E1 |
| Alert | direct legacy Telegram | canonical alert state + Telegram worker | real delivery/binding **BLOCKED** | E1 |

## 3. Orchestrator chat

```mermaid
sequenceDiagram
    participant D as Dashboard
    participant C as Canonical control API
    participant J as Durable job
    participant R as Handler registry
    participant L as Legacy chat

    D->>C: thread/message/action records
    C->>J: approved action job
    J->>R: handler lookup
    R-->>J: only runbook.checklist
    D->>L: compatibility /api/v1/orchestrator/chat
    Note over C,L: Two paths exist; no canonical conversation-to-domain spine
```

Status: **CANONICAL RECORDING + LEGACY CHAT, NOT LINKED**. There is no canonical assistant response lifecycle, policy proposal that maps to a typed domain command, or registered downstream handler. `StrategyView` is read-only recommendations rather than this sequence.

## 4. Project creation

```text
Dashboard form / API client
→ authenticated Domain V2 POST /workspaces/{workspace}/projects
→ workspace-bound RPC/service
→ PostgreSQL project + audit
```

Status: **CANONICAL E1** for direct creation. The required conversational path:

```text
conversation → proposal → owner approval → typed create-project action → durable job
```

is **ABSENT/NOT LINKED**. No E2 restart/idempotency trace was available.

## 5. Nightly learning

```text
learning settings/schedule
→ Project Brain learning run
→ queued items: offer | source | project_state
→ inspect_internal_snapshot
→ normalized digest/result in PostgreSQL
```

Status: **CANONICAL INTERNAL E1**. HTTP/search/research adapter, approved external source retrieval, prompt-injection controls for external content, provider cost and E3 source evidence are **ABSENT**. Tests prove state transitions only.

## 6. Content generation

```mermaid
flowchart LR
    Manual["Dashboard/API manual writes"] --> Entities["Brand → blueprint → master → revision → variant → edition"]
    Entities --> Lineage["Canonical lineage/cost records"]
    Legacy["Legacy A21/A19/A25/A30 pipelines"] --> Asset["Generated text/media/voice"]
    Asset --> LegacyStorage["Legacy storage/queue"]
    Asset -. "NOT LINKED" .-> Entities
    Lineage -. "NO HANDLER" .-> Asset
```

Status: **CANONICAL DATA MODEL + LEGACY GENERATION, NOT LINKED**. No canonical handler proves an edition artifact was generated, stored and charged by one idempotent run. Manual records/fixtures are not generation evidence.

## 7. Publication

```text
canonical publication draft
→ owner approval
→ durable generic/publication job
→ PublicationAdapterRegistry()
→ adapter lookup fails closed because registry is empty
```

Parallel legacy path:

```text
legacy /publish/direct or /publish/bulk
→ Publer/native publisher
→ legacy direct_publish_jobs/platform response
```

Status: canonical control state **E1**, real canonical publication **ABSENT**. Legacy and canonical are **NOT LINKED**. Test canary adapters and inserted `platform_posts` rows are explicitly not E3; no real platform post ID was found in evidence.

## 8. Lead capture

```text
external source (unproven)
→ signed postback endpoint
→ HMAC timestamp/replay/source allowlist
→ normalized lead/conversion service
→ dedupe/idempotency
→ PostgreSQL
```

There is also a dashboard-session manual endpoint and pilot-specific signed/manual endpoints.

Status: endpoint/validation **CANONICAL E1**; form/bot/webhook provider adapter and real remote request **BLOCKED E3**. A manual API call or fixture row cannot be counted as external capture.

## 9. Attribution

```mermaid
flowchart LR
    Link["Tracking link"] --> Redirect["Public /r/{slug}"]
    Redirect --> Click["click event"]
    Click --> Lead["lead event"]
    Lead --> Conversion["conversion event"]
    Conversion --> Rule["attribution rule/window"]
    Rule --> Economics["report/economics"]
    Domain["Real DNS/TLS domain"] -. "BLOCKED" .-> Redirect
    Provider["Real provider postback"] -. "BLOCKED" .-> Lead
```

Status: SQL/API chain **CANONICAL E1**. Real domain/DNS/TLS, external click/postback, provider mapping and production totals are **BLOCKED**. Mixed-currency correctness has repository logic/tests, but no production data reconciliation.

## 10. Cost

```text
manual/API cost event OR content cost event
→ normalized amount/currency/provider/project
→ PostgreSQL append-only cost tables
→ economics/report views
```

Status: **PARTIAL CANONICAL E1**. Legacy LLM/media/TTS/publication calls do not all pass through a shared cost-emitting adapter, so actual provider spend can bypass canonical totals. External invoices/usage reconciliation is **ABSENT/BLOCKED**.

## 11. Report

```text
schedule/on-demand request
→ durable report job
→ canonical DB aggregates
→ report record with coverage/confidence/sample/unknown
→ Dashboard list/detail
→ optional Telegram delivery
```

Status: internal generation/display **CANONICAL E1**. Real worker topology/restart is E2 **BLOCKED**; Telegram message ID and owner receipt are E3/E4 **BLOCKED**.

## 12. Alert

```text
policy/health/economics condition
→ canonical alert row
→ Dashboard Today/Alerts
→ acknowledge or resolve
→ optional Telegram worker/client
```

Legacy can also send Telegram directly.

Status: DB/UI lifecycle **CANONICAL E1**; legacy send is a separate path. Real bot identity, delivery, retry and dedupe evidence are **BLOCKED**. Mock sender tests remain **TEST-ONLY**.

## 13. Dashboard V3 data flow

```mermaid
flowchart LR
    BuildFlag{"VITE_DASHBOARD_V3"}
    BuildFlag -- true --> V3["CanonicalApp"]
    V3 --> Session["BFF session"]
    Session --> APIv1["/api/v1 server-owned APIs"]
    BuildFlag -- false --> LegacyDash["Legacy dashboard"]
    LegacyDash --> Local["localStorage tokens when BFF is off"]
    LegacyDash --> LegacyAPI["legacy/direct API paths"]
```

- V3 component itself has no local/session storage access.
- Reports and expansion management call canonical API.
- Strategy Lab has no conversation/action input.
- Default BFF build has V3 and Expansion false; actual production bundle is **BLOCKED**.
- Therefore a green V3 unit test does not prove the screen is deployed or enabled.

## 14. Evidence boundaries

No flow above is raised above E1 because Phase C0 had no staging runtime, external account, domain, bot, platform post ID, signed third-party request, production trace or owner observation. This is intentional: fixtures, mocks and manually inserted rows were classified as automated repository evidence only.
