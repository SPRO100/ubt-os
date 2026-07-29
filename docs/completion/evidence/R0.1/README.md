# R0.1 evidence

This directory contains repository-level evidence for R0.1 only.

- `manifest.json` is the machine-readable evidence index.
- `inventory-verification.md` records a fresh inspection of the exact
  owner-supplied ZIP without committing its binary members.
- `independent-audit-iteration-1.md` records the first exact-head audit
  findings and remediation requirements.
- `independent-audit-iteration-2.md` records the second exact-head audit and
  separates remediated repository findings from external blockers.
- `independent-audit-iteration-3.md` records the real Actions API/manifest
  validator findings and their repository-only remediation.
- `independent-audit-iteration-4.md` records generic milestone evidence
  binding and same-ID rerun findings and remediation.
- `independent-audit-iteration-5.md` records the authoritative milestone
  criterion registry finding and remediation.
- `independent-audit-iteration-6.md` records the feature-only `baseSha`
  replay finding and fork-point binding remediation.
- `independent-audit-iteration-8.md` records the procedural audit-report
  verification, authorization-binding and evidence wording findings.
- `independent-audit-iteration-9.md` records the one-time bootstrap replay,
  shallow-CI ancestry and boolean finding-count findings.
- `independent-audit-iteration-10.md` records the duplicate JSON-key
  contradiction finding after exact-head CI returned green.
- `independent-audit-iteration-11.md` records the remaining duplicate-key
  weakness in repository evidence, baseline and GitHub JSON loaders.

The in-tree bundle deliberately stops at the pre-attestation boundary. Final
independent results are the latest trusted GitHub statuses on the exact PR
head:

- `independent-audit/specification`;
- `independent-audit/architecture-security`;
- `independent-audit/testing-evidence`.

Each context requires a trusted transport publisher and a unique canonical
GitHub PR-comment target. In `procedural_fail_closed` mode the same repository
operator may transport all reports; that identity is not an auditor identity.
Each dereferenced comment must contain a machine-verifiable envelope with a
distinct auditor-session ID, audit class, exact head/base SHAs, verdict and
unresolved-finding counts. Fragment/query aliases of one resource do not count
as distinct evidence. GitHub statuses are appendable rather than immutable, so
a later failure/error supersedes an earlier success.

Those external statuses may resolve an in-tree
`pending_external_exact_head_attestation` disposition without editing the
audited tree. A status on another SHA, an unvalidated PR comment, a mock, a
fixture or this documentation alone is not final evidence.

No file in this directory is E2, E3 or E4 evidence.
