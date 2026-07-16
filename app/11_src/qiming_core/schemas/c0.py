"""C0 response schema for Qiming Agent Core."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


RelationshipStage = Literal["A", "B", "C"]
SafetyLevel = Literal["green", "yellow", "red"]
ResponseMode = Literal["final", "tool_then_final"]


class ToolCall(BaseModel):
    model_config = ConfigDict(extra="ignore")

    tool_name: str
    blocking: bool = False
    ui_status: str = ""
    reason: str = ""
    args: dict[str, Any] = Field(default_factory=dict)


class StateUpdate(BaseModel):
    model_config = ConfigDict(extra="ignore")

    relationship_stage_judge: RelationshipStage = "A"
    did_self_disclosure: bool = False
    memory_worth_saving: bool = False
    safety_level: SafetyLevel = "green"
    risk_flags: list[str] = Field(default_factory=list)

    @field_validator("relationship_stage_judge", mode="before")
    @classmethod
    def normalize_stage(cls, value: Any) -> str:
        if isinstance(value, str) and value.upper() in {"A", "B", "C"}:
            return value.upper()
        return "A"

    @field_validator("safety_level", mode="before")
    @classmethod
    def normalize_safety(cls, value: Any) -> str:
        if isinstance(value, str) and value.lower() in {"green", "yellow", "red"}:
            return value.lower()
        return "green"


class PromptPatchRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    requested: bool = False
    reason: str = ""
    target_module: str = ""
    patch_summary: str = ""
    expected_benefit: str = ""
    risk_note: str = ""


class C0Response(BaseModel):
    model_config = ConfigDict(extra="ignore")

    schema_version: str = "qiming.c0.v1"
    final_reply_ready: bool = True
    response_mode: ResponseMode = "final"
    ui_status: str = ""
    reply: str = ""
    segments: list[str] = Field(default_factory=list)
    state_update: StateUpdate = Field(default_factory=StateUpdate)
    tool_calls: list[ToolCall] = Field(default_factory=list)
    prompt_patch_request: PromptPatchRequest = Field(default_factory=PromptPatchRequest)

    @field_validator("schema_version", mode="before")
    @classmethod
    def normalize_schema_version(cls, value: Any) -> str:
        return "qiming.c0.v1" if not isinstance(value, str) or not value.strip() else value.strip()

    @field_validator("segments", mode="before")
    @classmethod
    def normalize_segments(cls, value: Any) -> list[str]:
        if isinstance(value, list):
            return [str(item).strip() for item in value if str(item).strip()]
        if isinstance(value, str) and value.strip():
            return [value.strip()]
        return []

    def ensure_segments(self) -> "C0Response":
        if not self.segments and self.reply.strip():
            self.segments = [self.reply.strip()]
        return self


def fallback_c0(
    reply: str | None = None,
    last_relationship_stage: str = "A",
    parse_error: str | None = None,
) -> C0Response:
    stage = last_relationship_stage if last_relationship_stage in {"A", "B", "C"} else "A"
    fallback_reply = reply or "我刚才组织语言的时候有点卡住了，但我还在。你可以再发我一句，我会接着听。"
    risk_flags = ["json_parse_failed"] if parse_error else []
    return C0Response(
        reply=fallback_reply,
        segments=[fallback_reply],
        state_update=StateUpdate(
            relationship_stage_judge=stage,
            did_self_disclosure=False,
            memory_worth_saving=False,
            safety_level="green",
            risk_flags=risk_flags,
        ),
    )
