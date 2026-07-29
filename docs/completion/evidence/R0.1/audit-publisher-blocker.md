# Independent audit publisher blocker

Date: 2026-07-29

The three subagent audits are independently reasoned reviews, but every
currently available GitHub write uses the same repository operator identity.
A single operator posting three context names does not prove independent
publisher provenance.

The hardened merge gate therefore requires:

- one allowlisted publisher identity/app per audit class;
- three distinct identities;
- the latest status for each exact-head context to be `success`;
- a unique durable HTTPS evidence target per audit;
- required branch checks bound to trusted GitHub Apps.

No external account, GitHub App, credential or secret was created. Establishing
those identities is an external-account action and remains owner-controlled.

Safe default: do not post self-authored PASS statuses, do not merge PR #63 and
do not start R1.
