"""Production `control_surface_resolver` -- real role/scope, real engine.

`ubt_os/api/routers/control_surfaces.py` has always been correct and tested
against `ControlSurfaceEngine`; what was missing was a caller that resolves
the caller's *real* workspace role and project membership from Supabase
(`DomainStore`) instead of a test harness's fixed values, and a durable
store instead of an in-memory one. This class is that caller. See
`ubt_os/core/control_surface_supabase_store.py` for the durable store and
`ubt_os/core/control_surfaces_core.py` for the engine itself -- neither
changes to support this; this is the missing runtime adapter, not a new
Core concept.

`fleet`/`pipeline`/`calendar`/`profit_center` are deliberately not
implemented here. Those five surfaces already have dedicated, wired
read models elsewhere (`routers/publication.py` account fleet, PR #166;
`routers/media.py`/`publication_calendar.py`; `routers/profit_center.py`) --
duplicating them onto the legacy unified engine would be two sources of
truth for the same data. Only `project` (decisions), `reports`,
`thread`/`post_thread_message` (Strategy Lab + Project Thread) and `mutate`
(the decision itself) have no newer replacement, so only those five are
wired. The router already fails closed per-method (`hasattr(resolver, ...)`),
so this is a supported, honest partial implementation, not a workaround.
"""
from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from ubt_os.api.control_surface_contracts import (
    ControlSurfaceMutationRequest,
    ControlSurfaceMutationResponse,
    ControlSurfaceProjectionResponse,
    ControlSurfaceReportsResponse,
    ControlSurfaceThreadMessageRequest,
    ControlSurfaceThreadResponse,
    ProjectedAction,
    ProjectedMessage,
    ProjectedReport,
)
from ubt_os.api.errors import ApiProblem
from ubt_os.core.control_surfaces_core import (
    ControlSurfaceEngine,
    Identity,
    Role,
    Surface,
    ThreadKind,
    WorkspaceContext,
)


def _run(fn: Any, /, **kwargs: Any) -> Any:
    """`asyncio.to_thread` wrapper -- imported lazily so this module stays
    importable without an event loop (tests construct the resolver directly).
    """
    import asyncio

    return asyncio.to_thread(fn, **kwargs)


