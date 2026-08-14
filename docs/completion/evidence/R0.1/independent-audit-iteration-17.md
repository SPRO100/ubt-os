# R0.1 independent audit iteration 17

- audited tree: `ea32a80990e09a0392a63f814f5fc0c1789ec083`;
- audit classes: specification, architecture/security, testing/evidence;
- result: remediation required; no E1 PASS or runtime evidence claimed.

Findings were limited to trust-boundary hardening: canonical v3/v4 hashes
were not rechecked from the requested Git tree, `.gitattributes` was outside
the trusted control set, trust-bearing JSON/filesystem reads were not fully
bound to regular Git blobs, the GitHub API host was not pinned, the gate did
not verify its execution root and PR number types strictly, and AC-07 could
select a stale local wildcard artifact.

Remediation commit:
`1725f6e03e337c5bebd49a32b641818d50328b75`.

AC-07 is now an exact-head external criterion targeting PR #63. Fresh,
independent exact-head attestations remain mandatory before R0.1 integration.
