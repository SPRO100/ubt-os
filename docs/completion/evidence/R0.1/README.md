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

The in-tree bundle deliberately stops at the pre-attestation boundary. Final
independent results are the latest trusted GitHub statuses on the exact PR
head:

- `independent-audit/specification`;
- `independent-audit/architecture-security`;
- `independent-audit/testing-evidence`.

Each context requires a distinct allowlisted publisher and unique durable
HTTPS evidence target. GitHub statuses are appendable rather than immutable,
so a later failure/error supersedes an earlier success.

Those external statuses may resolve an in-tree
`pending_external_exact_head_attestation` disposition without editing the
audited tree. A status on another SHA, a PR comment, a mock, a fixture or this
documentation alone is not final evidence.

No file in this directory is E2, E3 or E4 evidence.
