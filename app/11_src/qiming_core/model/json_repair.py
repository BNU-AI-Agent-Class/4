"""Local JSON extraction and C0 repair helpers."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

from pydantic import ValidationError

from qiming_core.schemas.c0 import C0Response, StateUpdate, fallback_c0


@dataclass(frozen=True)
class C0ParseResult:
    c0: C0Response
    parse_success: bool
    repaired: bool
    raw_text: str
    parse_error: str = ""


def strip_markdown_code_block(text: str) -> str:
    stripped = text.strip()
    match = re.fullmatch(r"```(?:json)?\s*([\s\S]*?)\s*```", stripped, flags=re.IGNORECASE)
    if match:
        return match.group(1).strip()
    return stripped


def extract_balanced_json_object(text: str) -> str | None:
    """Return the first balanced JSON object substring, respecting strings."""

    start = text.find("{")
    if start < 0:
        return None

    depth = 0
    in_string = False
    escape = False

    for index in range(start, len(text)):
        char = text[index]
        if escape:
            escape = False
            continue
        if char == "\\":
            escape = True
            continue
        if char == '"':
            in_string = not in_string
            continue
        if in_string:
            continue
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return text[start : index + 1]
    return None


def loads_loose_json(text: str) -> tuple[Any | None, str]:
    if not text:
        return None, "empty content"

    candidates = [text.strip(), strip_markdown_code_block(text)]
    balanced = extract_balanced_json_object(text)
    if balanced:
        candidates.append(balanced)

    errors: list[str] = []
    for candidate in candidates:
        if not candidate:
            continue
        try:
            return json.loads(candidate), ""
        except json.JSONDecodeError as exc:
            errors.append(str(exc))

    return None, "; ".join(errors) or "json decode failed"


def upgrade_legacy_v10_object(data: dict[str, Any], last_relationship_stage: str = "A") -> dict[str, Any]:
    """Convert the old four-field V10 response into C0 shape when needed."""

    if "state_update" in data:
        return data

    legacy_keys = {"relationship_stage_judge", "did_self_disclosure", "reply", "segments"}
    if not legacy_keys.intersection(data.keys()):
        return data

    stage = data.get("relationship_stage_judge") or last_relationship_stage
    return {
        "schema_version": "qiming.c0.v1",
        "final_reply_ready": True,
        "response_mode": "final",
        "ui_status": "",
        "reply": data.get("reply", ""),
        "segments": data.get("segments", []),
        "state_update": {
            "relationship_stage_judge": stage,
            "did_self_disclosure": data.get("did_self_disclosure", False),
            "memory_worth_saving": data.get("memory_worth_saving", False),
            "safety_level": data.get("safety_level", "green"),
            "risk_flags": data.get("risk_flags", []),
        },
        "tool_calls": data.get("tool_calls", []),
        "prompt_patch_request": data.get("prompt_patch_request", {}),
    }


def normalize_c0_object(data: dict[str, Any], last_relationship_stage: str = "A") -> dict[str, Any]:
    upgraded = upgrade_legacy_v10_object(data, last_relationship_stage)
    state = upgraded.get("state_update")
    if not isinstance(state, dict):
        state = {}
    state.setdefault("relationship_stage_judge", last_relationship_stage if last_relationship_stage in {"A", "B", "C"} else "A")
    state.setdefault("did_self_disclosure", False)
    state.setdefault("memory_worth_saving", False)
    state.setdefault("safety_level", "green")
    state.setdefault("risk_flags", [])

    normalized = {
        "schema_version": upgraded.get("schema_version", "qiming.c0.v1"),
        "final_reply_ready": upgraded.get("final_reply_ready", True),
        "response_mode": upgraded.get("response_mode", "final"),
        "ui_status": upgraded.get("ui_status", ""),
        "reply": upgraded.get("reply", ""),
        "segments": upgraded.get("segments", []),
        "state_update": state,
        "tool_calls": upgraded.get("tool_calls", []),
        "prompt_patch_request": upgraded.get("prompt_patch_request", {}),
    }

    if not isinstance(normalized["tool_calls"], list):
        normalized["tool_calls"] = []
    if not isinstance(normalized["prompt_patch_request"], dict):
        normalized["prompt_patch_request"] = {}
    return normalized


def looks_like_protocol_payload(text: str) -> bool:
    stripped = strip_markdown_code_block(text).lstrip()
    return (
        stripped.startswith(("{", "["))
        or '"schema_version"' in stripped
        or '"tool_calls"' in stripped
        or '"final_reply_ready"' in stripped
    )


def parse_c0_text(text: str, last_relationship_stage: str = "A") -> C0ParseResult:
    data, error = loads_loose_json(text)
    unwrapped_array = False
    if isinstance(data, list) and len(data) == 1 and isinstance(data[0], dict):
        data = data[0]
        unwrapped_array = True
    if not isinstance(data, dict):
        protocol_like = looks_like_protocol_payload(text)
        c0 = fallback_c0(
            reply=None if protocol_like else (text.strip() or None),
            last_relationship_stage=last_relationship_stage,
            parse_error=error or "json object not found",
        )
        if protocol_like:
            c0.final_reply_ready = False
            c0.response_mode = "tool_then_final"
        return C0ParseResult(
            c0=c0,
            parse_success=False,
            repaired=False,
            raw_text=text,
            parse_error=error or "json object not found",
        )

    normalized = normalize_c0_object(data, last_relationship_stage)
    try:
        c0 = C0Response.model_validate(normalized).ensure_segments()
        repaired = unwrapped_array or normalized != data
        return C0ParseResult(c0=c0, parse_success=not repaired, repaired=repaired, raw_text=text)
    except ValidationError as exc:
        # One more narrow repair: keep any reply-like text and stage-like state.
        reply = str(normalized.get("reply") or "").strip()
        protocol_like = looks_like_protocol_payload(text)
        if not reply and not protocol_like:
            reply = text.strip()
        state = normalized.get("state_update", {})
        stage = state.get("relationship_stage_judge", last_relationship_stage) if isinstance(state, dict) else last_relationship_stage
        c0 = fallback_c0(reply=reply, last_relationship_stage=stage, parse_error=str(exc))
        if protocol_like and not reply:
            c0.final_reply_ready = False
            c0.response_mode = "tool_then_final"
        return C0ParseResult(
            c0=c0,
            parse_success=False,
            repaired=True,
            raw_text=text,
            parse_error=str(exc),
        )


def main() -> None:
    samples = [
        '{"schema_version":"qiming.c0.v1","reply":"你好","segments":["你好"],"state_update":{"relationship_stage_judge":"A"}}',
        '```json\n{"reply":"旧格式","segments":["旧格式"],"did_self_disclosure":false,"relationship_stage_judge":"B"}\n```',
        "不是 JSON，但也不要炸",
    ]
    for sample in samples:
        result = parse_c0_text(sample)
        print(result.c0.model_dump_json(indent=2))
        print(f"parse_success={result.parse_success} repaired={result.repaired} error={result.parse_error}")


if __name__ == "__main__":
    main()
