# Adapter runbook

Status: repository evidence only (E1). Onboarding a real provider adapter
against a live account is Runtime scope (E2+) and is not covered here.

## Scope

Adding a new concrete provider implementation behind an existing
provider-neutral Core port, and declaring its maturity honestly.

## Principle

Canonical v3 §13.4, enforced by `ubt_os/core/failure_model.py`: *наличие
клиента в коде не означает status STABLE*. Code that can call a provider
proves only that the call compiles. An adapter that exists in the tree but
was never declared is `EXPERIMENTAL` by default — there is no path to
`STABLE` without recorded `MaturityEvidence` (a runtime-verified successful
call count with zero observed failures).

## Procedure

1. Find the port the new adapter implements (a `Protocol` in the relevant
   Core module — e.g. `CorePublicationPort` in `publication_core.py`,
   `ContentCaptionProvider`/`ContentTTSProvider`/`VideoGenerationProvider`
   in `content_production_core.py`). If no port fits, that is itself a
   signal to open first, not to bolt the adapter onto something unrelated.
2. Implement the port. The adapter module lives in a provider-specific
   location (existing precedent: `ubt_os/agents/higgsfield_agent.py`,
   `ubt_os/pipelines/social_publisher.py`); the Core module it implements
   must name no vendor.
3. Declare it:
   `IntegrationMaturityRegistry.declare(name, Maturity.EXPERIMENTAL,
   capabilities=frozenset({...}))`, picking capabilities from the closed
   set in `dashboard/src/v4/capability.js`'s `CAPABILITIES` (mirrored as
   `ubt_os.core.failure_model.Capability`). An adapter serving no capability
   in that set names none — do not invent a ninth category.
4. Promotion to `CANARY`/`STABLE` requires a `MaturityEvidence` record with
   `runtime_verified=True` and, for `STABLE`, zero observed failures. This
   evidence can only come from Runtime traffic — E1 work stops at
   `EXPERIMENTAL`.

## Verification

- `IntegrationMaturityRegistry.capability_snapshot()` (served at `GET
  /api/v1/health/capabilities`) reflects the new adapter under the right
  capability, with `available=True` only once it is genuinely
  production-ready (`STABLE`/`CANARY`).
- The adapter module contains no hardcoded credential; see the environment/
  secret name inventory for where its credential name is registered.

## Rollback

- `IntegrationMaturityRegistry.declare(name, Maturity.DISABLED, reason=...)`
  — re-declaring is always allowed (the registry has no "delete"
  operation, only re-declaration), and `DISABLED` is a distinct maturity
  from simply being undeclared, so the reason for taking it out of service
  is recorded rather than silently reverting to "nobody ever assessed it."
- Removing the adapter module itself is a separate, larger decision
  (dependents may exist) and is out of this runbook's scope.
