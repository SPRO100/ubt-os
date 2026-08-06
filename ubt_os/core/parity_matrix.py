"""Legacy-to-canonical parity matrix for cutover.

Thirty operational routes still live in the legacy webhook server. The
versioned gateway covers authentication, health, the dashboard boundary,
orchestrator chat and control surfaces — and almost none of the rest. That gap
is the real distance to cutover, and the purpose of this module is to make it
countable instead of reassuring.

The matrix follows the same discipline as the integration maturity registry:
`PROVEN` requires a recorded evidence reference and cannot be declared. An
entry that merely intends to be reconciled is `PLANNED`, and a route nobody
has designed a successor for is `LEGACY_ONLY` rather than quietly absent.

The legacy route list is parsed from `main.py` rather than copied, so a route
added there without a matrix entry fails a test instead of being discovered
during the cutover it was supposed to be part of.
"""
from __future__ import annotations

import ast
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

MAIN = Path(__file__).resolve().parents[1] / "main.py"


class ParityStatus(StrEnum):
    #: A canonical successor exists and equivalence was recorded.
    PROVEN = "proven"
    #: A successor exists but does not yet cover the legacy behaviour.
    PARTIAL = "partial"
    #: Core exists; no canonical route is exposed yet.
    PLANNED = "planned"
    #: No successor is designed. The route stays legacy through cutover.
    LEGACY_ONLY = "legacy_only"


#: Statuses that still need work before the legacy route can be retired.
UNRECONCILED = frozenset({ParityStatus.PARTIAL, ParityStatus.PLANNED, ParityStatus.LEGACY_ONLY})


class ParityRejected(ValueError):
    """Raised when an entry claims more than its evidence supports."""


@dataclass(frozen=True, slots=True)
class ParityEntry:
    legacy_route: str
    status: ParityStatus
    successor: str | None = None
    evidence: str | None = None
    note: str = ""

    def __post_init__(self) -> None:
        if self.status is ParityStatus.PROVEN and not (self.successor and self.evidence):
            raise ParityRejected(f"{self.legacy_route}: PROVEN requires a successor and recorded evidence")
        if self.status in {ParityStatus.PARTIAL, ParityStatus.PLANNED} and not self.successor:
            raise ParityRejected(f"{self.legacy_route}: {self.status} requires a named successor")
        if self.status is ParityStatus.LEGACY_ONLY and self.successor:
            raise ParityRejected(f"{self.legacy_route}: LEGACY_ONLY must not name a successor")

    @property
    def blocks_cutover(self) -> bool:
        return self.status in UNRECONCILED


def _entry(route: str, status: ParityStatus, **kwargs) -> ParityEntry:
    return ParityEntry(legacy_route=route, status=status, **kwargs)


