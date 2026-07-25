"""Typed compatibility route for the legacy orchestrator."""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Header, Request
from pydantic import ValidationError

from ubt_os.api.contracts import OrchestratorChatRequest, OrchestratorChatResponse
from ubt_os.api.errors import ApiProblem, trace_id_for

router = APIRouter()


@router.post(
    "/orchestrator/chat",
    response_model=OrchestratorChatResponse,
    summary="Chat through the legacy compatibility adapter",
)
async def orchestrator_chat(
    body: OrchestratorChatRequest,
    request: Request,
    idempotency_key: Annotated[
        str,
        Header(
            alias="Idempotency-Key",
            min_length=8,
            max_length=200,
            pattern=r"^[A-Za-z0-9._:-]+$",
        ),
    ],
) -> OrchestratorChatResponse:
    async def execute() -> dict:
        data = await request.app.state.legacy_client.orchestrator_chat(
            body,
            trace_id=trace_id_for(request),
        )
        try:
            validated = OrchestratorChatResponse.model_validate(data)
        except ValidationError:
            raise ApiProblem(
                502,
                "legacy_invalid_response",
                "Legacy orchestrator returned an invalid response",
            ) from None
        return validated.model_dump(mode="json")

    data = await request.app.state.idempotency_store.execute(
        route="/api/v1/orchestrator/chat",
        key=idempotency_key,
        payload=body.model_dump(mode="json", exclude_none=True),
        operation=execute,
    )
    return OrchestratorChatResponse.model_validate(data)
