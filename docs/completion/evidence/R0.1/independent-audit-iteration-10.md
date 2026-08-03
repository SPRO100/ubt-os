# R0.1 independent audit — iteration 10

Audited SHA: `233e1f14301e498840dd6aa390cfecab1810d93c`

Base SHA: `4807f3ef304fdf9d66534fa9d55426042465eef6`

## Verified remediation

- exact-head push run `30491488865`: `PASS`;
- exact-head PR run `30491490672`: `PASS`;
- both runs passed `test`, `security` and `dashboard`;
- one-time R0.1 replay is rejected;
- full-history CI ancestry validation passes;
- finding counts reject booleans, floats and strings;
- canonical/runtime boundaries remain unchanged.

## Finding

Architecture and Security Auditor: `FAIL` with one medium acceptance finding.
Ordinary `json.loads` used last-key-wins semantics, so a contradictory envelope
could repeat a key such as `"critical": 7, "critical": 0` and retain only the
last value. This violated the protocol's explicit malformed/contradictory
fail-closed rule.

## Required remediation

1. Parse the entire envelope recursively with duplicate-key rejection.
2. Retain exact integer finding-count checks.
3. Add regressions for duplicated verdict, audited SHA, audit class,
   auditor-session ID and nested finding keys.
4. Repeat exact-head CI and all three independent audits.

No Runtime evidence was claimed and no auditor changed repository files.
