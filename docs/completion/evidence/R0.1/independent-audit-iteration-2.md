# R0.1 independent audit — iteration 2

Audited SHA: `1e0bb5ea066f551fec3687fc1801302b88a156c3`

Base SHA: `4807f3ef304fdf9d66534fa9d55426042465eef6`

PR: [#63](https://github.com/SPRO100/ubt-os/pull/63)

Push CI: [30480803921](https://github.com/SPRO100/ubt-os/actions/runs/30480803921)

PR CI: [30480806303](https://github.com/SPRO100/ubt-os/actions/runs/30480806303)

Overall result: `FAIL`

## Specification auditor

Confirmed canonical hashes, 91/91 requirements, RG 22/22, DIR 31/31, all five
owner amendments, complete Source Adapter mapping, full content lineage,
correct Fleet criteria and independent ZIP/member verification.

Finding: the activation list had ten conditions but the summary said nine.
Remediation: corrected the count and added a sequence/count regression test.

## Testing and evidence auditor

Confirmed the report/manifest bundle, truthful E1 blocker, exact-head push and
PR CI, inventory transcript, structured DIR checks and C1-AC-10 correction.

Finding: the merge validator merged identically named push and pull-request
checks. Remediation: validate separate exact-head check-suite events and add
negative behavioral tests for missing events, audits, ancestry, identity and
protection.

## Architecture and security auditor

Confirmed the finite pre-attestation tree model, Draft lifecycle,
provider-neutral boundaries, unchanged canonical files, no production/runtime
changes, no credentials and no hidden external side effects.

Findings: validator did not reject blocked state/evidence, did not pin the
repository trust domain, did not validate latest audit provenance/targets and
did not fully validate protection/bypass policy. Remediation:

- pin `SPRO100/ubt-os`, local origin, state PR identity and remote head;
- reject open findings, blockers, stale audit state and non-attestation
  manifest blockers;
- require separate push/PR GitHub Actions suites;
- use latest audit status semantics with distinct trusted publishers and
  unique durable HTTPS targets;
- require app-bound checks, conversation resolution and empty bypass
  allowances;
- add negative behavioral regression tests.

## Remaining external blockers

1. GitHub will not enable server-enforced protection for this private
   repository on its current plan.
2. Three distinct trusted audit publisher identities/apps are not authorized
   or configured.

Neither blocker may be replaced by documentation, local hooks, mocks or
self-authored success statuses. R0.1 remains `FAIL`; PR #63 stays Draft; R1
must not start.
