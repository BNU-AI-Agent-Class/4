"""Chat service schemas."""

from __future__ import annotations

import base64
import binascii
import re

from pydantic import BaseModel, Field, field_validator, model_validator

from qiming_core.schemas.c0 import StateUpdate
from qiming_core.schemas.tools import ToolStatus


IMAGE_DATA_URL_RE = re.compile(r"^data:(image/(?:jpeg|png|webp|gif));base64,([A-Za-z0-9+/=\r\n]+)$", re.IGNORECASE)
MAX_IMAGE_BYTES = 2_500_000


def _matches_declared_image_type(mime: str, data: bytes) -> bool:
    if mime == "image/jpeg":
        return data.startswith(b"\xff\xd8\xff")
    if mime == "image/png":
        return data.startswith(b"\x89PNG\r\n\x1a\n")
    if mime == "image/gif":
        return data.startswith((b"GIF87a", b"GIF89a"))
    if mime == "image/webp":
        return len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP"
    return False


class ChatRequest(BaseModel):
    conversation_id: str | None = None
    message: str = Field(default="", max_length=20_000)
    image: str | None = Field(default=None, max_length=3_500_000)

    @field_validator("image")
    @classmethod
    def validate_image(cls, value: str | None) -> str | None:
        if not value:
            return None
        match = IMAGE_DATA_URL_RE.fullmatch(value.strip())
        if not match:
            raise ValueError("图片格式不受支持，请使用 JPEG、PNG、WebP 或 GIF")
        try:
            decoded = base64.b64decode(match.group(2), validate=True)
        except (binascii.Error, ValueError) as exc:
            raise ValueError("图片数据无效") from exc
        if len(decoded) > MAX_IMAGE_BYTES:
            raise ValueError("图片处理后不能超过 2.5MB")
        mime = match.group(1).lower().replace("image/jpg", "image/jpeg")
        if not _matches_declared_image_type(mime, decoded):
            raise ValueError("图片内容与声明格式不一致")
        encoded = base64.b64encode(decoded).decode("ascii")
        return f"data:{mime};base64,{encoded}"

    @model_validator(mode="after")
    def require_content(self) -> "ChatRequest":
        self.message = self.message.strip()
        if not self.message and not self.image:
            raise ValueError("消息或图片至少需要一项")
        return self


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
