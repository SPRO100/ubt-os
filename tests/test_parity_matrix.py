"""Legacy-to-canonical parity matrix.

The point of the matrix is that the distance to cutover stays countable. The
test that matters most parses the legacy server and fails when a route has no
entry — a matrix maintained by hand would drift silently, and drift is exactly
what a cutover checklist cannot survive.
"""

from __future__ import annotations

import pytest

from ubt_os.core.parity_matrix import (
    MAIN,
    PARITY_MATRIX,
    ParityEntry,
    ParityRejected,
    ParityStatus,
    cutover_blockers,
    declared_legacy_routes,
    legacy_route_handlers,
    summary,
    undeclared_routes,
)


# --- the matrix tracks the server it describes ------------------------------


def test_every_legacy_route_has_an_entry() -> None:
    missing = sorted(undeclared_routes())
    assert missing == [], f"legacy routes with no parity entry: {missing}"


def test_the_matrix_describes_no_route_that_does_not_exist() -> None:
    stale = sorted(set(PARITY_MATRIX) - declared_legacy_routes())
    assert stale == [], f"parity entries for routes the server no longer has: {stale}"


def test_every_post_entry_names_the_handler_it_actually_maps_from() -> None:
    """Naming the handler forces the author to open it.

    The first draft mapped /run/daily-report to the reporting core when its
    handler summarizes the dead-letter queue, and called /run/pipeline a
    compatibility alias when it is the generic entry point. Both mistakes came
    from writing the mapping without reading the code.
    """
    actual = legacy_route_handlers()
    for route, entry in sorted(PARITY_MATRIX.items()):
        expected = actual.get(route)
        if expected is None:
            assert entry.legacy_handler is None, f"{route}: GET route must not name a handler"
        else:
            assert entry.legacy_handler == expected, (
                f"{route}: matrix says {entry.legacy_handler!r}, server dispatches {expected!r}"
            )


def test_the_daily_report_route_is_not_mapped_to_the_reporting_core() -> None:
    """Regression for the specific mis-mapping this correction fixes."""
    entry = PARITY_MATRIX["/run/daily-report"]
    assert entry.legacy_handler == "_run_report"
    assert "reporting_core" not in (entry.successor or "")


MEDIA_ROUTES = ("/caption", "/tts", "/video/stock", "/video/uniqualize", "/video/delete", "/video/cleanup-expired")


@pytest.mark.parametrize("route", MEDIA_ROUTES)
def test_media_routes_are_not_written_off_as_legacy_only(route: str) -> None:
    """R3 already laid the ports these routes belong to.

    They were first marked LEGACY_ONLY on the reasoning that a media
    production step is "not a control surface". That conflated two different
    things: content_production_core defines ContentCaptionProvider,
    ContentTTSProvider, VideoGenerationProvider, ContentStoragePort and the
    ACCOUNT_EDITION lineage stage precisely for this work.
    """
    entry = PARITY_MATRIX[route]
    assert entry.status is not ParityStatus.LEGACY_ONLY
    assert entry.successor and "content_production_core" in entry.successor


@pytest.mark.parametrize("route", MEDIA_ROUTES)
def test_media_routes_are_upgraded_to_partial_with_a_real_dispatcher_named(route: str) -> None:
    """A real, tested dispatcher now exists (media_route_parity.py) for all
    six media routes -- PARTIAL, not PROVEN, because nothing wires the
    routes themselves to call it yet; the note must say so rather than
    overclaim."""
    entry = PARITY_MATRIX[route]
    assert entry.status is ParityStatus.PARTIAL
    assert "media_route_parity" in entry.successor
    assert entry.evidence == "tests/test_media_route_parity.py"
    assert "wires the" in entry.note


def test_risk_scoring_points_at_where_its_decisions_land() -> None:
    """A real, tested mapping from an already-computed legacy risk level onto
    AccountHealth/AccountSafetyState now exists (legacy_risk_parity.py) --
    PARTIAL, not PROVEN, because nothing wires the /risk/run route itself to
    call it yet; the note must say so rather than overclaim."""
    entry = PARITY_MATRIX["/risk/run"]
    assert entry.status is ParityStatus.PARTIAL
    assert entry.successor and "account_health" in entry.successor
    assert "legacy_risk_parity" in entry.successor
    assert "AccountFleet" in entry.note


def test_route_extraction_reads_the_real_server() -> None:
    routes = declared_legacy_routes()
    assert MAIN.exists()
    # a handful of anchors that must be present for the parse to be trusted
    for anchor in ("/run/nutra", "/health/live", "/publish/direct", "/metrics"):
        assert anchor in routes


