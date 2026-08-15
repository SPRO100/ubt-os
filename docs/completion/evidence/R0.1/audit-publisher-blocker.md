# Independent audit publisher blocker

Date: 2026-07-29

> **Historical evidence — superseded on 2026-07-29.** This file records the
> original blocked design and must not be read as current policy. The
> owner-authorized replacement is
> `docs/governance/R0.1-autonomous-platform-control-amendment.md`: three
> independent auditor sessions are proven through validated report envelopes,
> while one GitHub operator may act only as transport publisher.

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

Historical safe default at the time: do not post unverified PASS statuses, do
not merge PR #63 and do not start R1. The current fail-closed gate may merge
only after dereferencing and validating three exact-head auditor-session
reports.
