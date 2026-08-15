# R0.1 independent audit — iteration 13

Audited SHA: `6dd8ce654f3ba7ea246c0336733ffd5c872add76`

Base SHA: `4807f3ef304fdf9d66534fa9d55426042465eef6`

## Independent results

- Specification Auditor: `PASS`; no critical, high or specification finding.
- Architecture and Security Auditor: `FAIL`; malformed collection types and
  duplicate entries could pass two exact-set checks.
- Testing and Evidence Auditor: `INCOMPLETE` after independently reproducing a
  high terminal-gate finding; the auditor session then exhausted its execution
  allowance and did not issue a final PASS report.

## Verified controls

- canonical v3/v4 hashes remain exact;
- 91 unique requirements, RG-01 through RG-22 and DIR-001 through DIR-031
  remain complete;
- duplicate JSON keys, named non-finite constants and numeric overflow are
  rejected at every trusted JSON boundary;
- exact-head push run `30494123305` is green;
- exact-head PR run `30494126056` is green;
- both runs pass `test`, `security` and `dashboard` with 517 backend tests;
- no R1, Runtime, deployment or production-readiness claim was introduced.

## Findings

1. `terminalAttestation.requiredContexts` and
   `branchProtection.branches` were compared only after conversion to a set.
   A JSON object with the expected keys or an array containing duplicate
   entries could therefore pass the membership check.
2. The terminal validator requested the combined commit-status endpoint.
   GitHub's combined response omits `creator` from each status item, while the
   gate correctly requires `creator.login` to match the trusted transport
   publisher. The creator-bearing `/statuses` endpoint must be used instead.

## Required remediation

1. Require exact JSON arrays of unique, non-empty strings with exact
   cardinality for both protected collections.
2. Load commit statuses from the creator-bearing statuses endpoint and fail
   closed if its response is not an array.
3. Add full-validator regressions for object substitution, duplicates and the
   exact GitHub endpoint.
4. Repeat exact-head push/PR CI and all three independent audits.

No Runtime evidence was claimed and no auditor changed repository files.