_ENTRIES: tuple[ParityEntry, ...] = (
    # --- covered by the versioned gateway ---
    _entry(
        "/health/live",
        ParityStatus.PROVEN,
        successor="GET /api/v1/health/live",
        evidence="tests/test_api_gateway.py",
    ),
    _entry(
        "/orchestrator/chat",
        ParityStatus.PROVEN,
        successor="POST /api/v1/orchestrator/chat",
        evidence="tests/test_api_gateway.py",
    ),
    _entry(
        "/health/check-all",
        ParityStatus.PARTIAL,
        successor="GET /api/v1/health/ready",
        note="readiness exposes only normalized dependency states, not the legacy detail",
    ),
    _entry(
        "/agents/run",
        ParityStatus.PARTIAL,
        successor="POST /api/v1/dashboard/actions/{action}",
        note="the action proxy covers a closed enum, not every agent the legacy route accepts",
    ),
    # --- Core exists, no canonical route yet ---
    _entry("/run/nutra", ParityStatus.PLANNED, successor="content_production_core + orchestrator control"),
    _entry("/run/ubt", ParityStatus.PLANNED, successor="content_production_core + orchestrator control"),
    _entry("/publish/direct", ParityStatus.PLANNED, successor="publication_core"),
    _entry("/publish/bulk", ParityStatus.PLANNED, successor="publication_core"),
    _entry("/analytics/sync", ParityStatus.PLANNED, successor="attribution_economics_core"),
    _entry("/knowledge/synthesize", ParityStatus.PLANNED, successor="project_brain_core"),
    _entry("/knowledge/kb", ParityStatus.PLANNED, successor="project_brain_core"),
    _entry("/system/emergency-pause", ParityStatus.PLANNED, successor="orchestrator control plane"),
    _entry("/risk/pause-accounts", ParityStatus.PLANNED, successor="orchestrator control plane"),
    _entry("/risk/run", ParityStatus.PLANNED, successor="orchestrator control plane"),
    _entry("/run/account-check", ParityStatus.PLANNED, successor="publication_core account fleet"),
    _entry("/run/daily-report", ParityStatus.PLANNED, successor="reporting_core + report_presentation"),
    # --- no successor designed ---
    _entry("/video/stock", ParityStatus.LEGACY_ONLY, note="media pipeline retires with the legacy server"),
    _entry("/video/uniqualize", ParityStatus.LEGACY_ONLY, note="media pipeline retires with the legacy server"),
    _entry("/video/cleanup-expired", ParityStatus.LEGACY_ONLY, note="cron-driven storage maintenance"),
    _entry("/video/delete", ParityStatus.LEGACY_ONLY, note="cron-driven storage maintenance"),
    _entry("/caption", ParityStatus.LEGACY_ONLY, note="media production step, not a control surface"),
    _entry("/tts", ParityStatus.LEGACY_ONLY, note="media production step, not a control surface"),
    _entry("/obsidian/write", ParityStatus.LEGACY_ONLY, note="operator vault tooling"),
    _entry("/obsidian/append", ParityStatus.LEGACY_ONLY, note="operator vault tooling"),
    _entry("/run/obsidian-sync", ParityStatus.LEGACY_ONLY, note="operator vault tooling"),
    _entry("/accounts/parse-file", ParityStatus.LEGACY_ONLY, note="operator import tooling"),
    _entry("/accounts/delete-cascade", ParityStatus.LEGACY_ONLY, note="operator maintenance tooling"),
    _entry("/run/pipeline", ParityStatus.LEGACY_ONLY, note="legacy alias retained for existing crons"),
    _entry("/metrics", ParityStatus.LEGACY_ONLY, note="scrape endpoint; the observability contract is separate"),
    _entry("/health/env", ParityStatus.LEGACY_ONLY, note="diagnostic endpoint, not part of the canonical surface"),
)

PARITY_MATRIX: dict[str, ParityEntry] = {entry.legacy_route: entry for entry in _ENTRIES}


def declared_legacy_routes(source: Path | None = None) -> frozenset[str]:
    """Parse the legacy route paths out of `main.py`.

    The routes live in a dict literal inside the request handler, so the file
    is read with `ast` rather than imported: importing would pull the whole
    server, and matching with a regular expression would drift the first time
    the literal is reformatted.
    """
    tree = ast.parse((source or MAIN).read_text(encoding="utf-8"))
    found: set[str] = set()
    for node in ast.walk(tree):
        # POST dispatch table: routes = { "/path": handler, ... }
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Dict):
            targets = [t.id for t in node.targets if isinstance(t, ast.Name)]
            if "routes" in targets:
                found.update(
                    key.value
                    for key in node.value.keys
                    if isinstance(key, ast.Constant) and isinstance(key.value, str) and key.value.startswith("/")
                )
        # GET dispatch: if clean_path == "/path":
        if isinstance(node, ast.Compare) and isinstance(node.left, ast.Name) and node.left.id == "clean_path":
            for comparator in node.comparators:
                if isinstance(comparator, ast.Constant) and isinstance(comparator.value, str):
                    if comparator.value.startswith("/"):
                        found.add(comparator.value)
    return frozenset(found)


def undeclared_routes(source: Path | None = None) -> frozenset[str]:
    """Legacy routes with no matrix entry — the dangerous set."""
    return declared_legacy_routes(source) - set(PARITY_MATRIX)


def cutover_blockers() -> tuple[ParityEntry, ...]:
    return tuple(sorted((e for e in _ENTRIES if e.blocks_cutover), key=lambda e: e.legacy_route))


def summary() -> dict[ParityStatus, int]:
    counts: dict[ParityStatus, int] = {status: 0 for status in ParityStatus}
    for entry in _ENTRIES:
        counts[entry.status] += 1
    return counts
