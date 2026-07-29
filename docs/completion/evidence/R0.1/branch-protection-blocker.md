# Protected-branch external blocker

Date: 2026-07-29

> **Historical evidence — superseded on 2026-07-29.** The GitHub API results
> below remain factual, but the conclusion is no longer the active merge
> policy. The owner authorized the bounded `procedural_fail_closed` repository
> control in `docs/governance/R0.1-autonomous-platform-control-amendment.md`
> without claiming server-side protection.

Repository: `SPRO100/ubt-os` (private)

Required branches:

- `main`;
- `codex/repository-first-core`.

Required control: pull-request-only changes, strict exact-head CI and
independent audit contexts, administrator enforcement, no force pushes and no
branch deletion.

Three materially different GitHub control paths were attempted:

1. REST `branches/{branch}/protection`: HTTP `403`;
2. REST repository rulesets: HTTP `403`;
3. GraphQL `createBranchProtectionRule`: `FORBIDDEN`.

GitHub returned the same actionable reason for each path: upgrade to GitHub Pro
or make the repository public.

No plan purchase, visibility change, public disclosure, branch rule, merge or
repository content change was made by these failed API calls. No credential or
secret value is recorded here.

At the time this was an external plan/privacy blocker, not an E1 PASS. The
current procedural control does not pretend to replace server enforcement; it
uses exact-head identity/ancestry/CI, validated independent report envelopes
and an immediate pre-merge gate under the later owner decision. Paid
server-enforced hardening remains a separate future option.
