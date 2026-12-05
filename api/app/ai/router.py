from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field

from app.ai.deps import get_ai_provider
from app.ai.providers import AIProvider
from app.ai.repo import SuggestionRepo
from app.ai.schemas import Channel, Language
from app.ai.service import Status, SuggestionOut, SuggestionService
from app.auth.deps import Principal, require
from app.db import tenant_session

router = APIRouter(prefix="/api/v1", tags=["ai"])
AIUser = Annotated[Principal, Depends(require("ai:use"))]
Writer = Annotated[Principal, Depends(require("contacts:write"))]
Provider = Annotated[AIProvider, Depends(get_ai_provider)]


class FollowupRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    channel: Channel
    language: Language | None = None


class AcceptRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    edited_text: str | None = Field(default=None, max_length=4000)


@router.post("/contacts/{id}/ai/summary", response_model=SuggestionOut, status_code=201)
def summary(id: UUID, principal: AIUser, provider: Provider, request: Request):
    with tenant_session(principal.tenant_id) as session:
        return SuggestionService(
            SuggestionRepo(session, principal.tenant_id), principal
        ).generate(
            id,
            "summary",
            provider,
            request.app.state.settings,
        )


@router.post("/contacts/{id}/ai/score", response_model=SuggestionOut, status_code=201)
def score(id: UUID, principal: AIUser, provider: Provider, request: Request):
    with tenant_session(principal.tenant_id) as session:
        return SuggestionService(
            SuggestionRepo(session, principal.tenant_id), principal
        ).generate(
            id,
            "score",
            provider,
            request.app.state.settings,
        )


@router.post(
    "/contacts/{id}/ai/followup", response_model=SuggestionOut, status_code=201
)
def followup(
    id: UUID,
    data: FollowupRequest,
    principal: AIUser,
    provider: Provider,
    request: Request,
):
    with tenant_session(principal.tenant_id) as session:
        return SuggestionService(
            SuggestionRepo(session, principal.tenant_id), principal
        ).generate(
            id,
            "followup",
            provider,
            request.app.state.settings,
            data.channel,
            data.language,
        )


@router.get("/contacts/{id}/ai/suggestions", response_model=list[SuggestionOut])
def suggestions(id: UUID, principal: AIUser, status: Status | None = None):
    with tenant_session(principal.tenant_id) as session:
        return SuggestionService(
            SuggestionRepo(session, principal.tenant_id), principal
        ).list(id, status)


@router.post("/ai/suggestions/{id}/accept", response_model=SuggestionOut)
def accept(id: UUID, data: AcceptRequest, principal: AIUser, writer: Writer):
    with tenant_session(principal.tenant_id) as session:
        return SuggestionService(
            SuggestionRepo(session, principal.tenant_id), principal
        ).decide(
            id,
            True,
            data.edited_text,
        )


@router.post("/ai/suggestions/{id}/reject", response_model=SuggestionOut)
def reject(id: UUID, principal: AIUser, writer: Writer):
    with tenant_session(principal.tenant_id) as session:
        return SuggestionService(
            SuggestionRepo(session, principal.tenant_id), principal
        ).decide(id, False)
