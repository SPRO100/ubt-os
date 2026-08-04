from __future__ import annotations

import hashlib
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_dashboard_v4_inventory_is_hash_verified_but_owner_gate_remains_closed() -> None:
    inventory_path = ROOT / "docs" / "design" / "dashboard-v4-reference-inventory.json"
    inventory = json.loads(inventory_path.read_text(encoding="utf-8"))
    assert inventory["status"] == "PENDING_OWNER_SOURCE_APPROVAL"
    assert inventory["rules"]["implementationBlockedUntilHashVerifiedAndOwnerApproved"] is True
    assert inventory["rules"]["binaryFilesCommitted"] is False
    assert len(inventory["files"]) == 2
    for item in inventory["files"]:
        assert len(item["sha256"]) == 64
        assert item["ownerApprovalStatus"] == "PENDING"


def test_dashboard_v4_does_not_select_or_replace_inventoried_visual_sources() -> None:
    v4 = ROOT / "dashboard" / "src" / "v4"
    assert not v4.exists(), "Dashboard V4 must remain fail-closed until owner source approval"
    inventory = ROOT / "docs" / "design" / "dashboard-v4-reference-inventory.json"
    digest = hashlib.sha256(inventory.read_bytes()).hexdigest()
    assert digest == "be8e8c9bfcb5c85b4c552939e024107cc3cad1dfa6b3eab296e6ee6b7a0e214f"


def test_dashboard_v3_sources_remain_present_for_rollback() -> None:
    assert (ROOT / "dashboard" / "src" / "v3" / "CanonicalApp.jsx").exists()
