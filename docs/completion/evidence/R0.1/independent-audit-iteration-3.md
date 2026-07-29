# R0.1 independent audit — iteration 3

Audited SHA: `b022018070ed052c8560821bc6f4ae8d8aebd8b7`

Base SHA: `4807f3ef304fdf9d66534fa9d55426042465eef6`

PR: [#63](https://github.com/SPRO100/ubt-os/pull/63)

Push CI: [30481970532](https://github.com/SPRO100/ubt-os/actions/runs/30481970532)

PR CI: [30481973911](https://github.com/SPRO100/ubt-os/actions/runs/30481973911)

## Results

- specification: `PASS`;
- architecture/security: `FAIL`;
- testing/evidence: `FAIL`;
- overall activation: `BLOCKED`.

The specification auditor found no unresolved requirement, traceability,
canonical-hash, inventory or activation-count defect.

Architecture/testing independently found that commit Check Suite payloads do
not expose the triggering event. The event is available from the Actions Runs
API, so the validator's real `exact_head_ci_matrix()` returned an empty matrix
despite two green runs.

Architecture also found that manifest validation rejected unsupported blocked
dispositions but did not reject `fail`, unknown status, duplicate/missing IDs
or an empty criteria list.

## Repository remediation

- use `actions/runs?head_sha=<SHA>` and each run's jobs endpoint;
- select the latest exact-head `push` and `pull_request` run separately;
- pin workflow name `CI` and path `.github/workflows/ci.yml`;
- require completed successful runs and successful `test`, `security` and
  `dashboard` jobs with durable GitHub URLs;
- regression-test the actual Actions Runs/Jobs response shape and later-failure
  semantics;
- require exactly unique `R01-AC-01` through `R01-AC-10`;
- allow only `pass` or the two exact-head external-attestation pending
  dispositions; reject `fail`, unknown, duplicate, missing and empty criteria.

The two owner-controlled external blockers remain unchanged. This remediation
does not convert R0.1 to PASS, merge PR #63 or authorize R1.
