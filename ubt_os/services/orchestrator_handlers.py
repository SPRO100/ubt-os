"""Closed registry of C1 internal-only orchestrator handlers."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any
from uuid import UUID, uuid5

from ubt_os.workers.orchestrator import (
    ActionExecutionContext,
    ActionHandler,
)

_INTERNAL_NAMESPACE = UUID("dcd20435-5198-4b65-822d-47bb3609ef1d")


class InternalOrchestratorHandlers:
    def __init__(
        self,
        *,
        control_store: Any,
        domain_store: Any,
        project_brain_store: Any,
    ) -> None:
        self.control_store = control_store
        self.domain_store = domain_store
        self.project_brain_store = project_brain_store

    async def checklist(
        self,
        context: ActionExecutionContext,
    ) -> dict[str, Any]:
        steps = context.payload.get("steps")
        if not isinstance(steps, list) or not 1 <= len(steps) <= 100:
            raise ValueError("Checklist must contain between 1 and 100 steps")
        normalized: list[str] = []
        for step in steps:
            if not isinstance(step, str) or not 1 <= len(step.strip()) <= 500:
                raise ValueError("Checklist step is invalid")
            normalized.append(step.strip())
        return {"completed_steps": normalized, "count": len(normalized)}

    async def project_propose(
        self,
        context: ActionExecutionContext,
    ) -> dict[str, Any]:
        summary = context.payload.get("summary")
        if not isinstance(summary, dict):
            raise ValueError("Project proposal summary is required")
        return {
            "proposal_recorded": True,
            "summary": summary,
            "external_side_effects": False,
        }

    async def project_create(
        self,
        context: ActionExecutionContext,
    ) -> dict[str, Any]:
        if context.project_id is not None:
            raise ValueError("Project bootstrap action must be workspace-scoped")
        if context.payload.get("schema_version") != 1:
            raise ValueError("Project bootstrap schema is unsupported")
        resource_ids = context.payload.get("resource_ids")
        if not isinstance(resource_ids, dict):
            raise ValueError("Project bootstrap resource IDs are required")
        for key in (
            "project_id",
            "policy_id",
            "policy_version_id",
            "market_id",
            "source_id",
            "offer_id",
            "campaign_id",
            "brain_snapshot_id",
        ):
            UUID(str(resource_ids[key]))
        return await self.control_store.create_project_from_action(
            action_id=context.action_id,
            trace_id=context.trace_id,
        )

    async def policy_propose(
        self,
        context: ActionExecutionContext,
    ) -> dict[str, Any]:
        if context.project_id is None:
            raise ValueError("Policy proposal requires a project")
        content = context.payload.get("content")
        if not isinstance(content, dict):
            raise ValueError("Policy proposal content is required")
        return {
            "proposal_recorded": True,
            "project_id": str(context.project_id),
            "policy": content,
            "external_side_effects": False,
        }

    async def policy_activate(
        self,
        context: ActionExecutionContext,
    ) -> dict[str, Any]:
        if context.project_id is None:
            raise ValueError("Policy activation requires a project")
        return await self.control_store.activate_policy_from_action(
            action_id=context.action_id,
            trace_id=context.trace_id,
        )

    async def project_brain_bootstrap(
        self,
        context: ActionExecutionContext,
    ) -> dict[str, Any]:
        if context.project_id is None or context.actor_id is None:
            raise ValueError("Project Brain bootstrap requires project and actor")
        raw_snapshot_id = context.payload.get("snapshot_id")
        snapshot_id = (
            UUID(str(raw_snapshot_id))
            if raw_snapshot_id
            else uuid5(_INTERNAL_NAMESPACE, f"{context.action_id}\0brain")
        )
        row = await self.project_brain_store.bootstrap(
            snapshot_id=snapshot_id,
            workspace_id=context.workspace_id,
            project_id=context.project_id,
            auth_user_id=str(context.actor_id),
            trace_id=context.trace_id,
        )
        return {
            "snapshot_id": str(row["id"]),
            "project_id": str(context.project_id),
            "external_research": False,
        }

    async def task_create(
        self,
        context: ActionExecutionContext,
    ) -> dict[str, Any]:
        if context.actor_id is None:
            raise ValueError("Task creation requires an actor")
        raw_task_id = context.payload.get("task_id")
        task_id = (
            UUID(str(raw_task_id))
            if raw_task_id
            else uuid5(_INTERNAL_NAMESPACE, f"{context.action_id}\0task")
        )
        title = str(context.payload.get("title", "")).strip()
        if not 1 <= len(title) <= 200:
            raise ValueError("Task title is invalid")
        params = context.payload.get("params", {})
        if not isinstance(params, dict):
            raise ValueError("Task params must be an object")
        row = await self.domain_store.create_task(
            task_id=task_id,
            workspace_id=context.workspace_id,
            project_id=context.project_id,
            auth_user_id=str(context.actor_id),
            task_type=str(context.payload.get("task_type", "internal_task")),
            title=title,
            description=context.payload.get("description"),
            plan=context.payload.get("plan"),
            params=params,
            trace_id=context.trace_id,
        )
        return {
            "task_id": str(row["id"]),
            "status": row.get("status", "pending"),
        }

    async def report_preview(
        self,
        context: ActionExecutionContext,
    ) -> dict[str, Any]:
        report_type = str(context.payload.get("report_type", "on_demand"))
        if report_type not in {"daily", "weekly", "on_demand"}:
            raise ValueError("Report preview type is invalid")
        return {
            "report_type": report_type,
            "project_id": (
                str(context.project_id) if context.project_id else None
            ),
            "preview_only": True,
            "external_delivery": False,
        }

    async def project_pause(
        self,
        context: ActionExecutionContext,
    ) -> dict[str, Any]:
        if context.project_id is None:
            raise ValueError("Project pause requires a project")
        return await self.control_store.set_project_status_from_action(
            action_id=context.action_id,
            target_status="paused",
            trace_id=context.trace_id,
        )

    async def project_resume(
        self,
        context: ActionExecutionContext,
    ) -> dict[str, Any]:
        if context.project_id is None:
            raise ValueError("Project resume requires a project")
        return await self.control_store.set_project_status_from_action(
            action_id=context.action_id,
            target_status="active",
            trace_id=context.trace_id,
        )

    def registry(self) -> Mapping[str, ActionHandler]:
        return {
            "runbook.checklist": self.checklist,
            "project.propose": self.project_propose,
            "project.create": self.project_create,
            "policy.propose": self.policy_propose,
            "policy.activate": self.policy_activate,
            "project_brain.bootstrap": self.project_brain_bootstrap,
            "task.create": self.task_create,
            "report.preview": self.report_preview,
            "project.pause": self.project_pause,
            "project.resume": self.project_resume,
        }
