"""Static safety gates for the manual C1 staging preflight."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "c1-staging-preflight.yml"
CHECKLIST = ROOT / "docs" / "completion" / "C1-staging-manual-checklist.md"


def test_c1_staging_workflow_is_branch_and_path_bound_and_read_only():
    workflow = WORKFLOW.read_text(encoding="utf-8")

    assert "push:" in workflow
    assert "workflow_dispatch:" not in workflow
    assert "pull_request:" not in workflow
    assert "branches:" in workflow
    assert "- codex/c01-orchestrator-spine" in workflow
    assert "paths:" in workflow
    assert "- .github/workflows/c1-staging-preflight.yml" in workflow
    assert "github.event_name == 'push'" in workflow
    assert "github.ref == 'refs/heads/codex/c01-orchestrator-spine'" in workflow
    assert "name: c1-staging" in workflow
    assert "contents: read" in workflow
    assert "persist-credentials: false" in workflow
    assert "8af6a8a3dec589b66f843bdecb2fada400e84dfc" in workflow
    assert workflow.index("actions/checkout@v4") < workflow.index("secrets.")
    assert "C1_STAGING_READY: ${{ vars.C1_STAGING_READY }}" in workflow
    assert (
        workflow.count("if: ${{ vars.C1_STAGING_READY == 'true' }}") == 3
    )
    assert "infrastructure preflight remains PENDING" in workflow

    for forbidden in (
        "environment: production",
        "name: production",
        "DEPLOY_HOST",
        "DEPLOY_USER",
        "DEPLOY_SSH_KEY",
        "git pull",
        "docker compose up",
        "psql ",
        "TELEGRAM_BOT_TOKEN",
        '[[ ! -e "/opt/ubt-os" ]]',
    ):
        assert forbidden not in workflow


def test_c1_staging_workflow_requires_dark_flags_and_prefixed_secrets():
    workflow = WORKFLOW.read_text(encoding="utf-8")

    for flag in (
        "NEW_API_ENABLED",
        "DASHBOARD_BFF_ENABLED",
        "RLS_ENFORCED",
        "SECURITY_AUDIT_V2",
        "DOMAIN_V2",
        "ORCHESTRATOR_V3",
        "PROJECT_BRAIN_V4",
        "TELEGRAM_V2",
        "DASHBOARD_V3",
        "VITE_DASHBOARD_BFF_ENABLED",
        "VITE_DASHBOARD_V3",
    ):
        assert flag in workflow
    assert "${flag_name} must not be enabled by staging preparation" in workflow
    assert "${flag_name} must be false for the infrastructure preflight" in workflow

    for secret in (
        "C1_STAGING_SSH_PRIVATE_KEY",
        "C1_STAGING_SSH_KNOWN_HOSTS",
        "C1_STAGING_DATABASE_URL",
        "C1_STAGING_SUPABASE_URL",
        "C1_STAGING_SUPABASE_PUBLISHABLE_KEY",
        "C1_STAGING_SUPABASE_SERVICE_KEY",
        "C1_STAGING_REDIS_PASSWORD",
        "C1_STAGING_WEBHOOK_SECRET",
        "C1_STAGING_BACKUP_ENCRYPTION_PASSPHRASE",
    ):
        assert f"secrets.{secret}" in workflow


def test_manual_checklist_records_isolation_rollout_rollback_and_telegram_order():
    checklist = CHECKLIST.read_text(encoding="utf-8")

    for required in (
        "PR #62 Draft",
        "codex/c01-orchestrator-spine",
        "8af6a8a3dec589b66f843bdecb2fada400e84dfc",
        "c1-staging",
        "Do not reuse repository-level `DEPLOY_HOST`",
        "all ten scenarios",
        "RLS catalog checks",
        "Runtime rollback is preferred",
        "Final Telegram stage after working HTTPS",
        "does not authorize Phase C2",
    ):
        assert required in checklist
