# R6 Control Surfaces Core — Requirement Lock

Status: **LOCKED — REQUIREMENT LOCK ONLY; IMPLEMENTATION NOT STARTED**
Base integration SHA: `08869feca67ad8e4362959c6ba33d42be433d965`
Branch: `codex/r06-criteria-lock`

## Scope

R6 covers the repository-only Control Surfaces Core: one canonical lifecycle
for browser and deterministic Telegram transport, honest daily/weekly reports,
and Dashboard V4 Core against canonical fake data. It does not create a real
bot, webhook, cron worker, Auth session, staging data, external provider, or
feature flag.

Dashboard V4 is additionally gated by the checksummed inventory at
`docs/design/dashboard-v4-reference-inventory.json` and explicit owner approval
of the concrete visual sources. Until that approval exists, no inventoried
asset may be selected, replaced, or implemented as a design source.

## Requirement and runtime mapping

| R6 criterion | Canonical requirements | Roadmap | Runtime gates | Deferred register |
|---|---|---|---|---|
| R6-AC-01…05, 07, 13 | V3-ORC-001, V3-ACT-001, V3-TEL-001; V4-GAP-002, V4-GAP-003, V4-C06-001 | R6/C6 | RG-03, RG-06, RG-12 | DIR-004, DIR-006, DIR-007 |
| R6-AC-06, 12 | V3-RPT-001; V4-C06-001 | R6/C6 | RG-12 | DIR-007, DIR-022 |
| R6-AC-08…10 | V3-DSH-001; V4-GAP-011, V4-C10-001 | R6/C10 | RG-18 | DIR-029 |
| R6-AC-11 | V3-PHS-008, V3-DEC-005; V4-DEC-005 | R6/C6/C10 | RG-12, RG-18, RG-22 | DIR-007, DIR-022, DIR-029, DIR-031 |
| R6-AC-14 | V3-API-001, V3-DAT-001; V4-DEC-005 | R1/R6 | RG-02, RG-05, RG-06, RG-12 | DIR-002, DIR-006, DIR-007, DIR-024 |
| R6-AC-15 | V3-DSH-001; V4-C10-001 | R6/C10 | RG-18 | DIR-029 |

The complete authoritative set is `R6-AC-01` through `R6-AC-15` in
`docs/governance/autonomous-milestone-evidence-registry.json`. Criteria may
not be removed, narrowed, or satisfied by fixtures, mocks, documentation, or
manual evidence. Any requirement change requires owner approval and a new
criteria-lock audit.

## E1 acceptance checklist

- [ ] Typed control-surface contracts and normalized errors are provider-neutral.
- [ ] Browser/fake-Telegram parity uses one canonical thread/action/approval/report state machine.
- [ ] Atomic context, authorization, isolation, replay, stale-token and outage behavior is tested.
- [ ] One-bot sections, pause/stop controls, dashboard links, required alerts and malicious-command sanitization are tested.
- [ ] Server-owned authenticated API, validation, trace/idempotency, cursor pagination, capability permissions and durable project-scoped entities are tested.
- [ ] Reports disclose confidence, missing data, no-data, stale/partial states and currency boundaries.
- [ ] Dashboard inventory hash and owner-selected source gate are verified before V4 implementation.
- [ ] Dashboard API/a11y/responsive/build/visual and forbidden-marker checks are deterministic.
- [ ] V3 rollback and disabled-flag paths remain intact.
- [ ] No runtime or external evidence is claimed; E2/E3/E4 remain unpassed and production is NO-GO.

## Explicit E1 exclusions

Real Telegram delivery, bot/webhook credentials, Auth/network sessions, cron,
staging or production data, real Dashboard pilot data, external providers,
runtime performance, visual owner acceptance, E2/E3/E4 and production launch
are outside this lock.
