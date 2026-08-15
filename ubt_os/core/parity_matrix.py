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

`LEGACY_ONLY` is the easiest status to get wrong, because writing it off costs
nothing today and everything at cutover. The first draft used it for the six
media routes on the reasoning that a production step is "not a control
surface" — which conflated *not being a control surface* with *having no
canonical home*. R3 had already defined `ContentCaptionProvider`,
`ContentTTSProvider`, `VideoGenerationProvider`, `ContentStoragePort` and the
`ACCOUNT_EDITION` lineage stage for exactly this work. Before marking anything
`LEGACY_ONLY`, look for the port first.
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
    #: Handler this route dispatches to, verified against `main.py`.
    #: Required for POST routes: the first draft of this matrix mapped
    #: `/run/daily-report` to the reporting core when the handler actually
    #: summarizes the dead-letter queue, and mislabelled `/run/pipeline` as a
    #: compatibility alias when it is the generic entry point. Both errors came
    #: from writing a mapping without opening the handler, so naming the handler
    #: is now part of making the claim.
    legacy_handler: str | None = None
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
        legacy_handler="_run_orchestrator_chat",
        successor="POST /api/v1/orchestrator/chat",
        evidence="tests/test_api_gateway.py",
    ),
    _entry(
        "/health/check-all",
        ParityStatus.PARTIAL,
        legacy_handler="_run_health_check_post",
        successor="GET /api/v1/health/ready",
        note="readiness exposes only normalized dependency states, not the legacy detail",
    ),
    _entry(
        "/agents/run",
        ParityStatus.PARTIAL,
        legacy_handler="_run_agent",
        successor="POST /api/v1/dashboard/actions/{action}",
        note="the action proxy covers a closed enum, not every agent the legacy route accepts",
    ),
    # --- Core exists, no canonical route yet ---
    _entry(
        "/run/pipeline",
        ParityStatus.PLANNED,
        legacy_handler="_run_pipeline",
        successor="content_production_core",
        note="generic entry point taking any vertical; nutra and ubt are its compatibility aliases",
    ),
    _entry(
        "/run/nutra",
        ParityStatus.PLANNED,
        legacy_handler="_run_nutra",
        successor="content_production_core",
        note="compatibility alias for existing n8n crons; same run_video_pipeline call",
    ),
    _entry(
        "/run/ubt",
        ParityStatus.PLANNED,
        legacy_handler="_run_ubt",
        successor="content_production_core",
        note="compatibility alias for existing n8n crons; same run_video_pipeline call",
    ),
    _entry("/publish/direct", ParityStatus.PLANNED, legacy_handler="_run_publish_direct", successor="publication_core"),
    _entry("/publish/bulk", ParityStatus.PLANNED, legacy_handler="_run_publish_bulk", successor="publication_core"),
    _entry(
        "/analytics/sync",
        ParityStatus.PLANNED,
        legacy_handler="_run_analytics_sync",
        successor="attribution_economics_core",
        note="ingests native per-post engagement; attribution lineage is a separate concern",
    ),
    _entry(
        "/knowledge/synthesize",
        ParityStatus.PLANNED,
        legacy_handler="_run_knowledge_synthesize",
        successor="services.project_brain.ProjectBrainStore.schedule_run",
        note="corrected from an earlier 'project_brain_core' successor: that module (ProjectBrainCore, "
        "CandidateState) is a separate, less mature repository-only engine for the same general idea, not what "
        "this route's real canonical replacement turned out to be (found while wiring Dashboard V4's Project "
        "Brain section in PR #112). schedule_run queues a real Postgres-backed learning run, but the LLM "
        "synthesis A18 actually performs is Runtime work the queued job does not itself do.",
    ),
    _entry(
        "/knowledge/kb",
        ParityStatus.PARTIAL,
        legacy_handler="_run_kb_search",
        successor="services.project_brain.ProjectBrainStore.search",
        evidence="tests/test_project_brain_migration.py",
        note="a real, Postgres-backed search route exists and is wired into Dashboard V4's Project Brain screen "
        "(PR #112), but it searches a different table under a different taxonomy (knowledge_items, free-text "
        "query) than the legacy route's kb_entries (entry_key = process.platform.vertical.scheme) -- not the "
        "same data, so not PROVEN.",
    ),
    _entry(
        "/system/emergency-pause",
        ParityStatus.PARTIAL,
        legacy_handler="_run_emergency_pause",
        successor="control_surfaces_core.ControlSurfaceEngine (control.pause / control.stop)",
        evidence="tests/test_workspace_emergency_pause.py",
        note="a real, tested workspace-wide pause exists and blocks new orchestrator-action approval/execution, "
        "but it is not the same mechanism as the legacy route: the legacy handler flips every active account's "
        "accounts.status to 'paused' directly, which every legacy publishing pipeline checks before it acts. "
        "The canonical pause touches no accounts row and does not stop legacy pipelines already in flight.",
    ),
    _entry(
        "/risk/pause-accounts",
        ParityStatus.PLANNED,
        legacy_handler="_run_risk_pause_accounts",
        successor="orchestrator control plane",
    ),
    _entry(
        "/run/account-check",
        ParityStatus.PLANNED,
        legacy_handler="_run_checker",
        successor="account_health.assess / apply_to_fleet",
        note="a real, typed, deterministic assessment engine exists (account_health.py, PR #85/#86) and writes "
        "its verdict onto AccountFleet, but nothing exposes it as a callable route yet -- there is no way to "
        "trigger a fresh assessment over HTTP the way the legacy route does, only to read whatever verdict was "
        "last written.",
    ),
    _entry(
        "/run/daily-report",
        ParityStatus.PLANNED,
        legacy_handler="_run_report",
        successor="alerts_core digest",
        note="summarizes the dead-letter queue, not business results; the reporting core is unrelated",
    ),
    # --- media: R3 already laid the ports; media_route_parity now dispatches onto them ---
    _entry(
        "/caption",
        ParityStatus.PARTIAL,
        legacy_handler="_run_caption",
        successor="content_production_core.ContentCaptionProvider via media_route_parity.dispatch_caption; "
        "/api/v1/workspaces/{workspace_id}/projects/{project_id}/media/caption",
        evidence="tests/test_media_route_parity.py",
        note="the internal HTTP handler wires the route through the provider-neutral dispatcher, but provider "
        "availability is still runtime-dependent; the legacy handler remains unchanged and parity is not PROVEN.",
    ),
    _entry(
        "/tts",
        ParityStatus.PARTIAL,
        legacy_handler="_run_tts",
        successor="content_production_core.ContentTTSProvider via media_route_parity.dispatch_tts; "
        "/api/v1/workspaces/{workspace_id}/projects/{project_id}/media/tts",
        evidence="tests/test_media_route_parity.py",
        note="the internal HTTP handler wires the route through the provider-neutral dispatcher, but provider "
        "availability is still runtime-dependent; the legacy handler remains unchanged and parity is not PROVEN.",
    ),
    _entry(
        "/video/stock",
        ParityStatus.PARTIAL,
        legacy_handler="_run_video_stock",
        successor="content_production_core.VideoGenerationProvider via media_route_parity.dispatch_video_stock; "
        "/api/v1/workspaces/{workspace_id}/projects/{project_id}/media/video/stock",
        evidence="tests/test_media_route_parity.py",
        note="a stock pipeline is one adapter behind the port, not a separate concern. The internal HTTP handler "
        "wires the route through the dispatcher, but provider availability remains runtime-dependent and parity "
        "is not PROVEN.",
    ),
    _entry(
        "/video/uniqualize",
        ParityStatus.PARTIAL,
        legacy_handler="_run_video_uniqualize",
        successor="content_production_core LineageStage.ACCOUNT_EDITION via media_route_parity.derive_account_editions; "
        "/api/v1/workspaces/{workspace_id}/projects/{project_id}/media/video/uniqualize",
        evidence="tests/test_media_route_parity.py",
        note="producing a per-account edition of a master is exactly what the lineage stage models. The internal "
        "HTTP handler wires the pure derivation, but the scope resolver/provider remains runtime-dependent; the "
        "legacy ffmpeg jitter has no Core equivalent, so parity is not PROVEN.",
    ),
    _entry(
        "/video/delete",
        ParityStatus.PARTIAL,
        legacy_handler="_run_video_delete",
        successor="content_production_core.ContentStoragePort via media_route_parity.dispatch_video_delete; "
        "/api/v1/workspaces/{workspace_id}/projects/{project_id}/media/video/delete",
        evidence="tests/test_media_route_parity.py",
        note="the internal HTTP handler wires the route through the provider-neutral storage dispatcher, but "
        "storage availability is runtime-dependent; no file is deleted without an adapter and parity is not PROVEN.",
    ),
    _entry(
        "/video/cleanup-expired",
        ParityStatus.PARTIAL,
        legacy_handler="_run_video_cleanup_expired",
        successor="content_production_core.ContentStoragePort via media_route_parity.dispatch_video_cleanup_expired; "
        "/api/v1/workspaces/{workspace_id}/projects/{project_id}/media/video/cleanup-expired",
        evidence="tests/test_media_route_parity.py",
        note="cron-driven, but the deletion itself is the storage port's. The internal HTTP handler wires the "
        "best-effort dispatcher; storage availability remains runtime-dependent and parity is not PROVEN.",
    ),
    _entry(
        "/risk/run",
        ParityStatus.PARTIAL,
        legacy_handler="_run_risk",
        successor="legacy_risk_parity.from_legacy_risk_level / apply_legacy_risk_to_fleet onto account_health's AccountHealth/AccountSafetyState",
        evidence="tests/test_legacy_risk_parity.py",
        note="the score has no canonical Core and does not need a second one; where its decisions land does. "
        "A pure, tested mapping from an already-computed legacy risk level (safe/caution/high/stop) onto the "
        "canonical health/safety pair now exists, but nothing wires it to the route yet -- /risk/run still runs "
        "the legacy RiskScorer end to end and writes accounts.publishing_enabled/max_posts_per_day directly, "
        "never calling this mapping or AccountFleet.",
    ),
    # --- no successor designed ---
    _entry(
        "/obsidian/write", ParityStatus.LEGACY_ONLY, legacy_handler="_run_obsidian_write", note="operator vault tooling"
    ),
    _entry(
        "/obsidian/append",
        ParityStatus.LEGACY_ONLY,
        legacy_handler="_run_obsidian_append",
        note="operator vault tooling",
    ),
    _entry(
        "/run/obsidian-sync", ParityStatus.LEGACY_ONLY, legacy_handler="_run_obsidian", note="operator vault tooling"
    ),
    _entry(
        "/accounts/parse-file",
        ParityStatus.LEGACY_ONLY,
        legacy_handler="_run_parse_file",
        note="operator import tooling",
    ),
    _entry(
        "/accounts/delete-cascade",
        ParityStatus.LEGACY_ONLY,
        legacy_handler="_run_delete_account_cascade",
        note="operator maintenance tooling",
    ),
    _entry("/metrics", ParityStatus.LEGACY_ONLY, note="scrape endpoint; the observability contract is separate"),
    _entry("/health/env", ParityStatus.LEGACY_ONLY, note="diagnostic endpoint, not part of the canonical surface"),
)

