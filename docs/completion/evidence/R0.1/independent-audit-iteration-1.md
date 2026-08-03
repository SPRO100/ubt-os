# R0.1 independent audit — iteration 1

Audited SHA: `160e00dfa74e2b1e6cd7e826fc8827f9caffd4f1`

Base SHA: `4807f3ef304fdf9d66534fa9d55426042465eef6`

PR: [#63](https://github.com/SPRO100/ubt-os/pull/63)

Overall result: `FAIL`

The three auditors worked independently. This record summarizes their
blocking findings without converting their review into self-evidence.

## Specification

- verify the exact ZIP and visual members independently, not against
  hardcoded inventory values alone;
- preserve the complete canonical Source Adapter capability, metadata,
  source-kind and fallback matrix in R1/R5;
- remove stale Account Fleet gap wording;
- restore the complete content lineage through Master Creative and
  Publication Job.

## Architecture and security

- replace documentary merge gates with protected-branch enforcement;
- require exact-head CI and independent audit attestations;
- eliminate the self-referential audit/state commit cycle;
- support Draft → ready → merged PR lifecycle rather than permanently
  requiring Draft.

## Testing and evidence

- create the R0.1 Completion Report and Evidence Manifest;
- strengthen restart-state, SHA, ancestry, PR/CI and remote validation;
- validate RG/DIR structure and closure criteria rather than token occurrence;
- record a source-package verification transcript;
- correct C1 criterion C1-AC-10 so automated evidence points to an automated
  test artifact.

All critical/high findings and every specification violation must be fixed and
re-audited on one exact immutable head before merge.
