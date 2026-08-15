"""R6-AC-08/09/10/15: Dashboard V4 Core against the canonical API only.

The owner approved both inventoried visual sources on 2026-08-06, which opens
the hash gate. These tests keep the gate honest afterwards: the inventory must
still pin the source hashes, the bundle must stay free of credentials, direct
database access and provider lock-in, and seeded data must remain labelled as
test-only. V3 stays on disk as the rollback path.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
V4 = ROOT / "dashboard" / "src" / "v4"
INVENTORY = ROOT / "docs" / "design" / "dashboard-v4-reference-inventory.json"


def _v4_sources() -> dict[str, str]:
    return {path.name: path.read_text(encoding="utf-8") for path in sorted(V4.rglob("*")) if path.is_file()}


def _production_sources() -> dict[str, str]:
    """Everything except the test files and the labelled test-only fixtures."""
    return {
        name: text
        for name, text in _v4_sources().items()
        if ".test." not in name and name != "testOnlyFixtures.js"
    }


# --- R6-AC-08: hash gate and owner approval ---------------------------------


def test_dashboard_v4_inventory_records_owner_approval_and_still_pins_hashes() -> None:
    inventory = json.loads(INVENTORY.read_text(encoding="utf-8"))
    assert inventory["status"] == "OWNER_APPROVED"
    assert inventory["ownerApproval"]["date"] == "2026-08-06"
    # the substitution gate survives approval; it is what makes a later swap
    # of a visual source detectable
    assert inventory["rules"]["silentReplacementProhibited"] is True
    assert inventory["rules"]["replacementRequiresOwnerApprovalAndInventoryUpdate"] is True
    assert inventory["rules"]["inventoryPresenceIsApproval"] is False
    assert inventory["rules"]["binaryFilesCommitted"] is False
    assert inventory["ownerApproval"]["binariesStillUncommitted"] is True
    assert len(inventory["files"]) == 2
    for item in inventory["files"]:
        assert len(item["sha256"]) == 64
        assert item["ownerApprovalStatus"] == "APPROVED"
        assert item["ownerApprovalDate"] == "2026-08-06"


def test_dashboard_v4_inventory_content_is_pinned() -> None:
    digest = hashlib.sha256(INVENTORY.read_bytes()).hexdigest()
    assert digest == "42615151cfc0dc43189a32ea234871b17e6c821b7c205f6a292c30851ea6f428"


def test_uninventoried_visual_influence_is_recorded_but_never_an_approval() -> None:
    """The V4 screens were not built from the two approved sources.

    Neither was available to the implementation. Recording what actually
    informed the work keeps a reviewer from reading the approved hashes as the
    provenance of the screens — but the record must not become a side door: an
    uninventoried source stays unapproved, and promoting it into `files` is a
    substitution that needs owner approval.
    """
    inventory = json.loads(INVENTORY.read_text(encoding="utf-8"))
    influence = inventory["unInventoriedInfluence"]
    assert influence["informedImplementation"] is True
    assert influence["matchesAnInventoriedSource"] is False
    assert influence["approvedAsSubstitute"] is False
    # it must not be smuggled in as a third approved source
    assert len(inventory["files"]) == 2
    approved = {item["sha256"] for item in inventory["files"]}
    assert not any(sha.startswith(influence["sourceSha256"]) for sha in approved)
    # a truncated digest may never be presented as a full one
    assert influence["shaIsTruncated"] is True
    assert len(influence["sourceSha256"]) < 64


def test_seeded_dashboard_data_is_labelled_test_only() -> None:
    fixtures = (V4 / "testOnlyFixtures.js").read_text(encoding="utf-8")
    # every fixture builds a stamped envelope; a plain envelope here would let
    # fabricated numbers render as if they were live
    assert "testOnlyEnvelope" in fixtures
    assert "export function testOnlyEnvelope" not in fixtures
    for marker in ("import { ActionLifecycle, DataState, testOnlyEnvelope }",):
        assert marker in fixtures
    assert " envelope(" not in fixtures
    contracts = (V4 / "contracts.js").read_text(encoding="utf-8")
    assert "isTestOnly: true" in contracts
    states = (V4 / "states.jsx").read_text(encoding="utf-8")
    assert 'data-test-only="true"' in states


def test_no_production_source_imports_the_test_only_fixtures() -> None:
    """The labelling only matters if fabricated data never reaches a build."""
    for name, text in _production_sources().items():
        assert "testOnlyFixtures" not in text, f"{name} must not import seeded fixtures"
    root = (V4 / "V4Root.jsx").read_text(encoding="utf-8")
    assert "createCanonicalClient" in root


# --- R6-AC-09: canonical typed client and required screens ------------------


def test_dashboard_v4_ships_the_canonical_sections_and_client() -> None:
    names = set(_v4_sources())
    for required in (
        "CanonicalV4App.jsx",
        "Shell.jsx",
        "V4Root.jsx",
        "canonicalClient.js",
        "contracts.js",
        "capability.js",
        "states.jsx",
        "ui.jsx",
    ):
        assert required in names, f"missing canonical V4 module: {required}"


def test_dashboard_v4_covers_every_section_of_the_canonical_intent() -> None:
    """The owner's canonical intent lists eleven areas plus Projects; each needs a screen.

    The owner explicitly asked for project creation to live in the left-nav
    as its own section (previously a header popover whose validation was
    easy to miss, which read as "the button doesn't work") -- so the
    canonical count is twelve, not the original eleven.
    """
    names = set(_v4_sources())
    for section in (
        "Today.jsx",
        "Projects.jsx",
        "StrategyLab.jsx",
        "Approvals.jsx",
        "ContentPipeline.jsx",
        "MediaOperations.jsx",
        "ContentCalendar.jsx",
        "AccountFleet.jsx",
        "ProjectBrain.jsx",
        "ProfitCenter.jsx",
        "Reports.jsx",
        "SystemHealth.jsx",
    ):
        assert section in names, f"missing canonical V4 section: {section}"
    shell = (V4 / "Shell.jsx").read_text(encoding="utf-8")
    assert shell.count("id: '") == 12


def test_dashboard_v4_offers_all_three_canonical_decisions() -> None:
    """The core supports approve, revise and reject; the surface must too."""
    ui = (V4 / "ui.jsx").read_text(encoding="utf-8")
    for label in ("Одобрить", "Изменить", "Отклонить"):
        assert label in ui
    assert "REVISION_REQUESTED" in (V4 / "contracts.js").read_text(encoding="utf-8")


def test_the_project_and_subproject_switcher_exists() -> None:
    shell = (V4 / "Shell.jsx").read_text(encoding="utf-8")
    assert 'aria-label="Активный проект"' in shell
    assert 'aria-label="Подпроект"' in shell


def test_dashboard_v4_client_uses_only_the_versioned_gateway() -> None:
    client = (V4 / "canonicalClient.js").read_text(encoding="utf-8")
    assert "const API_ROOT = '/api/v1'" in client
    assert "credentials: 'same-origin'" in client
    # a closed route map; the browser never follows a server-supplied path
    assert "const ROUTES = Object.freeze({" in client
    assert "encodeURIComponent" in client


def test_dashboard_v4_renders_every_honest_data_state() -> None:
    contracts = (V4 / "contracts.js").read_text(encoding="utf-8")
    for state in ("LOADING", "READY", "EMPTY", "PARTIAL", "STALE", "UNAVAILABLE", "ERROR"):
        assert f"{state}:" in contracts
    states = (V4 / "states.jsx").read_text(encoding="utf-8")
    assert "RUSSIAN_STATE_LABELS" in states


def test_dashboard_v4_surfaces_the_action_lifecycle() -> None:
    contracts = (V4 / "contracts.js").read_text(encoding="utf-8")
    for lifecycle in ("PROPOSED", "APPROVED", "REJECTED", "RETRYABLE", "DLQ", "DUPLICATE", "UNAVAILABLE"):
        assert f"{lifecycle}:" in contracts
    ui = (V4 / "ui.jsx").read_text(encoding="utf-8")
    assert "LIFECYCLE_LABELS" in ui


# --- R6-AC-10: forbidden markers, accessibility, responsiveness -------------


def test_dashboard_v4_contains_no_credential_or_provider_lock_in() -> None:
    forbidden = (
        "localStorage",
        "sessionStorage",
        "supabase",
        "SUPABASE",
        "Authorization",
        "Bearer",
        "apikey",
        "api_key",
        "service_role",
        "higgsfield",
        "publer",
        "elevenlabs",
        "keitaro",
        "anthropic",
    )
    for name, text in _production_sources().items():
        for marker in forbidden:
            assert marker not in text, f"{name} must not reference {marker}"


def test_dashboard_v4_never_reaches_a_database_or_provider_directly() -> None:
    for name, text in _production_sources().items():
        if name == "canonicalClient.js":
            continue
        assert "fetch(" not in text, f"{name} must go through the canonical client"
        assert "http://" not in text and "https://" not in text, f"{name} must not embed an absolute endpoint"


def test_dashboard_v4_meets_the_accessibility_baseline() -> None:
    shell = (V4 / "Shell.jsx").read_text(encoding="utf-8")
    assert "v4-skip-link" in shell
    assert "aria-current=" in shell
    assert 'aria-label="Разделы"' in shell
    assert "tabIndex={-1}" in shell
    states = (V4 / "states.jsx").read_text(encoding="utf-8")
    assert 'role="status"' in states
    assert "aria-live=" in states
    assert "aria-busy=" in states


def test_dashboard_v4_is_responsive_and_respects_reduced_motion() -> None:
    css = (V4 / "v4.css").read_text(encoding="utf-8")
    assert "@media (prefers-reduced-motion: reduce)" in css
    assert "transition-duration: 0.01ms !important" in css
    assert "clamp(" in css
    assert "repeat(auto-fit, minmax(" in css
    assert ":focus-visible" in css


# --- R6-AC-15: provider-neutral capability and maturity views ---------------


def test_dashboard_capability_view_is_provider_neutral_and_honest() -> None:
    capability = (V4 / "capability.js").read_text(encoding="utf-8")
    for state in ("READY", "PARTIAL", "PENDING_EXTERNAL", "UNAVAILABLE", "UNKNOWN"):
        assert f"{state}:" in capability
    # capabilities, not vendors
    for name in ("research", "language", "media", "storage", "publication", "source", "exchange_rate", "messaging"):
        assert f"'{name}'" in capability
    assert "assertProviderNeutral" in capability


# --- rollback ---------------------------------------------------------------


def test_dashboard_v3_sources_remain_present_for_rollback() -> None:
    assert (ROOT / "dashboard" / "src" / "v3" / "CanonicalApp.jsx").exists()