class ProductionControlSurfaceResolver:
    """Real domain_store role/scope resolution in front of `ControlSurfaceEngine`.

    Every public method is `async def` -- matching what
    `routers/control_surfaces.py` awaits -- and runs the (synchronous)
    engine call inside a worker thread so the durable store's blocking HTTP
    calls never occupy the event loop.
    """

    def __init__(self, engine: ControlSurfaceEngine, domain_store: Any) -> None:
        self._engine = engine
        self._domain_store = domain_store

    async def _identity(
        self, *, workspace_id: str, auth_user_id: str, trace_id: str, project_ids: frozenset[str]
    ) -> Identity | None:
        """`None` means the caller could not be authorized; never guessed."""
        try:
            role = await self._domain_store.require_workspace_role(
                workspace_id=UUID(workspace_id), auth_user_id=auth_user_id, trace_id=trace_id, write=False
            )
        except ApiProblem as exc:
            if exc.status_code == 403:
                return None
            raise
        return Identity.server_principal(auth_user_id, Role(role), project_ids)

    async def _project_scope(self, *, workspace_id: str, project_id: str, trace_id: str) -> bool:
        try:
            await self._domain_store.require_project_scope(
                workspace_id=UUID(workspace_id), project_id=UUID(project_id), trace_id=trace_id
            )
        except ApiProblem as exc:
            if exc.status_code == 404:
                return False
            raise
        return True

    async def project(
        self, *, workspace_id: str, project_id: str, auth_user: Any, trace_id: str
    ) -> ControlSurfaceProjectionResponse:
        in_scope = await self._project_scope(workspace_id=workspace_id, project_id=project_id, trace_id=trace_id)
        if not in_scope:
            return ControlSurfaceProjectionResponse(
                authorized=False, trace_id=trace_id, workspace_id=workspace_id, project_id=project_id,
                error_code="project_scope_not_found", error_message="project is not in the requested workspace",
            )
        identity = await self._identity(
            workspace_id=workspace_id, auth_user_id=auth_user.id, trace_id=trace_id,
            project_ids=frozenset({project_id}),
        )
        if identity is None:
            return ControlSurfaceProjectionResponse(
                authorized=False, trace_id=trace_id, workspace_id=workspace_id, project_id=project_id,
                error_code="not_authorized", error_message="identity may not read this workspace",
            )
        context = WorkspaceContext(workspace_id, project_id, None, 1)
        view = await _run(self._engine.projection, identity=identity, context=context)
        return ControlSurfaceProjectionResponse(
            authorized=view.authorized,
            trace_id=trace_id,
            workspace_id=workspace_id,
            project_id=project_id,
            paused=view.paused,
            state_is_durable=view.state_is_durable,
            awaiting_decision=tuple(
                ProjectedAction(
                    action_id=action.action_id, action_type=action.action_type, state=str(action.state),
                    risk=action.risk, approval_required=action.approval_required,
                    revision_note=action.revision_note or None, supersedes=action.supersedes,
                )
                for action in view.awaiting_decision
            ),
            settled=tuple(
                ProjectedAction(
                    action_id=action.action_id, action_type=action.action_type, state=str(action.state),
                    risk=action.risk, approval_required=action.approval_required,
                )
                for action in view.settled
            ),
            permissions=view.permissions,
            error_code=view.error.code if view.error else None,
            error_message=view.error.message if view.error else None,
        )

    async def reports(
        self, *, workspace_id: str, project_id: str, auth_user: Any, trace_id: str
    ) -> ControlSurfaceReportsResponse:
        in_scope = await self._project_scope(workspace_id=workspace_id, project_id=project_id, trace_id=trace_id)
        if not in_scope:
            return ControlSurfaceReportsResponse(
                authorized=False, trace_id=trace_id, workspace_id=workspace_id, project_id=project_id,
                error_code="project_scope_not_found", error_message="project is not in the requested workspace",
            )
        identity = await self._identity(
            workspace_id=workspace_id, auth_user_id=auth_user.id, trace_id=trace_id,
            project_ids=frozenset({project_id}),
        )
        if identity is None:
            return ControlSurfaceReportsResponse(
                authorized=False, trace_id=trace_id, workspace_id=workspace_id, project_id=project_id,
                error_code="not_authorized", error_message="identity may not read this workspace",
            )
        context = WorkspaceContext(workspace_id, project_id, None, 1)
        view = await _run(self._engine.rendered_reports, identity=identity, context=context)
        return ControlSurfaceReportsResponse(
            authorized=view.authorized,
            trace_id=trace_id,
            workspace_id=workspace_id,
            project_id=project_id,
            items=tuple(
                ProjectedReport(
                    report_id=pair.report_id, period=str(pair.concise.period), framing=str(pair.concise.framing),
                    headline=pair.concise.headline, lines=pair.concise.lines,
                    explained_lines=pair.explained.lines, uncertainty=pair.concise.uncertainty,
                )
                for pair in view.items
            ),
            error_code=view.error.code if view.error else None,
            error_message=view.error.message if view.error else None,
        )

    async def thread(
        self, *, workspace_id: str, kind: str, project_id: str | None, auth_user: Any, trace_id: str
    ) -> ControlSurfaceThreadResponse:
        try:
            thread_kind = ThreadKind(kind)
        except ValueError:
            return ControlSurfaceThreadResponse(
                authorized=False, trace_id=trace_id, workspace_id=workspace_id, kind=kind, project_id=project_id,
                error_code="invalid_kind", error_message="unrecognized thread kind",
            )
        project_ids: frozenset[str] = frozenset()
        if thread_kind is ThreadKind.PROJECT_THREAD and project_id:
            in_scope = await self._project_scope(workspace_id=workspace_id, project_id=project_id, trace_id=trace_id)
            if not in_scope:
                return ControlSurfaceThreadResponse(
                    authorized=False, trace_id=trace_id, workspace_id=workspace_id, kind=kind, project_id=project_id,
                    error_code="project_scope_not_found", error_message="project is not in the requested workspace",
                )
            project_ids = frozenset({project_id})
        identity = await self._identity(
            workspace_id=workspace_id, auth_user_id=auth_user.id, trace_id=trace_id, project_ids=project_ids
        )
        if identity is None:
            return ControlSurfaceThreadResponse(
                authorized=False, trace_id=trace_id, workspace_id=workspace_id, kind=kind, project_id=project_id,
                error_code="not_authorized", error_message="identity may not read this workspace",
            )
        view = await _run(
            self._engine.thread_messages_view,
            identity=identity, kind=thread_kind, workspace_id=workspace_id, project_id=project_id,
        )
        return ControlSurfaceThreadResponse(
            authorized=view.authorized,
            trace_id=trace_id,
            workspace_id=workspace_id,
            kind=kind,
            project_id=project_id,
            messages=tuple(
                ProjectedMessage(sequence=m.sequence, author=m.author, text=m.text, occurred_at=m.occurred_at.isoformat())
                for m in view.messages
            ),
            error_code=view.error.code if view.error else None,
            error_message=view.error.message if view.error else None,
        )

    async def post_thread_message(
        self, *, body: ControlSurfaceThreadMessageRequest, auth_user: Any, trace_id: str
    ) -> ControlSurfaceThreadResponse:
        try:
            thread_kind = ThreadKind(body.kind)
        except ValueError:
            return ControlSurfaceThreadResponse(
                authorized=False, trace_id=trace_id, workspace_id=body.workspace_id, kind=body.kind,
                project_id=body.project_id, error_code="invalid_kind", error_message="unrecognized thread kind",
            )
        project_ids: frozenset[str] = frozenset()
        if thread_kind is ThreadKind.PROJECT_THREAD and body.project_id:
            in_scope = await self._project_scope(
                workspace_id=body.workspace_id, project_id=body.project_id, trace_id=trace_id
            )
            if not in_scope:
                return ControlSurfaceThreadResponse(
                    authorized=False, trace_id=trace_id, workspace_id=body.workspace_id, kind=body.kind,
                    project_id=body.project_id, error_code="project_scope_not_found",
                    error_message="project is not in the requested workspace",
                )
            project_ids = frozenset({body.project_id})
        identity = await self._identity(
            workspace_id=body.workspace_id, auth_user_id=auth_user.id, trace_id=trace_id, project_ids=project_ids
        )
        if identity is None:
            return ControlSurfaceThreadResponse(
                authorized=False, trace_id=trace_id, workspace_id=body.workspace_id, kind=body.kind,
                project_id=body.project_id, error_code="not_authorized",
                error_message="identity may not read this workspace",
            )
        view = await _run(
            self._engine.post_thread_message,
            identity=identity, kind=thread_kind, workspace_id=body.workspace_id, text=body.text,
            request_id=body.idempotency_key, occurred_at=datetime.now(UTC), project_id=body.project_id,
        )
        return ControlSurfaceThreadResponse(
            authorized=view.authorized,
            trace_id=trace_id,
            workspace_id=body.workspace_id,
            kind=body.kind,
            project_id=body.project_id,
            messages=tuple(
                ProjectedMessage(sequence=m.sequence, author=m.author, text=m.text, occurred_at=m.occurred_at.isoformat())
                for m in view.messages
            ),
            error_code=view.error.code if view.error else None,
            error_message=view.error.message if view.error else None,
        )

    async def mutate(
        self, *, body: ControlSurfaceMutationRequest, auth_user: Any, trace_id: str
    ) -> ControlSurfaceMutationResponse:
        in_scope = await self._project_scope(
            workspace_id=body.workspace_id, project_id=body.project_id, trace_id=trace_id
        )
        if not in_scope:
            return ControlSurfaceMutationResponse(
                state="rejected", trace_id=trace_id, idempotent=False,
                error_code="project_scope_not_found", error_message="project is not in the requested workspace",
            )
        identity = await self._identity(
            workspace_id=body.workspace_id, auth_user_id=auth_user.id, trace_id=trace_id,
            project_ids=frozenset({body.project_id}),
        )
        if identity is None:
            return ControlSurfaceMutationResponse(
                state="rejected", trace_id=trace_id, idempotent=False,
                error_code="not_authorized", error_message="identity may not act in this workspace",
            )
        context = WorkspaceContext(body.workspace_id, body.project_id, None, 1)
        result = await _run(
            self._engine.mutate, request=body, surface=Surface.BROWSER, identity=identity, context=context
        )
        return ControlSurfaceMutationResponse(
            state=str(result.lifecycle),
            trace_id=trace_id,
            idempotent=False,
            error_code=result.error.code if result.error else None,
            error_message=result.error.message if result.error else None,
        )
