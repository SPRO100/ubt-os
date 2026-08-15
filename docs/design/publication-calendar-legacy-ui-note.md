# Publication Calendar legacy UI boundary

The calendar binding currently present in `dashboard/src/v4/sections/ContentPipeline.jsx`
is legacy and non-authoritative. It is intentionally not changed or connected by
the Calendar Core implementation. The canonical source for future calendar
surfaces is the project-scoped Publication Calendar Core contract and its
read-model. Migrating the legacy UI requires a separate, owner-approved UI
change after this Core contract is accepted.
