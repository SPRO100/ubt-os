"""Pydantic request and response contracts for API v1."""
from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ApiModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ErrorDetail(ApiModel):
    code: str
    message: str
    trace_id: str
    details: list[dict[str, Any]] | None = None


class ErrorResponse(ApiModel):
    error: ErrorDetail


class LiveResponse(ApiModel):
    status: Literal["ok"] = "ok"


class ReadinessResponse(ApiModel):
    status: Literal["ready", "degraded"]
    dependencies: dict[str, Literal["ok", "error"]]
    trace_id: str


class IntegrationMaturityEntry(ApiModel):
    integration: str
    maturity: str
    reason: str | None = None
    may_take_production_traffic: bool = False


class IntegrationMaturityResponse(ApiModel):
    """Declared integration maturity.

    ``declared`` distinguishes an assessed deployment with nothing wrong from
    one where nothing has been assessed at all. Both produce an empty list,
    and only one of them is reassuring.
    """

    declared: bool
    trace_id: str
    items: tuple[IntegrationMaturityEntry, ...] = ()


class CapabilityEntry(ApiModel):
    capability: str
    available: bool
    blocking: tuple[str, ...] = ()
    requires_external: bool = False
    reason: str | None = None


class CapabilityResponse(ApiModel):
    """One snapshot per closed provider-neutral capability.

    ``declared`` mirrors :class:`IntegrationMaturityResponse`'s own honesty
    rule: nothing declared is a different claim than everything declared and
    healthy, and the two must not collapse into the same empty list.
    """

    declared: bool
    trace_id: str
    capabilities: dict[str, CapabilityEntry] = Field(default_factory=dict)


class RolloutFlagsResponse(ApiModel):
    new_api: bool
    dashboard_bff: bool
    rls_enforced: bool
    encrypted_tokens_v2: bool
    tls_hsts: bool
    webhook_signature_v2: bool
    security_audit_v2: bool
    domain_v2: bool
    orchestrator_v3: bool
    project_brain_v4: bool
    content_v3: bool
    publication_v6: bool
    attribution_v7: bool


class ApiInfoResponse(ApiModel):
    service: Literal["ubt-os-api"] = "ubt-os-api"
    api_version: Literal["v1"] = "v1"
    application_version: str
    legacy_compatibility: bool = True
    flags: RolloutFlagsResponse
    trace_id: str


class DashboardLoginRequest(ApiModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=8, max_length=1024)


class DashboardUser(ApiModel):
    id: str = Field(min_length=1, max_length=200)
    email: str = Field(min_length=3, max_length=254)


class ActiveContext(ApiModel):
    """The one unambiguous workspace/project the dashboard may default into.

    Only present when the caller has exactly one active workspace membership
    and that workspace has exactly one active project. A tie or an empty
    result is never guessed at -- see `DashboardSessionResponse.active_context`.
    """

    workspace_id: UUID
    project_id: UUID


class DashboardSessionResponse(ApiModel):
    authenticated: Literal[True] = True
    user: DashboardUser
    expires_in: int | None = Field(default=None, gt=0)
    active_context: ActiveContext | None = None


class DashboardAction(StrEnum):
    """Fixed legacy operations available through the dashboard BFF."""

    AGENTS_RUN = "agents-run"
    ACCOUNTS_PARSE_FILE = "accounts-parse-file"
    ACCOUNTS_DELETE_CASCADE = "accounts-delete-cascade"
    VIDEO_DELETE = "video-delete"
    VIDEO_UNIQUALIZE = "video-uniqualize"
    ORCHESTRATOR_CHAT = "orchestrator-chat"
    RUN_PIPELINE = "run-pipeline"
    RUN_NUTRA = "run-nutra"
    RUN_UBT = "run-ubt"
    TTS = "tts"
    CAPTION = "caption"


class DashboardActionRequest(ApiModel):
    payload: dict[str, Any] = Field(default_factory=dict, max_length=100)


class DashboardActionResponse(ApiModel):
    result: dict[str, Any]


class DashboardEnvironmentResponse(ApiModel):
    configured: dict[str, bool]


class N8nWorkflow(ApiModel):
    id: str = Field(min_length=1, max_length=200)
    name: str = Field(min_length=1, max_length=500)
    active: bool


class N8nWorkflowsResponse(ApiModel):
    workflows: list[N8nWorkflow] = Field(default_factory=list, max_length=500)


class N8nWorkflowOperation(StrEnum):
    ACTIVATE = "activate"
    DEACTIVATE = "deactivate"


class N8nWorkflowMutationResponse(ApiModel):
    status: Literal["ok"] = "ok"


class DashboardCountMetric(StrEnum):
    ACCOUNTS = "accounts"
    VIDEOS = "videos"
    REVENUE_EVENTS = "revenue-events"
    KB_CURRENT = "kb-current"
    STRATEGY_BRIEFS = "strategy-briefs"
    ACCOUNTS_TIKTOK = "accounts-tiktok"
    ACCOUNTS_FACEBOOK = "accounts-facebook"
    ACCOUNTS_INSTAGRAM = "accounts-instagram"
    ACCOUNTS_PINTEREST = "accounts-pinterest"
    VIDEOS_ORIGINAL = "videos-original"


