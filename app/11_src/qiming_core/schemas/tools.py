"""Tool broker schemas."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


ToolStatusValue = Literal["queued", "completed", "rejected", "failed", "blocking_required", "skipped"]


class ToolStatus(BaseModel):
    tool_name: str
    status: ToolStatusValue
    ui_status: str = ""
    reason: str = ""
    result: dict[str, Any] = Field(default_factory=dict)
