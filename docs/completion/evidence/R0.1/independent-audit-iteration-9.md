# R0.1 independent audit — iteration 9

Audited SHA: `a9b5646c8c27e87fb5f0f23d014da15e1b8592e1`

Base SHA: `4807f3ef304fdf9d66534fa9d55426042465eef6`

## Independent results

- Specification Auditor: `FAIL` overall because exact-head CI was red;
  specification content remained `PASS`.
- Architecture and Security Auditor: `FAIL`; one high and one medium finding.
- Testing and Evidence Auditor: `FAIL`; red CI plus one envelope type-safety
  finding.

## Consolidated findings

### High — one-time R0.1 identity was replayable

The mutable-tree bootstrap behavior was selected by the milestone string
alone. A future feature branch could label itself `R0.1` and bypass the
integration-baseline registry and platform-control binding.

### High — exact-head push and PR CI were red

Push run
`https://github.com/SPRO100/ubt-os/actions/runs/30490592958` and PR run
`https://github.com/SPRO100/ubt-os/actions/runs/30490595496` each reported
`1 failed, 503 passed`. The test checkout was shallow and did not contain the
pinned authorization ancestor required by the new validation.

### Medium — boolean finding counts were accepted as zero

Python equality permits `false == 0`. Finding counts therefore needed an exact
integer-type check before zero comparison.

## Required remediation

1. Bind the R0.1 bootstrap to PR #63, branch
   `codex/r00-spec-traceability` and freeze base
   `4807f3ef304fdf9d66534fa9d55426042465eef6`.
2. Reject every later PR attempting to relabel itself as R0.1.
3. Fetch full trusted history in the CI test job so authorization ancestry is
   testable.
4. Require exact integer zero for critical/high/specification finding counts.
5. Add replay, CI-history and boolean regression tests.
6. Repeat exact-head push/PR CI and all three independent audits.

No Runtime evidence was claimed and no auditor changed repository files.
