"""Repository-only consistency checks for the post-Lean-Core reconciliation."""

from __future__ import annotations

import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_r6_report_does_not_overclaim_its_blocked_manifest() -> None:
    report = (ROOT / "docs/completion/R6-completion-report.md").read_text(encoding="utf-8")
    manifest = json.loads((ROOT / "docs/completion/evidence/R6/manifest.json").read_text(encoding="utf-8"))

    assert "E1 PARTIAL / BLOCKED" in report
    assert manifest["status"] == "partial_blocked"
    assert manifest["reconciliation"]["historical_component_sha_is_not_current_head"] is True
    assert manifest["reconciliation"]["runtime_evidence_claimed"] is False


def test_reconciliation_preserves_runtime_no_go_boundary() -> None:
    manifest = json.loads((ROOT / "docs/completion/evidence/R6/manifest.json").read_text(encoding="utf-8"))
    boundary = manifest["evidence_boundary"]

    assert boundary["runtime_evidence_claimed"] is False
    assert boundary["e2"] == "deferred_by_owner"
    assert boundary["e3"] == "pending"
    assert boundary["e4"] == "pending"
    assert boundary["production_readiness"] == "no_go"
