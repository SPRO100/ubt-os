# UBT-OS

[Русский](README.md) | **English**

[Architecture](#system-overview-two-independent-tracks) · [Capabilities](#capabilities-and-documented-progress) · [Roadmap](#roadmap) · [ADRs](#architecture-decisions-and-technical-references)

UBT-OS is a project-centered operating system and control plane for AI-assisted content production, publishing, traffic attribution, and business analytics. It brings the production lifecycle into one coordinated system instead of requiring an operator to manage individual accounts, posts, and tools separately.

The project is maintained by [SPRO100](https://github.com/SPRO100), with Claude Code used extensively as a development partner. The collaboration can be seen in the repository's [pull request history](https://github.com/SPRO100/ubt-os/pulls?q=is%3Apr) (for example, [PR #194](https://github.com/SPRO100/ubt-os/pull/194)).

> This English overview summarizes the documented architecture and engineering checkpoints. The [complete Russian engineering README](README.md), [project state](docs/project-state.yaml), and architecture decision records remain the detailed references. Reported tests and live verification refer to documented checkpoints, not a new verification run.

## Dashboard preview

![UBT-OS Dashboard V4: orchestrator, recommendations, decisions and alerts with seeded test data](docs/completion/evidence/dashboard-v4-today-redesign/desktop-1536x960.png)

*Repository Core interface preview (Russian locale) using seeded test-only data, not live business metrics or deployment evidence. [Screenshot context](docs/completion/evidence/dashboard-v4-today-redesign/README.md).*

## Mission

Manage a project as a complete production cycle, from strategy to measured outcomes and the next decision:

```mermaid
flowchart TB
  P["Project<br/>Strategy"]:::primary
  A["Production plan<br/>Accounts"]:::process
  C["Content<br/>Quality control"]:::process
  T["Publishing<br/>Tracking"]:::process
  D["Analytics<br/>Decisions and optimization"]:::evidence
  P --> A --> C --> T --> D
  D -.->|Next cycle| P
  classDef primary fill:#4338CA,stroke:#312E81,color:#FFFFFF,stroke-width:2px;
  classDef process fill:#E0E7FF,stroke:#6366F1,color:#1E1B4B;
  classDef evidence fill:#CCFBF1,stroke:#0D9488,color:#134E4A;
  classDef caution fill:#FFF7ED,stroke:#EA580C,color:#7C2D12;
```

<details>
<summary>Text version of the production cycle</summary>

```
PROJECT
  → STRATEGY
  → PRODUCTION PLAN
  → ACCOUNTS
  → CONTENT
  → QUALITY CONTROL
  → PUBLISHING
  → TRACKING
  → ANALYTICS
  → DECISIONS / OPTIMIZATION
  → NEXT PRODUCTION CYCLE
```

</details>

A project is the primary business entity. Its strategy, content, accounts, publications, economics, and decisions belong to that project. Offers can change without requiring the account infrastructure to be rebuilt.

UBT-OS is designed around explicit boundaries, reusable components, human oversight, and evidence-based status reporting. Foundry is a separate project and is not part of UBT-OS (see [ADR 0031](docs/adr/0031-foundry-exclusion.md)).

## System overview: two independent tracks

The repository documents two tracks that must not be confused.

```mermaid
flowchart TB
  U["UBT-OS<br/>Architecture / roadmap / ADR"]:::primary
  subgraph PROD["Production Stack — deployed services"]
    direction TB
    C["CONTENT-OS<br/>Operator control plane"]:::process
    A["AutoSocial<br/>Execution plane"]:::process
    P["Persona Studio<br/>Profiles and sessions"]:::process
    S["Publishing platforms"]:::evidence
    C --> A --> P --> S
  end
  subgraph CORE["Independent Core / repository-first track"]
    direction TB
    K["ubt_os/ — Python Core<br/>Repository implementation"]:::process
    N["Production: NO-GO<br/>Runtime evidence pending"]:::caution
    K --> N
  end
  U --> C
  U -.-> K
  classDef primary fill:#4338CA,stroke:#312E81,color:#FFFFFF,stroke-width:2px;
  classDef process fill:#E0E7FF,stroke:#6366F1,color:#1E1B4B;
  classDef evidence fill:#CCFBF1,stroke:#0D9488,color:#134E4A;
  classDef caution fill:#FFF7ED,stroke:#EA580C,color:#7C2D12;
```

### 1. Production Stack

The related CONTENT-OS, AutoSocial, and Persona Studio services have been deployed and used with real project data. Their actual capabilities and limitations are documented in the checkpoint records.

| Component | Responsibility |
|---|---|
| [UBT-OS](https://github.com/SPRO100/ubt-os) | Project architecture, roadmap, architectural decisions, and repository-first Core |
| [CONTENT-OS](https://github.com/SPRO100/content-os) | Operator dashboard, projects, content, assets, orchestration, approvals, publishing coordination, learning and economics |
| [AutoSocial](https://github.com/SPRO100/AutoSocial) | Execution boundary for accounts, session verification, and publishing |
| [Persona Studio](https://github.com/SPRO100/persona-studio) | Browser profile and session runtime used by the execution layer; forked from the upstream project |

<details>
<summary>Text version of the component diagram</summary>

```
UBT-OS — architecture and project state
   ↓
CONTENT-OS — operator control plane
   ↓
AutoSocial — execution plane
   ↓
Persona Studio — profile/session runtime
   ↓
Supported publishing platforms
```

</details>

CONTENT-OS uses Next.js with SQLite/Drizzle; the execution service uses Node.js; Persona Studio uses Python. The components communicate through defined integration boundaries rather than duplicating ownership of the same operations. See the [component architecture checkpoint](docs/github-checkpoint-2026-08-26-content-autosocial-persona.md).

### 2. Core / repository-first track

The Python package in [ubt_os/](ubt_os/) is a separate, extensively tested architecture for workspaces, projects, campaigns, offers, content, publication adapters, attribution, and economics.

The Russian README records approximately **49,000 lines of Python Core code**, **174 files**, and **1,404 passing tests** at the documented checkpoint, together with 25 foundational architecture decision records (ADRs). These figures are historical repository evidence.

**Core production readiness: NO-GO.** Repository implementation and tests do not establish deployment, integrated staging verification, external canaries, or owner acceptance. The production services described above are not proof that this Python Core has been deployed.

See the [repository-first governing specification](docs/governance/repository-first-governing-spec.md), [Core roadmap](docs/governance/repository-first-roadmap.md), [execution state](docs/governance/autonomous-execution-state.json), and [Deferred Infrastructure Register](docs/governance/deferred-infrastructure-register.md).

## Capabilities and documented progress

The table describes the Production Stack, not the undeployed Python Core, and summarizes the engineering checkpoints recorded in the Russian README and project state.

| Area | Documented status and scope |
|---|---|
| Project foundation | Deployed project/account model, Active/Fallback Offer, and auditable offer changes |
| Strategy and production planning | Structured strategy, derived plan settings, generation budgets, and qualified account capacity |
| Content generation and QC | Autonomous content supply and a unified quality gate shared with manual content creation |
| Publishing | Instagram and TikTok execution exists and has limited real-world verification; readiness and scale remain separate concerns |
| Session safety | Evidence-based status reporting, fail-closed challenge handling, and bounded recovery; functional recovery remains an open investigation in the documented checkpoint |
| Traffic routing | Permanent account tracking links and project-level destination routing, with live redirect evidence |
| Attribution and conversions | Authenticated, idempotent conversion ingestion; deterministic account-level attribution; explicit reasons for unattributed events |
| Business economics | Canonical cost ledger, allocations, budgets, P&L, and unit/account/portfolio economics; completeness of real cost data is not assumed |
| Optimization | Auditable, data-sufficiency- and cooldown-gated policies; offer changes and resuming paused plans require an operator |
| Multimodal media | Durable media jobs, scene planning, narration, captions, real rendering and technical QC; some providers and full paid end-to-end proofs remain configuration/evidence-dependent |
| Dashboard and project memory | Documented operator walkthroughs, project creation, content workspace, planning, tracking, economics, research and approved memory feeding generation |

Read the [detailed production-state table](README.md#current-production-state), [Roadmap](README.md#roadmap), and [later documented checkpoints](docs/project-state.yaml) for implementation references, dates, and open issues. These are not guarantees of current service availability.

## Content and media production

The media layer coordinates reusable services through a durable job lifecycle: script, storyboard, asset acquisition/generation, narration, subtitles, composition, rendering, and quality control.

```mermaid
flowchart TB
  S["Script<br/>Storyboard"]:::primary
  A["Asset acquisition<br/>and generation"]:::process
  T["Narration<br/>Subtitles"]:::process
  R["Composition<br/>Rendering"]:::process
  Q["Technical QC"]:::evidence
  S --> A --> T --> R --> Q
  classDef primary fill:#4338CA,stroke:#312E81,color:#FFFFFF,stroke-width:2px;
  classDef process fill:#E0E7FF,stroke:#6366F1,color:#1E1B4B;
  classDef evidence fill:#CCFBF1,stroke:#0D9488,color:#134E4A;
  classDef caution fill:#FFF7ED,stroke:#EA580C,color:#7C2D12;
```

The documented Media Factory implements five recipe paths:

- `SIMPLE_SHORT` — short-form content with generated visuals and audio.
- `AI_VIDEO` — AI-assisted video production.
- `STOCK_SHORT` — stock-based content, dependent on configured stock access.
- `UGC_ACTOR` — avatar-based narrated content.
- `LONG_TO_SHORT` — repurposing longer footage using transcription and scene analysis.

The documented tests exercise real FFmpeg rendering. Where a paid provider is unavailable, the system reports that blocker rather than claiming success. Subject-aware reframing, additional provider integrations, and some media capabilities remain future work.

## Traffic, attribution, and economics

The target domain model is defined in [ADR 0033](docs/adr/0033-offer-link-routing-architecture.md):

```
Project → Offer → Tracking Campaign → Tracking URL → Platform → Account
        → Creative/Publication → Click → Conversion → Revenue
```

The deployed internal tracking baseline supports a narrower, evidenced path:

```mermaid
flowchart TB
  P["Project"]:::primary
  A["Platform<br/>Account"]:::process
  L["Tracking link"]:::process
  C["Click"]:::process
  V["Conversion"]:::process
  R["Revenue"]:::evidence
  P --> A --> L --> C --> V --> R
  classDef primary fill:#4338CA,stroke:#312E81,color:#FFFFFF,stroke-width:2px;
  classDef process fill:#E0E7FF,stroke:#6366F1,color:#1E1B4B;
  classDef evidence fill:#CCFBF1,stroke:#0D9488,color:#134E4A;
  classDef caution fill:#FFF7ED,stroke:#EA580C,color:#7C2D12;
```

<details>
<summary>Text version of the attribution baseline</summary>

```
Project → Platform → Account → Tracking Link → Click → Conversion → Revenue
```

</details>

Creative/publication-level attribution is only claimed when supported by real platform evidence. Platform-native engagement metrics are tracked independently from conversion attribution.

The internal tracker is the baseline. A third-party tracking provider is an optional adapter, not a required Core dependency. Monetary values retain their currencies; incomplete cost data and missing exchange-rate evidence must remain visible.

## Reliability and governance

- Separate repository evidence from runtime evidence and deployment readiness.
- Preserve project isolation, explicit authorization, audit history, and idempotent operations.
- Keep Core contracts provider-neutral; concrete integrations belong behind adapters.
- Fail closed when account readiness, provider capability, or required evidence is missing.
- Never bypass platform security or anti-automation mechanisms.
- Keep financial decisions such as executing offer switches and resuming paused plans under explicit operator control.
- Do not treat tests, fixtures, mocks, or repository documentation as proof of external runtime behavior.

## Roadmap

The Production Stack's documented foundation includes project modeling, strategy and content pipelines, quality control, tracking, attribution, business economics, and the media factory. The next frontier remains partially implemented and evidence-dependent:

- Complete the open account-infrastructure and session-readiness validation; confirm functional recovery, not just safety.
- Validate publishing and multi-project operation with real-world scale evidence.
- Expand media and other provider integrations where there is verified demand.
- Establish finer attribution only when the necessary platform capabilities are demonstrated.
- Improve economics coverage with verified cost and revenue data.
- Continue operational hardening and operator-facing usability work.
- Preserve approval boundaries for actions that are deliberately reserved for human operators.

The Core track has its own independent [repository-first roadmap](docs/governance/repository-first-roadmap.md). Integrated runtime testing, real provider canaries, and production acceptance require separate authorization and evidence.

## Architecture decisions and technical references

| Reference | What it covers |
|---|---|
| [ADR directory](docs/adr/) | Architecture decision history, including the 25 foundational Core ADRs |
| [ADR 0026](docs/adr/0026-project-model-production-stack.md) | Project and Offer separation |
| [ADR 0027](docs/adr/0027-permanent-tracking-links-traffic-router.md) | Permanent tracking links and routing |
| [ADR 0028](docs/adr/0028-tracking-provider-abstraction.md) | Tracking-provider abstraction |
| [ADR 0029](docs/adr/0029-attribution-granularity-baseline.md) | Evidence-based attribution granularity |
| [ADR 0030](docs/adr/0030-security-challenge-states-fail-closed.md) | Fail-closed security and challenge states |
| [ADR 0031](docs/adr/0031-foundry-exclusion.md) | Foundry project boundary |
| [ADR 0032](docs/adr/0032-session-recovery-pipeline.md) | Bounded session-recovery state machine |
| [ADR 0033](docs/adr/0033-offer-link-routing-architecture.md) | Offer and link-routing architecture |
| [ADR 0034](docs/adr/0034-positive-evidence-ready-fail-closed-verification.md) | Positive evidence for readiness and fail-closed verification |
| [ADR 0035](docs/adr/0035-instagram-session-recovery-v2.md) | Session Recovery V2 and verification limitations |

## Working with the repository

Start with the [repository rules](AGENTS.md), [governing specification](docs/governance/repository-first-governing-spec.md), and [complete engineering README](README.md). Check the relevant track, milestone, ADR, and evidence before proposing work. Do not mix the related production services with the repository-first Core.

This is an actively developed research and engineering project, rather than a claim of a fully production-ready, turnkey release. The repository history records implementation, regression tests, architecture decisions, and documented limitations.

---

[Русская версия README](README.md)
