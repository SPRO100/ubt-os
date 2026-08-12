"""Канонический поиск, provenance и durable-граница Project Brain."""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from ubt_os.api.errors import ApiProblem

_TOKEN = re.compile(r"[a-zа-яё0-9]{2,}", re.IGNORECASE)
_ACTIVE_STATUSES = frozenset({"active", "verified"})


def _knowledge_role(item: dict[str, Any]) -> str:
    kind = str(item.get("knowledge_type", "")).upper()
    if kind == "HYPOTHESIS":
        return "hypothesis"
    if kind in {"PLAYBOOK", "PATTERN", "RULE"}:
        return "lesson"
    return "finding"


def _context_freshness(item: dict[str, Any]) -> str:
    if item.get("is_stale") is True:
        return "stale"
    if item.get("expires_at") is None and item.get("review_at") is None:
        return "unknown"
    return "fresh"


@dataclass(frozen=True, slots=True)
class LearningBudget:
    max_seconds: int
    max_cost_minor: int

    def __post_init__(self) -> None:
        if not 1 <= self.max_seconds <= 3600:
            raise ValueError("Learning time cap must be between 1 and 3600 seconds")
        if not 1 <= self.max_cost_minor <= 100_000_000:
            raise ValueError("Learning monetary cap must be configured")

    def permits(self, *, elapsed_seconds: float, spent_minor: int) -> bool:
        return (
            0 <= elapsed_seconds < self.max_seconds
            and 0 <= spent_minor < self.max_cost_minor
        )

    def remaining_seconds(self, elapsed_seconds: float) -> float:
        return max(0.0, self.max_seconds - max(0.0, elapsed_seconds))

    def remaining_cost_minor(self, spent_minor: int) -> int:
        return max(0, self.max_cost_minor - max(0, spent_minor))


