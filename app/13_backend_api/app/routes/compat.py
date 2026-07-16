"""Compatibility routes for the original smile-chat Vue frontend.

These endpoints keep old UI features from crashing while Qiming Agent Core
focuses on the new chat loop. Most experiment-era features intentionally return
empty, harmless states in the MVP.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field

from app.dependencies import get_chat_service, get_current_user
from qiming_core.chat.service import ChatService
from qiming_core.schemas.auth import CurrentUser


router = APIRouter(prefix="/api", tags=["compat"])


class LegacyMessage(BaseModel):
    role: str = "user"
    content: str = ""
    image: str | None = None


class LegacyContextChatRequest(BaseModel):
    messages: list[LegacyMessage] = Field(default_factory=list)
    conversation_id: str | None = None


class LegacySimpleChatRequest(BaseModel):
    content: str = ""
    conversation_id: str | None = None


def _last_user_message(messages: list[LegacyMessage]) -> tuple[str, str | None]:
    for message in reversed(messages):
        if message.role == "user":
            content = message.content.strip()
            if content or message.image:
                return content, message.image
    return "", None


@router.get("/auth/invite_code_status")
async def invite_code_status() -> dict[str, bool]:
    return {"invite_code_enabled": False}


@router.get("/user/profile")
async def user_profile(current_user: CurrentUser = Depends(get_current_user)) -> dict[str, Any]:
    return {
        "id": current_user.user_id,
        "user_id": current_user.user_id,
        "username": current_user.username,
        "avatar": None,
    }


@router.post("/user/avatar")
async def upload_avatar(
    request: Request,
    current_user: CurrentUser = Depends(get_current_user),
) -> dict[str, Any]:
    await request.body()
    return {
        "ok": True,
        "user_id": current_user.user_id,
        "avatar": None,
        "note": "Avatar upload is accepted as a no-op in the Agent Core MVP.",
    }


@router.post("/chat/send_with_context")
async def legacy_send_with_context(
    req: LegacyContextChatRequest,
    current_user: CurrentUser = Depends(get_current_user),
    chat_service: ChatService = Depends(get_chat_service),
) -> Any:
    message, image = _last_user_message(req.messages)
    return await chat_service.send_message(
        user_id=current_user.user_id,
        username=current_user.username,
        message=message or ("我发来了一张图片，请结合图片内容回应。" if image else "我在。"),
        image=image,
        conversation_id=req.conversation_id,
    )


@router.post("/chat/send")
async def legacy_send(
    req: LegacySimpleChatRequest,
    current_user: CurrentUser = Depends(get_current_user),
    chat_service: ChatService = Depends(get_chat_service),
) -> Any:
    return await chat_service.send_message(
        user_id=current_user.user_id,
        username=current_user.username,
        message=req.content or "我在。",
        conversation_id=req.conversation_id,
    )


@router.get("/chat/history")
async def legacy_history(
    limit: int = Query(default=100, ge=1, le=500),
    conversation_id: str | None = None,
    current_user: CurrentUser = Depends(get_current_user),
    chat_service: ChatService = Depends(get_chat_service),
) -> dict[str, Any]:
    store = chat_service.conversation_store
    paths = store.list_conversation_paths(current_user.user_id)
    available_conversation_ids = {path.stem for path in paths}
    selected_conversation_id = (
        conversation_id
        if conversation_id in available_conversation_ids
        else (paths[-1].stem if paths else None)
    )

    rows: list[dict[str, Any]] = []
    if selected_conversation_id:
        rows = store.read_messages(current_user.user_id, selected_conversation_id)[-limit:]

    history = []
    for row in rows:
        if row.get("role") not in {"user", "assistant"} or not row.get("content"):
            continue
        metadata = row.get("metadata", {})
        raw_c0 = metadata.get("raw_c0", {}) if isinstance(metadata, dict) else {}
        history.append(
            {
                "id": row.get("message_id"),
                "role": row.get("role"),
                "content": row.get("content", ""),
                "timestamp": row.get("created_at"),
                "image": metadata.get("image") if isinstance(metadata, dict) else None,
                "conversation_id": row.get("conversation_id"),
                "segments": metadata.get("segments", []) if isinstance(metadata, dict) else [],
                "ui_status": raw_c0.get("ui_status", "") if isinstance(raw_c0, dict) else "",
                "tool_statuses": metadata.get("tool_statuses", []) if isinstance(metadata, dict) else [],
                "state_update": metadata.get("state_update", {}) if isinstance(metadata, dict) else {},
            }
        )
    return {"history": history, "conversation_id": selected_conversation_id}


@router.post("/prompts/evaluate")
async def prompt_evaluate() -> dict[str, Any]:
    return {"server_msg_count": 0, "prompts_to_show": []}


@router.post("/prompts/{group_id}/shown")
async def prompt_shown(group_id: str) -> dict[str, Any]:
    return {"ok": True, "group_id": group_id}


@router.post("/prompts/{group_id}/answer")
async def prompt_answer(group_id: str) -> dict[str, Any]:
    return {"ok": True, "group_id": group_id}


@router.post("/prompts/{group_id}/skip")
async def prompt_skip(group_id: str) -> dict[str, Any]:
    return {"ok": True}


@router.post("/prompts/reset-counter")
async def prompt_reset_counter() -> dict[str, bool]:
    return {"ok": True}


@router.get("/checkin/status")
async def checkin_status() -> dict[str, Any]:
    return {"can_checkin": False, "questions": []}


@router.post("/checkin/submit")
async def checkin_submit() -> dict[str, bool]:
    return {"ok": True}


@router.get("/checkin/weekend_survey_check")
async def weekend_survey_check() -> dict[str, Any]:
    return {"should_popup": False, "notice_id": None}


@router.get("/checkin/questions")
async def checkin_questions() -> dict[str, Any]:
    return {"questions": []}


@router.get("/notices/pending")
async def pending_notices() -> dict[str, Any]:
    return {"notices": []}


@router.get("/notices/inbox")
async def notice_inbox() -> dict[str, Any]:
    return {"notices": []}


@router.post("/notices/{notice_id}/shown")
async def notice_shown(notice_id: str) -> dict[str, Any]:
    return {"ok": True, "notice_id": notice_id}


@router.post("/notices/{notice_id}/read")
async def notice_read(notice_id: str) -> dict[str, Any]:
    return {"ok": True, "notice_id": notice_id}


@router.get("/config/context")
async def get_context_config() -> dict[str, Any]:
    return {"context_window": 20, "managed_by": "qiming-agent-core"}


@router.post("/config/context")
async def update_context_config(request: Request) -> dict[str, Any]:
    return {"ok": True, "received": await request.json()}


@router.get("/config/api")
async def get_api_config() -> dict[str, Any]:
    return {"provider": "openrouter", "model": "google/gemini-3-flash-preview"}


@router.put("/config/api")
async def update_api_config(request: Request) -> dict[str, Any]:
    return {"ok": True, "received": await request.json()}
