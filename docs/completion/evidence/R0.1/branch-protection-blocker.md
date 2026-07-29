# Protected-branch external blocker

Date: 2026-07-29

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

This is an external plan/privacy blocker, not an E1 PASS. Local hooks,
documentation, CI that merely detects a direct push, or administrator intent
cannot replace server-enforced protection. Safe default: keep the repository
private, leave PR #63 Draft, do not merge and do not start R1.