def _timestamp(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def is_stale(item: dict[str, Any], *, now: datetime | None = None) -> bool:
    current = (now or datetime.now(UTC)).astimezone(UTC)
    for field in ("expires_at", "review_at"):
        raw = item.get(field)
        if raw:
            value = _timestamp(raw)
            if value is None:
                return True
            if value <= current:
                return True
    return False


def rank_knowledge(
    query: str,
    items: list[dict[str, Any]],
    *,
    now: datetime | None = None,
    limit: int = 10,
    include_stale: bool = False,
) -> list[dict[str, Any]]:
    """Ранжирует tenant-filtered строки, не возвращая небезопасные знания."""
    if not 1 <= limit <= 50:
        raise ValueError("Retrieval limit is invalid")
    terms = set(_TOKEN.findall(query.lower()))
    ranked: list[tuple[float, dict[str, Any]]] = []
    for item in items:
        if item.get("status") not in _ACTIVE_STATUSES:
            continue
        stale = is_stale(item, now=now)
        if stale and not include_stale:
            continue
        if item.get("policy_critical") and not item.get("approved_by_auth_user_id"):
            continue
        haystack = " ".join(
            str(item.get(field, "")) for field in ("title", "normalized_content", "tags")
        ).lower()
        matched = len(terms & set(_TOKEN.findall(haystack)))
        if terms and matched == 0:
            continue
        confidence = float(item.get("confidence", 0))
        if not 0 <= confidence <= 1:
            continue
        scope_weight = {
            "PROJECT": 1.0,
            "MARKET": 0.9,
            "CAMPAIGN": 0.9,
            "WORKSPACE": 0.75,
            "NICHE": 0.65,
            "GLOBAL": 0.5,
        }.get(str(item.get("scope")), 0.7)
        conflict_penalty = (
            0.5 if item.get("conflict_status") == "open" else 0.0
        )
        stale_penalty = 1.0 if stale else 0.0
        score = matched * 2 + confidence + scope_weight
        score -= conflict_penalty + stale_penalty
        ranked.append((score, {**item, "is_stale": stale}))
    ranked.sort(
        key=lambda pair: (
            pair[0],
            str(pair[1].get("captured_at", "")),
            str(pair[1].get("id", "")),
        ),
        reverse=True,
    )
    return [item for _, item in ranked[:limit]]


class ProjectBrainStore:
    """Типизированная граница над tenant-scoped RPC базы данных Phase 4."""

    def __init__(self, data_client: Any) -> None:
        self._data_client = data_client

    async def _optional_one(
        self,
        function_name: str,
        arguments: dict[str, Any],
        *,
        trace_id: str,
    ) -> dict[str, Any] | None:
        rows = await self._data_client.call_rpc(
            function_name,
            arguments,
            trace_id=trace_id,
        )
        if len(rows) > 1:
            raise ApiProblem(
                502,
                "project_brain_invalid_response",
                "Project Brain returned an invalid response",
            )
        return rows[0] if rows else None

    async def _one(
        self,
        function_name: str,
        arguments: dict[str, Any],
        *,
        trace_id: str,
    ) -> dict[str, Any]:
        row = await self._optional_one(
            function_name,
            arguments,
            trace_id=trace_id,
        )
        if row is None:
            raise ApiProblem(
                502,
                "project_brain_invalid_response",
                "Project Brain returned an invalid response",
            )
        return row

    async def record_item(
        self,
        *,
        item_id: UUID,
        source_id: UUID,
        workspace_id: UUID,
        project_id: UUID | None,
        auth_user_id: str,
        payload: dict[str, Any],
        trace_id: str,
    ) -> dict[str, Any]:
        return await self._one(
            "record_knowledge_item_v4",
            {
                "p_item_id": str(item_id),
                "p_source_id": str(source_id),
                "p_workspace_id": str(workspace_id),
                "p_project_id": str(project_id) if project_id else None,
                "p_auth_user_id": auth_user_id,
                "p_payload": payload,
            },
            trace_id=trace_id,
        )

    async def verify_item(
        self,
        *,
        verified_item_id: UUID,
        candidate_id: UUID,
        workspace_id: UUID,
        auth_user_id: str,
        reason: str,
        trace_id: str,
    ) -> dict[str, Any]:
        return await self._one(
            "verify_knowledge_item_v4",
            {
                "p_verified_item_id": str(verified_item_id),
                "p_candidate_id": str(candidate_id),
                "p_workspace_id": str(workspace_id),
                "p_auth_user_id": auth_user_id,
                "p_reason": reason,
            },
            trace_id=trace_id,
        )

    async def search(
        self,
        *,
        workspace_id: UUID,
        project_id: UUID,
        auth_user_id: str,
        query: str,
        include_stale: bool,
        limit: int,
        trace_id: str,
    ) -> list[dict[str, Any]]:
        rows = await self._data_client.call_rpc(
            "search_project_knowledge_v4",
            {
                "p_workspace_id": str(workspace_id),
                "p_project_id": str(project_id),
                "p_auth_user_id": auth_user_id,
                "p_query": query,
                "p_include_stale": include_stale,
                "p_limit": min(max(limit * 4, limit), 200),
            },
            trace_id=trace_id,
        )
        return rank_knowledge(
            query,
            rows,
            limit=limit,
            include_stale=include_stale,
        )

    async def retrieve_context(
        self,
        *,
        workspace_id: UUID,
        project_id: UUID,
        auth_user_id: str,
        query: str,
        language: str | None,
        geo: str | None,
        limit: int,
        trace_id: str,
    ) -> dict[str, Any]:
        """Build typed Strategy Lab context from durable Core sources only."""
        try:
            knowledge = await self.search(
                workspace_id=workspace_id,
                project_id=project_id,
                auth_user_id=auth_user_id,
                query=query,
                include_stale=False,
                limit=limit,
                trace_id=trace_id,
            )
        except ApiProblem:
            return {
                "status": "unavailable",
                "workspace_id": workspace_id,
                "project_id": project_id,
                "query": query,
                "language": language,
                "geo": geo,
                "items": [],
                "uncertainty": ["knowledge_source_unavailable"],
            }

        uncertainty: list[str] = []
        items: list[dict[str, Any]] = []
        for row in knowledge:
            if language and row.get("language") not in {language, "und"}:
                continue
            if geo and row.get("geo") not in {geo, None}:
                continue
            items.append(
                {
                    "id": row["id"],
                    "role": _knowledge_role(row),
                    "scope": row["scope"],
                    "project_id": row.get("project_id"),
                    "title": row["title"],
                    "content": row["normalized_content"],
                    "confidence": row["confidence"],
                    "status": row["status"],
                    "language": row["language"],
                    "geo": row.get("geo"),
                    "captured_at": row["captured_at"],
                    "freshness": _context_freshness(row),
                    "provenance_source": row.get("source_reference"),
                    "provenance_timestamp": row["captured_at"],
                    "owner_approved": bool(row.get("approved_by_auth_user_id")),
                }
            )

        try:
            promotions = await self._data_client.rows(
                "project_brain_lesson_promotions",
                [
                    ("select", "id,workspace_id,source_project_id,target_scope,language,geo,title,generalized_content,confidence,status,approved_at,expires_at,invalidated_at"),
                    ("workspace_id", f"eq.{workspace_id}"),
                    ("status", "eq.approved"),
                    ("order", "approved_at.desc"),
                    ("limit", str(limit * 2)),
                ],
                trace_id=trace_id,
            )
            terms = set(_TOKEN.findall(query.lower()))
            for row in promotions:
                if language and row.get("language") not in {language, "und"}:
                    continue
                if geo and row.get("geo") not in {geo, None}:
                    continue
                expires_at = _timestamp(row.get("expires_at"))
                if expires_at is not None and expires_at <= datetime.now(UTC):
                    continue
                haystack = f"{row.get('title', '')} {row.get('generalized_content', '')}".lower()
                if terms and not terms.intersection(set(_TOKEN.findall(haystack))):
                    continue
                items.append(
                    {
                        "id": row["id"],
                        "role": "lesson",
                        "scope": row["target_scope"],
                        # Do not disclose another project's identity through a reusable lesson.
                        "project_id": None,
                        "title": row["title"],
                        "content": row["generalized_content"],
                        "confidence": row["confidence"],
                        "status": row["status"],
                        "language": row["language"],
                        "geo": row.get("geo"),
                        "captured_at": row["approved_at"],
                        "freshness": "fresh",
                        "provenance_source": "owner_approved_project_brain_promotion",
                        "provenance_timestamp": row["approved_at"],
                        "owner_approved": True,
                    }
                )
        except ApiProblem:
            uncertainty.append("reusable_lessons_unavailable")

        items.sort(
            key=lambda item: (float(item.get("confidence", 0)), str(item.get("captured_at", ""))),
            reverse=True,
        )
        items = items[:limit]
        if not items:
            status = "partial" if uncertainty else "empty"
        else:
            status = "partial" if uncertainty else "ready"
        return {
            "status": status,
            "workspace_id": workspace_id,
            "project_id": project_id,
            "query": query,
            "language": language,
            "geo": geo,
            "items": items,
            "uncertainty": uncertainty,
        }

    async def promote_lesson(
        self,
        *,
        promotion_id: UUID,
        workspace_id: UUID,
        auth_user_id: str,
        payload: dict[str, Any],
        idempotency_key: str,
        trace_id: str,
    ) -> dict[str, Any]:
        return await self._one(
            "promote_project_brain_lesson_v1",
            {
                "p_promotion_id": str(promotion_id),
                "p_workspace_id": str(workspace_id),
                "p_source_project_id": str(payload["source_project_id"]),
                "p_source_item_id": str(payload["source_item_id"]),
                "p_auth_user_id": auth_user_id,
                "p_target_scope": payload["target_scope"],
                "p_language": payload["language"],
                "p_geo": payload.get("geo"),
                "p_title": payload["title"],
                "p_generalized_content": payload["generalized_content"],
                "p_confidence": payload["confidence"],
                "p_idempotency_key": idempotency_key,
                "p_reason": payload["reason"],
                "p_expires_at": payload.get("expires_at"),
            },
            trace_id=trace_id,
        )

    async def bootstrap(
        self,
        *,
        snapshot_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        auth_user_id: str,
        trace_id: str,
    ) -> dict[str, Any]:
        return await self._one(
            "bootstrap_project_brain_v4",
            {
                "p_snapshot_id": str(snapshot_id),
                "p_workspace_id": str(workspace_id),
                "p_project_id": str(project_id),
                "p_auth_user_id": auth_user_id,
            },
            trace_id=trace_id,
        )

    async def latest_passport(
        self,
        *,
        workspace_id: UUID,
        project_id: UUID,
        trace_id: str,
    ) -> dict[str, Any] | None:
        rows = await self._data_client.rows(
            "knowledge_snapshots",
            [
                (
                    "select",
                    "id,workspace_id,project_id,snapshot_type,version,"
                    "title,snapshot,knowledge_item_ids,created_by_auth_user_id,"
                    "created_at",
                ),
                ("workspace_id", f"eq.{workspace_id}"),
                ("project_id", f"eq.{project_id}"),
                ("snapshot_type", "eq.niche_passport"),
                ("order", "version.desc"),
                ("limit", "1"),
            ],
            trace_id=trace_id,
        )
        return rows[0] if rows else None

    async def update_learning_settings(
        self,
        *,
        workspace_id: UUID,
        auth_user_id: str,
        payload: dict[str, Any],
        trace_id: str,
    ) -> dict[str, Any]:
        return await self._one(
            "upsert_learning_settings_v4",
            {
                "p_workspace_id": str(workspace_id),
                "p_auth_user_id": auth_user_id,
                "p_payload": payload,
            },
            trace_id=trace_id,
        )

    async def get_learning_settings(
        self,
        *,
        workspace_id: UUID,
        trace_id: str,
    ) -> dict[str, Any] | None:
        rows = await self._data_client.rows(
            "workspace_learning_settings",
            [
                (
                    "select",
                    "workspace_id,enabled,schedule_time,timezone,max_seconds,"
                    "max_cost_minor,currency,digest_min_changes,"
                    "updated_by_auth_user_id,updated_at",
                ),
                ("workspace_id", f"eq.{workspace_id}"),
                ("limit", "1"),
            ],
            trace_id=trace_id,
        )
        return rows[0] if rows else None

    async def schedule_run(
        self,
        *,
        run_id: UUID,
        job_id: UUID,
        workspace_id: UUID,
        project_id: UUID | None,
        auth_user_id: str,
        idempotency_key: str,
        trace_id: str,
    ) -> dict[str, Any]:
        return await self._one(
            "schedule_learning_run_v4",
            {
                "p_run_id": str(run_id),
                "p_job_id": str(job_id),
                "p_workspace_id": str(workspace_id),
                "p_project_id": str(project_id) if project_id else None,
                "p_auth_user_id": auth_user_id,
                "p_idempotency_key": idempotency_key,
            },
            trace_id=trace_id,
        )

    async def get_run(
        self,
        *,
        run_id: UUID,
        workspace_id: UUID,
        trace_id: str,
    ) -> dict[str, Any] | None:
        rows = await self._data_client.rows(
            "learning_runs",
            [
                (
                    "select",
                    "id,workspace_id,project_id,job_id,run_kind,status,"
                    "scheduled_for,started_at,completed_at,time_cap_seconds,"
                    "elapsed_seconds,cost_cap_minor,spent_minor,currency,"
                    "significant_changes,digest,error_summary,created_at",
                ),
                ("workspace_id", f"eq.{workspace_id}"),
                ("id", f"eq.{run_id}"),
                ("limit", "1"),
            ],
            trace_id=trace_id,
        )
        return rows[0] if rows else None

    async def record_experiment_learning(
        self,
        *,
        event_id: UUID,
        source_id: UUID,
        item_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        auth_user_id: str,
        payload: dict[str, Any],
        trace_id: str,
    ) -> dict[str, Any]:
        return await self._one(
            "record_experiment_learning_v4",
            {
                "p_event_id": str(event_id),
                "p_source_id": str(source_id),
                "p_item_id": str(item_id),
                "p_workspace_id": str(workspace_id),
                "p_project_id": str(project_id),
                "p_auth_user_id": auth_user_id,
                "p_payload": payload,
            },
            trace_id=trace_id,
        )

    async def schedule_due(self, *, trace_id: str, limit: int = 100) -> int:
        rows = await self._data_client.call_rpc(
            "schedule_due_learning_runs_v4",
            {"p_now": datetime.now(UTC).isoformat(), "p_limit": limit},
            trace_id=trace_id,
        )
        if len(rows) != 1:
            raise ApiProblem(
                502,
                "project_brain_invalid_response",
                "Project Brain scheduler returned an invalid response",
            )
        value = rows[0].get("scheduled_count")
        if not isinstance(value, int) or value < 0:
            raise ApiProblem(
                502,
                "project_brain_invalid_response",
                "Project Brain scheduler returned an invalid response",
            )
        return value

    async def claim_run(
        self,
        *,
        worker_id: str,
        lease_seconds: int,
        trace_id: str,
    ) -> dict[str, Any] | None:
        return await self._optional_one(
            "claim_project_brain_job_v4",
            {
                "p_worker_id": worker_id,
                "p_lease_seconds": lease_seconds,
            },
            trace_id=trace_id,
        )

    async def start_run(
        self,
        *,
        run_id: UUID,
        job_id: UUID,
        worker_id: str,
        trace_id: str,
    ) -> dict[str, Any]:
        return await self._one(
            "start_learning_run_v4",
            {
                "p_run_id": str(run_id),
                "p_job_id": str(job_id),
                "p_worker_id": worker_id,
            },
            trace_id=trace_id,
        )

    async def list_research_queue(
        self,
        *,
        run_id: UUID,
        workspace_id: UUID,
        trace_id: str,
    ) -> list[dict[str, Any]]:
        return await self._data_client.rows(
            "research_queue",
            [
                (
                    "select",
                    "id,workspace_id,run_id,project_id,priority,topic,"
                    "dedupe_key,source_type,source_reference,status,"
                    "estimated_cost_minor,actual_cost_minor,metadata",
                ),
                ("workspace_id", f"eq.{workspace_id}"),
                ("run_id", f"eq.{run_id}"),
                ("status", "eq.pending"),
                ("order", "priority.asc,created_at.asc"),
                ("limit", "500"),
            ],
            trace_id=trace_id,
        )

    async def mark_research_item(
        self,
        *,
        queue_item_id: UUID,
        run_id: UUID,
        status: str,
        actual_cost_minor: int,
        result_summary: str,
        trace_id: str,
    ) -> dict[str, Any]:
        return await self._one(
            "finish_research_item_v4",
            {
                "p_queue_item_id": str(queue_item_id),
                "p_run_id": str(run_id),
                "p_status": status,
                "p_actual_cost_minor": actual_cost_minor,
                "p_result_summary": result_summary,
            },
            trace_id=trace_id,
        )

    async def finish_run(
        self,
        *,
        run_id: UUID,
        status: str,
        elapsed_seconds: int,
        significant_changes: int,
        digest: dict[str, Any] | None,
        error_summary: str | None,
        trace_id: str,
    ) -> dict[str, Any]:
        return await self._one(
            "finish_learning_run_v4",
            {
                "p_run_id": str(run_id),
                "p_status": status,
                "p_elapsed_seconds": elapsed_seconds,
                "p_significant_changes": significant_changes,
                "p_digest": digest,
                "p_error_summary": error_summary,
            },
            trace_id=trace_id,
        )