def test_route_extraction_survives_reformatting() -> None:
    """AST parsing, not text matching: layout changes must not lose a route."""
    reformatted = (
        "def do_POST(self):\n"
        "    routes = {\n"
        '        "/run/nutra":\n'
        "            self._run_nutra,\n"
        '        "/publish/direct": self._publish,\n'
        "    }\n"
        "def do_GET(self):\n"
        '    if clean_path == "/metrics":\n'
        "        pass\n"
    )
    import tempfile
    from pathlib import Path

    with tempfile.TemporaryDirectory() as directory:
        scratch = Path(directory) / "fake_main.py"
        scratch.write_text(reformatted, encoding="utf-8")
        assert declared_legacy_routes(scratch) == frozenset({"/run/nutra", "/publish/direct", "/metrics"})


# --- proven cannot be declared ----------------------------------------------


def test_proven_requires_a_successor_and_evidence() -> None:
    with pytest.raises(ParityRejected):
        ParityEntry("/x", ParityStatus.PROVEN, successor="POST /api/v1/x")
    with pytest.raises(ParityRejected):
        ParityEntry("/x", ParityStatus.PROVEN, evidence="tests/test_x.py")


def test_partial_and_planned_require_a_named_successor() -> None:
    for status in (ParityStatus.PARTIAL, ParityStatus.PLANNED):
        with pytest.raises(ParityRejected):
            ParityEntry("/x", status)


def test_legacy_only_must_not_name_a_successor() -> None:
    """Naming one would imply a plan that does not exist."""
    with pytest.raises(ParityRejected):
        ParityEntry("/x", ParityStatus.LEGACY_ONLY, successor="POST /api/v1/x")


def test_a_valid_proven_entry_is_accepted() -> None:
    entry = ParityEntry("/x", ParityStatus.PROVEN, successor="POST /api/v1/x", evidence="tests/test_x.py")
    assert entry.blocks_cutover is False


# --- the matrix is honest about the distance --------------------------------


def test_every_evidence_reference_points_at_a_file_that_exists() -> None:
    """A non-empty string is not evidence.

    The first draft of this matrix cited two test files that did not exist;
    checking only that the field was populated let the fabrication through.
    """
    root = MAIN.resolve().parents[1]
    for entry in PARITY_MATRIX.values():
        if entry.evidence:
            assert (root / entry.evidence).is_file(), f"{entry.legacy_route}: missing {entry.evidence}"


def test_every_declared_proven_entry_carries_evidence() -> None:
    for entry in PARITY_MATRIX.values():
        if entry.status is ParityStatus.PROVEN:
            assert entry.evidence, entry.legacy_route


def test_unreconciled_routes_are_reported_as_cutover_blockers() -> None:
    blockers = cutover_blockers()
    assert blockers, "a matrix with no blockers would mean cutover is ready"
    assert all(entry.blocks_cutover for entry in blockers)


def test_most_of_the_legacy_surface_is_still_unreconciled() -> None:
    """Recorded as a fact, not a target: this is the real cutover distance."""
    counts = summary()
    assert counts[ParityStatus.PROVEN] < counts[ParityStatus.LEGACY_ONLY] + counts[ParityStatus.PLANNED]
    assert sum(counts.values()) == len(PARITY_MATRIX)


def test_no_entry_claims_proven_without_a_canonical_successor_path() -> None:
    for entry in PARITY_MATRIX.values():
        if entry.status is ParityStatus.PROVEN:
            assert entry.successor and "/api/v1" in entry.successor, entry.legacy_route


# --- corrections found while building C10/C11 --------------------------------


def test_emergency_pause_is_upgraded_to_partial_with_the_mechanism_difference_named() -> None:
    """A real, tested workspace pause now exists (control.pause/control.stop),
    but it does not touch accounts.status the way the legacy route does --
    PARTIAL, not PROVEN, and the note must say so rather than overclaim."""
    entry = PARITY_MATRIX["/system/emergency-pause"]
    assert entry.status is ParityStatus.PARTIAL
    assert "control.pause" in entry.successor or "control.stop" in entry.successor
    assert "accounts.status" in entry.note


def test_knowledge_routes_point_at_the_real_project_brain_store_not_the_duplicate_engine() -> None:
    """project_brain_core.py (ProjectBrainCore/CandidateState) is a separate,
    less mature repository-only engine -- ProjectBrain.jsx was found to be
    speaking its vocabulary by mistake while wiring Dashboard V4 (PR #112).
    The parity matrix must not repeat that mistake by naming it as the
    successor for these two legacy routes."""
    for route in ("/knowledge/kb", "/knowledge/synthesize"):
        entry = PARITY_MATRIX[route]
        assert "project_brain_core" not in entry.successor
        assert "ProjectBrainStore" in entry.successor


def test_account_check_points_at_the_real_assessment_engine() -> None:
    entry = PARITY_MATRIX["/run/account-check"]
    assert "account_health" in entry.successor
