# Dashboard V4 / Today-Orchestrator redesign — visual evidence

`desktop-1536x960.png` is a Playwright viewport screenshot (1536×960, no
scroll, no device frame) of `dashboard/src/v4/sections/Today.jsx` rendered
against `testOnlyFixtures.testOnlyDashboard()` — the same seeded, clearly
labelled test-only data every other Dashboard V4 screenshot in this
repository's history has used. It is not real project data and was never
claimed to be; the compact amber "Демо-данные · не боевые показатели" badge
in the context bar and the small per-card "Тестовые данные — не боевые
показатели" pills are the UI's own honest-state labelling, not something
added for the screenshot.

This supersedes the desktop-1440.png from the first pass (visually rejected
by the owner as a generic small admin dashboard, not matching the reference's
visual language and grid). The full rework: fixed 205px sidebar, ~78px
context bar, no page-title header pushing content down, a 2:1 brief/side
desktop grid, saturated dark-blue cards with cobalt/violet glow on the key
blocks, larger typography, a stronger recommendation card with wide
approve/revise/reject actions, and per-card test-only banners compacted into
one context-bar badge (real partial/unavailable/error states are unaffected
and stay exactly as visible as before, per card).

Mobile (390px) was intentionally not touched this round and has no new
screenshot — the owner asked to review desktop first.
