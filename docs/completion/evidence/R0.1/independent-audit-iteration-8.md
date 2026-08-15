# R0.1 independent audit — iteration 8

Audited SHA: `fca82704c838efc851fb4628b75ce2bdfa943399`

Base SHA: `4807f3ef304fdf9d66534fa9d55426042465eef6`

## Independent results

- Specification Auditor: `PASS`; no critical, high, medium or low finding.
- Architecture and Security Auditor: `FAIL`; one high, one medium and one low
  finding.
- Testing and Evidence Auditor: `FAIL`; one high and one medium finding.

## Consolidated findings

### High — audit reports were not machine-verified

The validator accepted any three different HTTPS strings and a common
transport publisher. It did not dereference reports or bind audit class,
auditor-session ID, exact SHA, verdict and unresolved findings. Fragment or
query aliases of one resource could therefore appear independent.

### Medium — platform authorization was mutable feature-tree state

The selected platform mode was not pinned to its owner-authorized amendment
commit and later feature branches could self-declare a mode change.

### Medium — evidence README retained old publisher semantics

The evidence README still required distinct GitHub publisher identities rather
than distinct auditor sessions transported through validated report targets.

### Low — protected-merge wording was stale

One protocol sentence still described only a protected merge although the
selected mode is procedural.

## Required remediation

1. Accept only canonical GitHub PR-comment targets with immutable comment IDs.
2. Dereference every target and validate one machine-readable envelope with
   audit class, unique session, exact head/base SHAs, PASS verdict, zero
   unresolved critical/high/specification findings and a human report.
3. Reject fragments, queries, aliases, unreachable targets, duplicate
   sessions and contradictory metadata.
4. Pin platform authorization to an ancestor commit/source and require R1–R9
   feature state to match the integration baseline.
5. Align the protocol and evidence README.
6. Add adversarial regression tests and repeat all audits on the new exact
   head.

No file was changed by an auditor. No Runtime evidence was claimed.
