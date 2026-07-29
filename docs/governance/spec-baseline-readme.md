# UBT-OS canonical specification baseline

**Status:** CANONICAL BASELINE — OWNER ACCEPTANCE REQUIRED FOR CHANGE

**Baseline milestone:** R0.1 — Canonical Spec Baseline and Traceability

**Baseline source date:** 2026-07-27 package

**Source package SHA-256:**
`76e1f8a434168db244ad4c8f767f3cd216ce0a21685ca84269c442b5c16d9be3`

## Canonical documents

| Priority | Document | SHA-256 | Bytes | Exact source |
|---:|---|---|---:|---|
| 1 | `UBT-OS-Codex-Completion-Spec-v4.0-2026-07-27.md` | `71e182ec081e1c1e7c0acffb59e8899c795ab044645d00822b729e05fb3fc5b9` | 84,023 | `UBT-OS-Codex-Package-v4.0.zip`, supplied by the owner |
| 2 | `UBT-OS-Codex-Spec-v3.0-2026-07-25.md` | `b2fbdc43573b81b6ae3f154529d6bb73e2af8bd518cb9e7cedeb3d004f686d38` | 64,349 | `UBT-OS-Codex-Package-v4.0.zip`, supplied by the owner |

The independently supplied Desktop copy of v3 has the same SHA-256 and is
byte-for-byte identical to the package copy.

## Owner amendments

- `docs/governance/R0.1-roadmap-amendment.md` records the owner-approved
  resolution of the five roadmap traceability gaps. It changes roadmap
  planning and does not alter either canonical specification.
- `docs/design/dashboard-v4-reference-inventory.json` records hashes and
  metadata for visual files in the exact source package. Inventory presence is
  not approval to use a visual source.
- `docs/governance/autonomous-ralph-loop-protocol.md` records the owner's
  limited advance authorization for repository-only R1–R9 execution after its
  independent activation audit. It does not authorize R11 or Runtime work.

## Precedence

1. Explicit later owner decisions control authorization, scheduling and release
   gates, but do not silently remove product requirements.
2. Completion Spec v4.0 controls execution order, acceptance, evidence levels
   E1–E4 and stop conditions.
3. Product Spec v3.0 controls product scope and product behavior.
4. The approved repository-first governance changes the permitted order of Core
   and Runtime work. It does not turn deferred E2/E3/E4 into PASS and does not
   reduce either canonical specification.
5. When requirements conflict, the stricter security, isolation, evidence or
   rollback rule applies until the owner records a resolution.

## Integrity and change control

- The two root specification files are immutable baseline artifacts. Formatting,
  line endings and metadata must not be changed in place.
- A correction or replacement requires explicit owner approval, a new
  versioned document, a recorded rationale, a new SHA-256 and an updated
  traceability matrix.
- A requirement may not be deleted, weakened, reworded into a narrower meaning,
  moved out of scope or marked satisfied without explicit owner approval.
- A roadmap omission is a gap, not an implicit cancellation.
- Mocks, fixtures, documentation and manually inserted database rows cannot
  satisfy E2, E3 or E4.
- Every milestone PR must update
  `docs/governance/spec-traceability-matrix.md` for affected requirements,
  evidence, gaps, runtime gates and Deferred Infrastructure Register links.
- Reviewers must verify the canonical document hashes before relying on the
  matrix. A hash mismatch is a hard stop.
- Requirement IDs are stable. Splitting a row creates child IDs; merging or
  retiring IDs requires owner approval and an auditable redirect.

## Traceability rule

Each matrix row is a requirement cluster tied to an exact source section. Every
normative bullet, table row and acceptance criterion inside that cited section
inherits the row's controls even when the matrix summary is shorter. The summary
is an index and may not replace the source text.

R0.1 supplies a repository baseline and planning traceability only. It provides
no implementation evidence and grants no permission to start R1, deploy, create
external resources, use credentials, enable feature flags or claim production
readiness.