class DashboardRowsView(StrEnum):
    KB_CURRENT_CATALOG = "kb-current-catalog"
    VIDEOS_ORIGINAL_RECENT = "videos-original-recent"
    CONTENT_PLANS_RECENT = "content-plans-recent"
    ACCOUNTS_PROJECT_MAP = "accounts-project-map"
    PROJECT_OPTIONS = "project-options"
    PROJECTS = "projects"
    ACCOUNTS_BY_PROJECT = "accounts-by-project"
    VIDEOS_BY_ACCOUNTS = "videos-by-accounts"
    KB_BY_VERTICAL = "kb-by-vertical"
    KB_RECENT = "kb-recent"
    CHAT_BY_PROJECT = "chat-by-project"
    PLATFORM_ENGAGEMENT = "platform-engagement"
    POST_METRICS_RECENT = "post-metrics-recent"
    REVENUE_NET = "revenue-net"
    ACCOUNTS_RECENT = "accounts-recent"


class DashboardSumMetric(StrEnum):
    REVENUE_NET = "revenue-net"


class DashboardCountResponse(ApiModel):
    count: int = Field(ge=0)


class DashboardRowsResponse(ApiModel):
    rows: list[dict[str, Any]] = Field(default_factory=list, max_length=10_000)


class DashboardSumResponse(ApiModel):
    total: float


DashboardPlatform = Literal[
    "tiktok",
    "youtube",
    "instagram",
    "telegram",
    "facebook",
    "pinterest",
]
DASHBOARD_IDENTIFIER_PATTERN = (
    r'^[^,()"/\\?#\x00-\x1f]*'
    r'[^\s,()"/\\?#]'
    r'[^,()"/\\?#\x00-\x1f]*$'
)


class DashboardAccountInput(ApiModel):
    id: str = Field(
        min_length=1,
        max_length=200,
        pattern=DASHBOARD_IDENTIFIER_PATTERN,
    )
    platform: DashboardPlatform
    status: Literal["new"] = "new"
    proxy: str | None = Field(default=None, max_length=2_000)
    publer_profile_id: str | None = Field(default=None, max_length=500)
    project_id: str | None = Field(
        default=None,
        max_length=200,
        pattern=DASHBOARD_IDENTIFIER_PATTERN,
    )
    account_type: Literal["aged", "new"] | None = None
    geo: str | None = Field(default=None, min_length=2, max_length=8)


class DashboardAccountImportRequest(ApiModel):
    accounts: list[DashboardAccountInput] = Field(
        min_length=1,
        max_length=500,
    )


class DashboardAccountAssignmentRequest(ApiModel):
    account_ids: list[
        Annotated[
            str,
            Field(
                min_length=1,
                max_length=200,
                pattern=DASHBOARD_IDENTIFIER_PATTERN,
            ),
        ]
    ] = Field(min_length=1, max_length=500)
    project_id: str | None = Field(
        default=None,
        max_length=200,
        pattern=DASHBOARD_IDENTIFIER_PATTERN,
    )


class DashboardProjectCreateRequest(ApiModel):
    name: str = Field(min_length=1, max_length=500)
    category: str = Field(
        default="general",
        min_length=1,
        max_length=100,
        pattern=r"^[A-Za-z0-9_-]+$",
    )

    @field_validator("name")
    @classmethod
    def normalize_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Project name must not be blank")
        return value


class DashboardProjectRenameRequest(ApiModel):
    name: str = Field(min_length=1, max_length=500)

    @field_validator("name")
    @classmethod
    def normalize_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Project name must not be blank")
        return value


class DashboardDataMutationResponse(ApiModel):
    status: Literal["ok"] = "ok"
    submitted: int = Field(ge=1, le=500)
    resource_id: str | None = Field(default=None, max_length=200)


class ChatHistoryItem(ApiModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=20_000)


class OrchestratorChatRequest(ApiModel):
    vertical_id: str = Field(min_length=1, max_length=200)
    message: str = Field(min_length=1, max_length=10_000)
    history: list[ChatHistoryItem] = Field(default_factory=list, max_length=20)


class AgentSuggestion(ApiModel):
    agent: str
    description: str


class QuickLink(ApiModel):
    label: str
    url: str


class RunAction(ApiModel):
    vertical: str
    geo: str
    output: str
    count: int = Field(ge=1, le=10)
    path: str


class OrchestratorChatResponse(ApiModel):
    reply: str | None = None
    error: str | None = None
    vertical_id: str | None = None
    agent_suggestions: list[AgentSuggestion] = Field(default_factory=list)
    quick_links: list[QuickLink] = Field(default_factory=list)
    learnings_saved: list[str] = Field(default_factory=list)
    run_action: RunAction | None = None
