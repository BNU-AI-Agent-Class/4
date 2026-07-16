"""Runtime context blocks injected into the system prompt."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from qiming_core.tools.registry import ToolRegistry


DEFAULT_PRESET: dict[str, Any] = {
    "recent_self_disclosure_rate": 0.0,
    "last_relationship_stage": "A",
    "conversation_duration_min": 0,
    "local_time_bucket": "late_night",
    "turn_count": 1,
    "time_since_last_chat": None,
    "time_since_last_chat_human": "第一次聊天",
    "current_datetime_iso": "",
    "current_date": "",
    "current_time": "",
    "current_weekday": "",
    "last_chat_at_iso": None,
}


DEFAULT_TOOLS: list[dict[str, Any]] = [
    {
        "tool_name": "context.retrieve",
        "blocking_modes": ["blocking"],
        "description": "在最终回复前读取指定的 prompt、记忆或 qiming_home 上下文。",
    },
    {
        "tool_name": "memory.user_heartbeat",
        "blocking_modes": ["async"],
        "description": "在回复后整理当前用户的长期记忆候选。",
    },
    {
        "tool_name": "memory.qiming_global_heartbeat",
        "blocking_modes": ["async"],
        "description": "更新启明自己的全局元记忆，必须去身份化。",
    },
    {
        "tool_name": "prompt.patch_request",
        "blocking_modes": ["async"],
        "description": "提交一个小步系统提示词自我改进请求；后台 prompt patch 子代理会尝试把它应用到当前用户自己的 prompt branch overlay。",
    },
    {
        "tool_name": "server.read_file",
        "blocking_modes": ["blocking"],
        "description": "请求后端读取服务器上的允许文件。",
    },
    {
        "tool_name": "server.write_file_patch",
        "blocking_modes": ["async", "blocking"],
        "description": "请求后端通过工具层小步修改允许范围内的文件。优先用 operation=replace/append；不要改源码和密钥。",
    },
    {
        "tool_name": "server.run_command",
        "blocking_modes": ["async", "blocking"],
        "description": "请求后端在允许目录内执行命令，并记录结果。禁止破坏性命令、读密钥、外网传输。",
    },
]


def default_tool_catalog() -> list[dict[str, object]]:
    """Build the prompt catalog from the executable tool registry."""

    return ToolRegistry().prompt_catalog()


@dataclass(frozen=True)
class RuntimeContext:
    user_id: str
    username: str
    preset: dict[str, Any] = field(default_factory=lambda: dict(DEFAULT_PRESET))
    user_memory: str = "暂无长期记忆。"
    qiming_global_memory: str = "暂无启明全局元记忆。"
    qiming_home_index: dict[str, Any] = field(default_factory=dict)
    available_tools: list[dict[str, Any]] = field(default_factory=default_tool_catalog)
    prompt_version_state: dict[str, Any] = field(default_factory=dict)


def demo_runtime_context(user_id: str = "demo", username: str | None = None) -> RuntimeContext:
    return RuntimeContext(
        user_id=user_id,
        username=username or user_id,
        qiming_home_index={
            "rooms": [
                "room_prompt",
                "room_memory",
                "room_diary",
                "room_dreams",
                "room_failures",
                "room_versions",
                "room_tools",
                "room_status",
            ],
            "note": "MVP preview placeholder. Real qiming_home index will be loaded from runtime storage.",
        },
        prompt_version_state={
            "active_manifest": "active_prompt_manifest.json",
            "self_modification_mode": "request_only",
            "auto_apply_prompt_patch": False,
        },
    )


def _json_block(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2)


def render_runtime_blocks(context: RuntimeContext) -> str:
    """Render runtime state as a single markdown block for the system prompt."""

    sections = [
        "# 运行时状态面板",
        "",
        "## 本轮时间锚点（高优先级事实）",
        _json_block(
            {
                "current_datetime_iso": context.preset.get("current_datetime_iso"),
                "current_date": context.preset.get("current_date"),
                "current_time": context.preset.get("current_time"),
                "current_weekday": context.preset.get("current_weekday"),
                "last_chat_at_iso": context.preset.get("last_chat_at_iso"),
                "time_since_last_chat_human": context.preset.get("time_since_last_chat_human"),
                "timezone": context.preset.get("timezone", "UTC+8"),
            }
        ),
        "时间规则：涉及‘现在/今天/昨天/几天前/几点’时，只能以上述时间锚点为准。历史消息和记忆中的相对时间是当时的话，不代表本轮现在；冲突时忽略历史说法。",
        "",
        "## 当前用户",
        _json_block({"user_id": context.user_id, "username": context.username}),
        "",
        "## preset",
        _json_block(context.preset),
        "",
        "## 当前用户长期记忆",
        context.user_memory.strip() or "暂无长期记忆。",
        "",
        "## 启明全局元记忆",
        context.qiming_global_memory.strip() or "暂无启明全局元记忆。",
        "",
        "## qiming_home 地图索引",
        _json_block(context.qiming_home_index),
        "",
        "## 可用工具",
        _json_block(context.available_tools),
        "",
        "## 当前 prompt 版本状态",
        _json_block(context.prompt_version_state),
    ]
    return "\n".join(sections).strip()
