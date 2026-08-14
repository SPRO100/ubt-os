# R0.1 independent audit — iteration 4

Audited SHA: `0e04746bcbe6f9cee055f5fbb3653b9b46e2a33e`

Base SHA: `4807f3ef304fdf9d66534fa9d55426042465eef6`

PR: [#63](https://github.com/SPRO100/ubt-os/pull/63)

Push CI: [30482925564](https://github.com/SPRO100/ubt-os/actions/runs/30482925564)

PR CI: [30482928827](https://github.com/SPRO100/ubt-os/actions/runs/30482928827)

## Results

- specification: `PASS`;
- architecture/security: `FAIL`;
- testing/evidence: `FAIL`;
- overall activation: `BLOCKED`.

## Repository findings

1. The merge validator used fixed R0.1 report, manifest and criterion paths, so
   it could not safely govern R1 through R9.
2. A rerun retains its GitHub run ID. Selecting by maximum ID could accept an
   older success when a lower-ID run was re-executed later and failed.

## Repository remediation

- lock `currentMilestone`, Completion Report, Evidence Manifest and complete
  criterion IDs in each milestone state;
- derive and validate safe milestone paths for R0.1 and R1 through R9;
- reject R11, path mismatch, missing/duplicate/invalid criterion locks and
  historical evidence reuse;
- select the latest run per event by `updated_at`, `run_attempt`, then ID;
- fetch jobs for the exact selected attempt;
- add a lower-ID/later-attempt failure regression and explicit unknown/missing
  manifest criteria tests.

The two owner-controlled external blockers remain unchanged. R0.1 is not PASS,
PR #63 must remain Draft and R1 must not start.
