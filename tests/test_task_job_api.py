"""Phase 2 server task and durable job HTTP contracts."""
from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any
from uuid import UUID

from fastapi.testclient import TestClient

from ubt_os.api.app import create_app
from ubt_os.api.errors import ApiProblem
from ubt_os.api.settings import GatewaySettings
from ubt_os.services.security_audit import SecurityAuditEvent
from ubt_os.services.supabase_auth import AuthenticatedUser

TRUSTED_ORIGIN = "https://app.example.com"
USER_ID = "8b58fd08-4b75-46b9-965d-c61c4c4dce8a"
WORKSPACE_ID = UUID("11111111-1111-4111-8111-111111111111")
NOW = "2026-07-26T09:00:00Z"


def _settings() -> GatewaySettings:
    return GatewaySettings.from_env(
        {
            "SECURITY_STRICT_AUTH": "true",
            "NEW_API_ENABLED": "true",
            "DASHBOARD_BFF_ENABLED": "true",
            "DOMAIN_V2": "true",
            "CORS_ALLOW_ORIGINS": TRUSTED_ORIGIN,
            "SUPABASE_URL": "https://project.supabase.co",
            "SUPABASE_PUBLISHABLE_KEY": "sb_publishable_test",
            "SUPABASE_SERVICE_KEY": "service-role-test",
            "DASHBOARD_ALLOWED_USER_IDS": USER_ID,
            "AGENTS_API_TOKEN": "gateway-token",
            "SESSION_COOKIE_SECURE": "true",
        }
    )


class FakeDashboardAuth:
    async def get_user(self, _access_token: str) -> AuthenticatedUser:
        return AuthenticatedUser(id=USER_ID, email="owner@example.com")


class FakeIdempotencyStore:
    def __init__(self) -> None:
        self.results: dict[
            tuple[str, str],
            tuple[dict[str, Any], dict[str, Any]],
        ] = {}

    async def execute(
        self,
        *,
        route: str,
        key: str,
        payload: dict[str, Any],
        operation: Callable[[], Awaitable[dict[str, Any]]],
    ) -> dict[str, Any]:
        cache_key = (route, key)
        if cache_key in self.results:
            original, result = self.results[cache_key]
            if original != payload:
                raise ApiProblem(
                    409,
                    "idempotency_conflict",
                    "Idempotency-Key was already used with a different request",
                )
            return result
        result = await operation()
        self.results[cache_key] = (payload, result)
        return result


class FakeAuditWriter:
    def __init__(self) -> None:
        self.events: list[SecurityAuditEvent] = []

    async def record(self, event: SecurityAuditEvent) -> None:
        self.events.append(event)


class FakeTaskDomainStore:
    def __init__(self, *, role: str = "owner", allowed: bool = True) -> None:
        self.role = role
        self.allowed = allowed
        self.tasks: dict[str, dict[str, Any]] = {}
        self.jobs: dict[str, dict[str, Any]] = {}
        self.create_calls = 0

    async def require_workspace_role(self, **kwargs: Any) -> str:
        if not self.allowed:
            raise ApiProblem(
                403,
                "workspace_access_denied",
                "Workspace access is not allowed",
            )
        if kwargs["write"] and self.role == "viewer":
            raise ApiProblem(
                403,
                "workspace_write_denied",
                "Workspace write access is not allowed",
            )
        return self.role

    async def list_workspaces(self, **_kwargs: Any) -> list[dict[str, Any]]:
        return [
            {
                "id": str(WORKSPACE_ID),
                "slug": "travel-lab",
                "name": "Travel Lab",
                "status": "active",
                "role_key": self.role,
                "created_at": NOW,
            }
        ]

    async def create_task(self, **kwargs: Any) -> dict[str, Any]:
        self.create_calls += 1
        row = {
            "id": str(kwargs["task_id"]),
            "workspace_id": str(kwargs["workspace_id"]),
            "project_id": (
                str(kwargs["project_id"]) if kwargs["project_id"] else None
            ),
            "task_type": kwargs["task_type"],
            "title": kwargs["title"],
            "description": kwargs["description"],
            "plan": kwargs["plan"],
            "params": kwargs["params"],
            "status": "pending",
            "progress_step": 0,
            "error_summary": None,
            "created_by_auth_user_id": kwargs["auth_user_id"],
            "version": 1,
            "archived_at": None,
            "created_at": NOW,
            "updated_at": NOW,
            "completed_at": None,
        }
        self.tasks[row["id"]] = row
        return row

    async def list_tasks(self, **_kwargs: Any) -> list[dict[str, Any]]:
        return list(self.tasks.values())

    async def approve_task(self, **kwargs: Any) -> dict[str, Any]:
        task = self.tasks[str(kwargs["task_id"])]
        task.update(status="queued", version=task["version"] + 1)
        job_id = str(kwargs["job_id"])
        self.jobs[job_id] = {
            "id": job_id,
            "workspace_id": str(kwargs["workspace_id"]),
            "project_id": task["project_id"],
            "task_id": task["id"],
            "job_type": kwargs["job_type"],
            "handler_version": 1,
            "status": "queued",
            "priority": 50,
            "attempts_count": 0,
            "max_attempts": 5,
            "available_at": NOW,
            "leased_until": None,
            "run_deadline_at": None,
            "last_error_code": None,
            "last_error_summary": None,
            "created_at": NOW,
            "updated_at": NOW,
            "completed_at": None,
            "cancelled_at": None,
        }
        return {
            "task_id": task["id"],
            "job_id": job_id,
            "task_version": task["version"],
            "task_status": "queued",
            "job_status": "queued",
        }

    async def transition_task(self, **kwargs: Any) -> dict[str, Any]:
        task = self.tasks[str(kwargs["task_id"])]
        task.update(
            status=kwargs["target_status"],
            version=task["version"] + 1,
        )
        return task

    async def archive_task(self, **kwargs: Any) -> dict[str, Any]:
        task = self.tasks[str(kwargs["task_id"])]
        task.update(archived_at=NOW, version=task["version"] + 1)
        return task

    async def list_jobs(self, **_kwargs: Any) -> list[dict[str, Any]]:
        return list(self.jobs.values())


