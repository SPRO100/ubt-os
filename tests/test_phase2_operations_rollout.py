"""Deployment contracts for Phase 2 server tasks and durable jobs."""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from ubt_os.cli.phase2_operations import verify_schema

ROOT = Path(__file__).resolve().parents[1]


class FakeQuery:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []
        self.current_table = ""

    def table(self, name: str) -> FakeQuery:
        self.current_table = name
        return self

    def select(self, columns: str) -> FakeQuery:
        self.calls.append((self.current_table, columns))
        return self

    def limit(self, _count: int) -> FakeQuery:
        return self

    def execute(self) -> SimpleNamespace:
        return SimpleNamespace(data=[])


def test_operations_schema_verifier_exposes_only_status_and_counts():
    query = FakeQuery()
    assert verify_schema(query) == {
        "operational_schema": "ok",
        "operational_tables": 4,
    }
    assert [table for table, _columns in query.calls] == [
        "tasks",
        "jobs",
        "job_attempts",
        "dead_letter_jobs",
    ]


def test_operations_migration_scripts_require_backup_and_empty_rollback():
    apply_script = (
        ROOT / "scripts" / "apply-phase2-operations-migration.sh"
    ).read_text(encoding="utf-8")
    rollback_script = (
        ROOT / "scripts" / "rollback-phase2-operations-migration.sh"
    ).read_text(encoding="utf-8")
    preflight = (
        ROOT / "scripts" / "domain-foundation-preflight.sh"
    ).read_text(encoding="utf-8")

    assert "PHASE2_OPERATIONS_BACKUP_MANIFEST" in apply_script
    assert "sha256sum --check" in apply_script
    assert "17_server_tasks_durable_jobs.sql" in apply_script
    assert 'DOMAIN_V2:-}" != "false"' in rollback_script
    assert "CONFIRM_PHASE2_OPERATIONS_ROLLBACK" in rollback_script
    assert "17_server_tasks_durable_jobs.rollback.sql" in rollback_script
    assert "python -m ubt_os.cli.domain_foundation" in preflight
    assert "python -m ubt_os.cli.phase2_operations" in preflight
