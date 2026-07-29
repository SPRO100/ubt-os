# R0.1 independent audit — iteration 6

Audited SHA: `c4e1bd407a4e2db6c08b3e44cefe0e7ca6b67b06`

Base SHA: `4807f3ef304fdf9d66534fa9d55426042465eef6`

PR: [#63](https://github.com/SPRO100/ubt-os/pull/63)

Push CI: [30485095572](https://github.com/SPRO100/ubt-os/actions/runs/30485095572)

PR CI: [30485100691](https://github.com/SPRO100/ubt-os/actions/runs/30485100691)

## Results

- specification: `PASS`;
- architecture/security: `FAIL`;
- testing/evidence: `FAIL`;
- overall activation: `BLOCKED`.

The authoritative registry, exact criterion sets, phase/prefix binding and all
earlier GitHub Actions/manifest controls passed.

Both architecture/testing auditors found that `baseSha` was required to be an
ancestor of feature HEAD but was not bound to the remote integration history.
A feature-only registry commit could therefore be self-declared as the
integration baseline.

## Repository remediation

- require GitHub `PR.base.sha` to equal the remote integration ref SHA;
- require state `baseSha` to be an ancestor of that integration SHA;
- require state `baseSha` to equal the exact `git merge-base`/fork point
  between PR head and `PR.base.sha`;
- reject a feature-only or unrelated registry commit even if it is an ancestor
  of feature HEAD;
- add honest and adversarial fork-point tests.

The two owner-controlled external blockers remain unchanged. PR #63 remains
Draft, R0.1 remains blocked and R1 must not start.