def _client(
    domain: FakeTaskDomainStore,
) -> tuple[TestClient, FakeAuditWriter]:
    audit = FakeAuditWriter()
    app = create_app(
        _settings(),
        dashboard_auth=FakeDashboardAuth(),  # type: ignore[arg-type]
        idempotency_store=FakeIdempotencyStore(),
        security_audit_writer=audit,
        domain_store=domain,  # type: ignore[arg-type]
    )
    return TestClient(app, base_url=TRUSTED_ORIGIN), audit


def _authenticate(client: TestClient) -> None:
    client.cookies.set(
        "ubt_access",
        "access-token",
        domain="app.example.com",
        path="/",
    )


def _headers(key: str) -> dict[str, str]:
    return {
        "Origin": TRUSTED_ORIGIN,
        "Idempotency-Key": key,
        "X-Request-Id": "trace-task-1",
    }


def test_task_is_persisted_approved_and_exposed_with_durable_job():
    domain = FakeTaskDomainStore()
    client, audit = _client(domain)
    with client:
        _authenticate(client)
        workspaces = client.get("/api/v1/workspaces")
        created = client.post(
            f"/api/v1/workspaces/{WORKSPACE_ID}/tasks",
            headers=_headers("task-create-1"),
            json={
                "task_type": "content_pipeline",
                "title": "Create five travel videos",
                "description": "Use the approved white-pilot brief",
                "params": {
                    "vertical": "tourism",
                    "geo": "RU",
                    "format": "shorts",
                },
            },
        )
        replay = client.post(
            f"/api/v1/workspaces/{WORKSPACE_ID}/tasks",
            headers=_headers("task-create-1"),
            json={
                "task_type": "content_pipeline",
                "title": "Create five travel videos",
                "description": "Use the approved white-pilot brief",
                "params": {
                    "vertical": "tourism",
                    "geo": "RU",
                    "format": "shorts",
                },
            },
        )
        task_id = created.json()["id"]
        listed = client.get(
            f"/api/v1/workspaces/{WORKSPACE_ID}/tasks?limit=10"
        )
        approved = client.post(
            f"/api/v1/workspaces/{WORKSPACE_ID}/tasks/{task_id}/approve",
            headers=_headers("task-approve-1"),
            json={"expected_version": 1},
        )
        jobs = client.get(
            f"/api/v1/workspaces/{WORKSPACE_ID}/jobs?limit=10"
        )

    assert workspaces.status_code == 200
    assert workspaces.json()["items"][0]["role"] == "owner"
    assert created.status_code == 200, created.text
    assert replay.json() == created.json()
    assert domain.create_calls == 1
    assert listed.json()["items"][0]["id"] == task_id
    assert approved.status_code == 200, approved.text
    assert approved.json()["task_status"] == "queued"
    assert approved.json()["job_status"] == "queued"
    assert jobs.status_code == 200
    assert jobs.json()["items"][0]["task_id"] == task_id
    assert jobs.json()["items"][0]["status"] == "queued"
    assert [event.outcome for event in audit.events] == [
        "requested",
        "succeeded",
        "succeeded",
        "requested",
        "succeeded",
    ]


def test_task_routes_enforce_workspace_role_origin_and_cursor():
    viewer, _audit = _client(FakeTaskDomainStore(role="viewer"))
    with viewer:
        _authenticate(viewer)
        denied_write = viewer.post(
            f"/api/v1/workspaces/{WORKSPACE_ID}/tasks",
            headers=_headers("viewer-task-1"),
            json={"title": "Viewer cannot write"},
        )
        invalid_cursor = viewer.get(
            f"/api/v1/workspaces/{WORKSPACE_ID}/tasks?cursor=not-a-cursor"
        )

    outsider, _audit = _client(FakeTaskDomainStore(allowed=False))
    with outsider:
        _authenticate(outsider)
        denied_read = outsider.get(
            f"/api/v1/workspaces/{WORKSPACE_ID}/tasks"
        )

    owner, _audit = _client(FakeTaskDomainStore())
    with owner:
        _authenticate(owner)
        missing_origin = owner.post(
            f"/api/v1/workspaces/{WORKSPACE_ID}/tasks",
            headers={"Idempotency-Key": "task-no-origin-1"},
            json={"title": "No trusted origin"},
        )

    assert denied_write.status_code == 403
    assert denied_write.json()["error"]["code"] == "workspace_write_denied"
    assert invalid_cursor.status_code == 422
    assert invalid_cursor.json()["error"]["code"] == "invalid_cursor"
    assert denied_read.status_code == 403
    assert denied_read.json()["error"]["code"] == "workspace_access_denied"
    assert missing_origin.status_code == 403
    assert missing_origin.json()["error"]["code"] == "untrusted_origin"


def test_task_and_job_routes_are_present_in_protected_openapi():
    domain = FakeTaskDomainStore()
    client, _audit = _client(domain)
    with client:
        paths = client.app.openapi()["paths"]

    assert "/api/v1/workspaces/{workspace_id}/tasks" in paths
    assert (
        "/api/v1/workspaces/{workspace_id}/tasks/{task_id}/approve"
        in paths
    )
    assert "/api/v1/workspaces/{workspace_id}/jobs" in paths
    assert paths["/api/v1/workspaces/{workspace_id}/tasks"]["get"][
        "security"
    ] == [{"DashboardSession": []}]
