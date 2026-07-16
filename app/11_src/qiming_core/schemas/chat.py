"""Chat service schemas."""

from __future__ import annotations

from pydantic import BaseModel, Field

from qiming_core.schemas.c0 import StateUpdate
from qiming_core.schemas.tools import ToolStatus


class ChatRequest(BaseModel):
    conversation_id: str | None = None
    message: str = Field(min_length=1)


class ChatResponse(BaseModel):
    conversation_id: str
    message_id: str
    reply: str
    segments: list[str]
    ui_status: str = ""
    state_update: StateUpdate
    tool_statuses: list[ToolStatus] = Field(default_factory=list)
    prompt_chars: int = 0
    context_budget: dict = Field(default_factory=dict)
