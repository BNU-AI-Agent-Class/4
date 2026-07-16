"""Provider-neutral model message helpers."""

from __future__ import annotations

from copy import deepcopy
from typing import Any


ModelMessage = dict[str, Any]


def attach_image_to_last_user_message(messages: list[ModelMessage], data_url: str | None) -> list[ModelMessage]:
    """Attach an image without leaking provider-specific payload shapes upstream."""
    result = deepcopy(messages)
    if not data_url:
        return result
    for message in reversed(result):
        if message.get("role") == "user":
            attachments = list(message.get("attachments") or [])
            attachments.append({"type": "image", "source": {"type": "data_url", "data_url": data_url}})
            message["attachments"] = attachments
            break
    return result


def to_openai_compatible_messages(messages: list[ModelMessage]) -> list[ModelMessage]:
    """Translate Qiming messages for OpenAI-compatible multimodal APIs."""
    translated: list[ModelMessage] = []
    for message in messages:
        role = str(message.get("role") or "user")
        text = str(message.get("content") or "")
        attachments = message.get("attachments") or []
        if not attachments:
            translated.append({"role": role, "content": text})
            continue

        content: list[dict[str, Any]] = []
        if text:
            content.append({"type": "text", "text": text})
        for attachment in attachments:
            if attachment.get("type") != "image":
                continue
            source = attachment.get("source") if isinstance(attachment.get("source"), dict) else {}
            data_url = str(source.get("data_url") or "")
            if data_url:
                content.append({"type": "image_url", "image_url": {"url": data_url}})
        translated.append({"role": role, "content": content or text})
    return translated


def message_text(message: ModelMessage) -> str:
    """Return only the textual part of an internal model message."""
    return str(message.get("content") or "")
