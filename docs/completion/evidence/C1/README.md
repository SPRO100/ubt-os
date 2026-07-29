# C1 evidence

Evidence зафиксирован для implementation SHA
`bcc15c6f9fa05deeb3d4334049490644dcf4bf78`.

## E1 artifacts

- `repository-checks.md` — sanitized checks и skipped disclosure.
- `manifest.json` — status каждого C1 acceptance criterion.
- GitHub CI
  [30302828089](https://github.com/SPRO100/ubt-os/actions/runs/30302828089)
  — test, dashboard и security jobs зелёные.
- PostgreSQL/authorization/retry/parity:
  `tests/test_orchestrator_integration_spine.py`.
- API role matrix: `tests/test_orchestrator_control_api.py`.
- Telegram parity: `tests/test_telegram_v2.py`.
- Dashboard intake/lifecycle: `dashboard/src/v3/OrchestratorPanel.test.jsx`.
- Staging execution plan: `docs/completion/C1-staging-plan.md`.

## Evidence boundary

Эти artifacts подтверждают E1. Они не заменяют E2: staging environment,
staging database, test workspace и staging Telegram bot не были предоставлены.
CI, fixtures, mocks и вручную добавленные строки не считаются реальным staging
evidence. Credentials, cookies, PII и реальные external IDs в evidence
отсутствуют. `owner_accepted=false`.
