"""C11 operational runbooks.

E1 acceptance criterion 4: runbooks contain rollback and no secret values.
The committed-secret-scan CLI already walks the whole repository (including
docs/), so it is the authority on the "no secret values" half; this file
only pins the "contains rollback" half, which nothing else checks.
"""
from __future__ import annotations

from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
RUNBOOKS_DIR = ROOT / "docs" / "runbooks"

#: The eight categories C11 names, plus reconciliation (the companion
#: runbook for reconciliation_core.py, referenced from operator.md).
C11_RUNBOOKS = (
    "deployment.md",
    "backup-restore.md",
    "incident.md",
    "adapter.md",
    "project.md",
    "market.md",
    "cost.md",
    "operator.md",
    "reconciliation.md",
)


@pytest.mark.parametrize("name", C11_RUNBOOKS)
def test_the_runbook_exists(name: str) -> None:
    assert (RUNBOOKS_DIR / name).is_file(), name


@pytest.mark.parametrize("name", C11_RUNBOOKS)
def test_the_runbook_names_a_rollback(name: str) -> None:
    text = (RUNBOOKS_DIR / name).read_text(encoding="utf-8")
    assert "## Rollback" in text, f"{name}: no Rollback section"
    # the section must say something, not just exist as a bare heading
    section = text.split("## Rollback", 1)[1]
    next_heading = section.find("\n## ")
    body = section[: next_heading if next_heading != -1 else None].strip()
    assert len(body) > 40, f"{name}: Rollback section is empty or trivial"


@pytest.mark.parametrize("name", C11_RUNBOOKS)
def test_the_runbook_states_its_evidence_status(name: str) -> None:
    """No runbook may imply a rehearsed procedure when none has run --
    every one must open by naming what it actually is: repository
    evidence, not a completed Runtime rehearsal."""
    text = (RUNBOOKS_DIR / name).read_text(encoding="utf-8")
    assert "repository evidence only" in text, f"{name}: missing an explicit E1 evidence-status line"
