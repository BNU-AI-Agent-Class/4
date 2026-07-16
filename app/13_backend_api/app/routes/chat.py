"""Chat routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.dependencies import get_chat_service, get_current_user
from qiming_core.chat.service import ChatService
from qiming_core.schemas.auth import CurrentUser
from qiming_core.schemas.chat import ChatRequest, ChatResponse


router = APIRouter(prefix="/api", tags=["chat"])


@router.post("/chat", response_model=ChatResponse)
async def chat(
    req: ChatRequest,
    current_user: CurrentUser = Depends(get_current_user),
    chat_service: ChatService = Depends(get_chat_service),
) -> ChatResponse:
    return await chat_service.send_message(
        user_id=current_user.user_id,
        username=current_user.username,
        message=req.message,
        image=req.image,
        conversation_id=req.conversation_id,
    )