PARITY_MATRIX: dict[str, ParityEntry] = {entry.legacy_route: entry for entry in _ENTRIES}


def legacy_route_handlers(source: Path | None = None) -> dict[str, str | None]:
    """Parse route paths and their handler names out of `main.py`.

    The routes live in a dict literal inside the request handler, so the file
    is read with `ast` rather than imported: importing would pull the whole
    server, and matching with a regular expression would drift the first time
    the literal is reformatted. GET paths are dispatched by comparison and
    have no handler name, so they map to `None`.
    """
    tree = ast.parse((source or MAIN).read_text(encoding="utf-8"))
    found: dict[str, str | None] = {}
    for node in ast.walk(tree):
        # POST dispatch table: routes = { "/path": self._handler, ... }
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Dict):
            if not any(isinstance(t, ast.Name) and t.id == "routes" for t in node.targets):
                continue
            for key, value in zip(node.value.keys, node.value.values, strict=False):
                if not (isinstance(key, ast.Constant) and isinstance(key.value, str)):
                    continue
                if not key.value.startswith("/"):
                    continue
                handler = value.attr if isinstance(value, ast.Attribute) else None
                found[key.value] = handler
        # GET dispatch: if clean_path == "/path":
        if isinstance(node, ast.Compare) and isinstance(node.left, ast.Name) and node.left.id == "clean_path":
            for comparator in node.comparators:
                if isinstance(comparator, ast.Constant) and isinstance(comparator.value, str):
                    if comparator.value.startswith("/"):
                        found.setdefault(comparator.value, None)
    return found


def declared_legacy_routes(source: Path | None = None) -> frozenset[str]:
    return frozenset(legacy_route_handlers(source))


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
