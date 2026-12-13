"""AI 照护副驾驶（Care Copilot）REST 接口。"""
from __future__ import annotations

from fastapi import APIRouter, Query

from app.ai.copilot import chat_with_copilot, generate_draft, list_copilot_history
from app.api.deps import CurrentUser, DbDep, ensure_elder_access
from app.schemas.api import (
    CopilotChatRequest,
    CopilotChatResponse,
    CopilotDraftRequest,
    CopilotDraftResponse,
    CopilotHistoryResponse,
)

router = APIRouter(tags=["copilot"])


@router.get("/elders/{elder_id}/copilot/history", response_model=CopilotHistoryResponse)
async def copilot_history(
    elder_id: str,
    user: CurrentUser,
    db: DbDep,
    incident_id: str | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=50),
) -> CopilotHistoryResponse:
    ensure_elder_access(user, elder_id)
    items = await list_copilot_history(db, elder_id, user, incident_id=incident_id, limit=limit)
    return CopilotHistoryResponse(elder_id=elder_id, incident_id=incident_id, items=items)


@router.post("/elders/{elder_id}/copilot/chat", response_model=CopilotChatResponse)
async def copilot_chat(
    elder_id: str,
    body: CopilotChatRequest,
    user: CurrentUser,
    db: DbDep,
) -> CopilotChatResponse:
    ensure_elder_access(user, elder_id)
    return await chat_with_copilot(
        db, elder_id, user, body.question, incident_id=body.incident_id
    )


@router.post("/elders/{elder_id}/copilot/draft", response_model=CopilotDraftResponse)
async def copilot_draft(
    elder_id: str,
    body: CopilotDraftRequest,
    user: CurrentUser,
    db: DbDep,
) -> CopilotDraftResponse:
    ensure_elder_access(user, elder_id)
    return await generate_draft(
        db, elder_id, user, body.draft_type, incident_id=body.incident_id
    )
