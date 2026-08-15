# Self-hosted CI runner

The repository variable `UBT_SELF_HOSTED_CI` is the explicit switch for the
repository-scoped `ubt-ci` runner. It is disabled unless its exact value is
`true`; the existing GitHub-hosted jobs remain the fallback.

The self-hosted runner is an unprivileged system account without sudo, Docker
group membership, Docker socket access, production paths, production secrets,
or runtime volumes. PostgreSQL 16 is a separate user-owned cluster bound only
to loopback. The `test` job creates a uniquely named disposable database and
removes it with an `always()` cleanup step. The `test`, `security`, and
`dashboard` check names are unchanged and all commands remain substantive.

Before enabling the variable, verify the repository runner is online and has
the labels `self-hosted`, `Linux`, `X64`, and `ubt-ci`. Disable the variable to
return immediately to the GitHub-hosted path.
