# ADR 0037: Supplier Lab and Account Quality Measurements

## Status

Accepted — measurement framework; supplier verdict pending controlled data.

## Decision

New supplier batches may be registered as experiments with an immutable,
append-only observation for `T0`, `T+24H`, `T+72H`, and `T+7D`. Observations
contain only account identifiers, safe state/failure classes, timestamps and
evidence labels. Duplicate submissions for the same experiment/account/
checkpoint are idempotent.

The supplier denominator excludes observations proven to be infrastructure or
network failures (`PERSONA_INFRA`, `NETWORK_PROXY`). Platform enforcement,
login-required and unknown outcomes remain supplier/account outcomes unless
new evidence attributes them elsewhere. Legacy accounts without import-time
provenance are not backfilled and are excluded from supplier scorecards.

The lab does not run recovery, login, challenge interaction or publication.
Observation scheduling is durable metadata only until an explicitly approved
safe verifier job is wired to the existing scheduler.

## Network identity

Importer-to-Persona provisioning passes the canonical proxy and user-agent
fields through to Persona. AutoSocial stores only a secret-free requested
identity projection (type, port, country and host fingerprint); proxy user and
password never enter account state, API projections or orchestrator context.
Actual egress continuity is an observation to be measured, not assumed.

## Consequences

The current pool remains `MEASUREMENT FRAMEWORK COMPLETE / SUPPLIER QUALITY
VALIDATION PENDING`. A/B decisions require comparable batches and complete
observation windows; raw rates are shown next to any future composite score.
