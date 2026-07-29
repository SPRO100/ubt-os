from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
GOVERNANCE = ROOT / "docs" / "governance"


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_canonical_spec_hashes_are_immutable() -> None:
    assert _sha256(ROOT / "UBT-OS-Codex-Spec-v3.0-2026-07-25.md") == (
        "b2fbdc43573b81b6ae3f154529d6bb73e2af8bd518cb9e7cedeb3d004f686d38"
    )
    assert _sha256(ROOT / "UBT-OS-Codex-Completion-Spec-v4.0-2026-07-27.md") == (
        "71e182ec081e1c1e7c0acffb59e8899c795ab044645d00822b729e05fb3fc5b9"
    )


def test_traceability_and_runtime_register_are_complete() -> None:
    matrix = (GOVERNANCE / "spec-traceability-matrix.md").read_text(encoding="utf-8")
    ids = re.findall(r"^\| (V[34]-[A-Z0-9-]+) ", matrix, re.MULTILINE)
    assert len(ids) == 91
    assert len(set(ids)) == 91
    assert "ROADMAP-GAP" not in matrix
    for requirement_id in (
        "V3-ACC-001",
        "V3-CUR-001",
        "V3-MON-001",
        "V3-SAA-001",
        "V4-C10-001",
    ):
        row = next(line for line in matrix.splitlines() if line.startswith(f"| {requirement_id} "))
        assert "RESOLVED BY OWNER AMENDMENT" in row
    assert {f"RG-{number:02d}" for number in range(1, 23)} <= set(re.findall(r"RG-\d{2}", matrix))
    assert {f"DIR-{number:03d}" for number in range(1, 32)} <= set(re.findall(r"DIR-\d{3}", matrix))


def test_initial_runtime_gates_remain_22_and_exclude_r11() -> None:
    roadmap = (GOVERNANCE / "repository-first-roadmap.md").read_text(encoding="utf-8")
    gate_block = roadmap.split("All of the following remain mandatory:", 1)[1].split(
        "All 22 gates above are mandatory", 1
    )[0]
    gate_lines = [line for line in gate_block.splitlines() if re.match(r"^\d+\.", line)]
    assert [int(line.split(".", 1)[0]) for line in gate_lines] == list(range(1, 23))
    assert "R11" not in "\n".join(gate_lines)
    assert "production readiness is `NO-GO`" in roadmap


def test_autonomous_state_and_visual_inventory_are_restart_safe() -> None:
    state = json.loads((GOVERNANCE / "autonomous-execution-state.json").read_text(encoding="utf-8"))
    required = {
        "currentMilestone",
        "ralphPhase",
        "branch",
        "baseSha",
        "implementationSha",
        "lastVerifiedSha",
        "pullRequest",
        "iteration",
        "milestoneRequirements",
        "testStatus",
        "independentAuditStatus",
        "openFindings",
        "deferredTasks",
        "nextStep",
        "blockers",
        "productionReadiness",
    }
    assert required <= state.keys()
    assert state["productionReadiness"] == "NO-GO"
    assert state["pullRequest"]["draft"] is True
    assert state["pullRequest"]["base"] == "codex/repository-first-core"
    assert state["pullRequest"]["head"] == "codex/r00-spec-traceability"

    inventory = json.loads(
        (ROOT / "docs" / "design" / "dashboard-v4-reference-inventory.json").read_text(encoding="utf-8")
    )
    assert inventory["rules"]["binaryFilesCommitted"] is False
    assert inventory["rules"]["implementationBlockedUntilHashVerifiedAndOwnerApproved"] is True
    assert inventory["rules"]["silentReplacementProhibited"] is True
    assert len(inventory["files"]) == 2
    assert {item["sha256"] for item in inventory["files"]} == {
        "41a7e9e53501e0c2f041af5cd0110e53c79685b3726c2093d0487b170b043078",
        "e7a32298a961387f3cd2bb51a11e1886b284a063aa1518dbad7fd9c9667e83fa",
    }


def test_agents_points_to_the_protocol() -> None:
    agents = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
    assert "docs/governance/autonomous-ralph-loop-protocol.md" in agents
    assert "docs/governance/autonomous-execution-state.json" in agents
