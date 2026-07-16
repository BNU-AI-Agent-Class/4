"""Conversation JSONL storage."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from qiming_core.config.paths import ProjectPaths, get_project_paths
from qiming_core.storage.file_store import FileStore
from qiming_core.storage.jsonl_store import JsonlStore
from qiming_core.utils.ids import new_id
from qiming_core.utils.time import iso_now, parse_datetime


class ConversationStore:
    def __init__(self, paths: ProjectPaths | None = None):
        self.paths = paths or get_project_paths()
        self.file_store = FileStore()
        self.jsonl_store = JsonlStore()

    def user_root(self, user_id: str) -> Path:
        return self.paths.users_root / user_id

    def conversations_root(self, user_id: str) -> Path:
        return self.user_root(user_id) / "conversations"

    def conversation_path(self, user_id: str, conversation_id: str) -> Path:
        return self.conversations_root(user_id) / f"{conversation_id}.jsonl"

    def ensure_user_dirs(self, user_id: str) -> None:
        root = self.user_root(user_id)
        for path in (
            root,
            root / "memory",
            root / "conversations",
            root / "prompt_branch",
        ):
            path.mkdir(parents=True, exist_ok=True)

        memory_file = root / "memory" / "long_term_memory.md"
        if not memory_file.exists():
            memory_file.write_text(
                "# 用户长期记忆\n\n## 稳定事实\n\n## 偏好\n\n## 禁忌\n\n## 重要关系\n\n## 压力源\n\n## 最近需要承接的线索\n",
                encoding="utf-8",
            )

    def new_conversation_id(self) -> str:
        return new_id("conv")

    def append_message(
        self,
        *,
        user_id: str,
        conversation_id: str,
        role: str,
        content: str,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if role not in {"user", "assistant", "system", "tool"}:
            raise ValueError(f"Invalid role: {role}")
        self.ensure_user_dirs(user_id)
        item = {
            "message_id": new_id("msg"),
            "conversation_id": conversation_id,
            "role": role,
            "content": content,
            "created_at": iso_now(),
            "metadata": metadata or {},
        }
        self.jsonl_store.append(self.conversation_path(user_id, conversation_id), item)
        return item

    def read_messages(self, user_id: str, conversation_id: str) -> list[dict[str, Any]]:
        return self.jsonl_store.read_all(self.conversation_path(user_id, conversation_id))

    def list_conversation_paths(self, user_id: str) -> list[Path]:
        root = self.conversations_root(user_id)
        if not root.exists():
            return []
        return sorted(root.glob("*.jsonl"), key=lambda p: p.stat().st_mtime)

    def read_recent_messages(
        self,
        user_id: str,
        conversation_id: str,
        limit: int = 20,
    ) -> list[dict[str, str]]:
        rows = self.read_messages(user_id, conversation_id)[-limit:]
        return [
            {"role": str(row.get("role", "")), "content": str(row.get("content", ""))}
            for row in rows
            if row.get("role") in {"user", "assistant"} and row.get("content")
        ]

    def read_recent_rounds(
        self,
        user_id: str,
        conversation_id: str,
        target_rounds: int = 100,
    ) -> list[dict[str, str]]:
        rows = self.read_messages(user_id, conversation_id)
        selected_reversed: list[dict[str, str]] = []
        user_rounds = 0
        for row in reversed(rows):
            role = str(row.get("role") or "")
            content = str(row.get("content") or "")
            if role not in {"user", "assistant"} or not content:
                continue
            selected_reversed.append({"role": role, "content": content})
            if role == "user":
                user_rounds += 1
                if user_rounds >= max(1, target_rounds):
                    break
        return list(reversed(selected_reversed))

    def read_all_user_messages(self, user_id: str, limit: int = 200) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for path in self.list_conversation_paths(user_id):
            rows.extend(self.jsonl_store.read_all(path))
        return rows[-limit:]

    def last_message_time(
        self,
        user_id: str,
        exclude_conversation_id: str | None = None,
        exclude_message_id: str | None = None,
    ) -> str | None:
        latest: tuple[str, float] | None = None
        for path in self.list_conversation_paths(user_id):
            conversation_id = path.stem
            if exclude_conversation_id and conversation_id == exclude_conversation_id:
                continue
            for row in self.jsonl_store.read_all(path):
                if exclude_message_id and row.get("message_id") == exclude_message_id:
                    continue
                created_at = row.get("created_at")
                parsed = parse_datetime(created_at if isinstance(created_at, str) else None)
                if not parsed:
                    continue
                timestamp = parsed.timestamp()
                if latest is None or timestamp > latest[1]:
                    latest = (created_at, timestamp)
        return latest[0] if latest else None


def main() -> None:
    store = ConversationStore()
    conversation_id = store.new_conversation_id()
    user = "demo_storage"
    store.append_message(user_id=user, conversation_id=conversation_id, role="user", content="我今天有点睡不着")
    store.append_message(
        user_id=user,
        conversation_id=conversation_id,
        role="assistant",
        content="我在，先陪你慢一点。",
        metadata={"state_update": {"relationship_stage_judge": "A", "did_self_disclosure": False}},
    )
    rows = store.read_messages(user, conversation_id)
    print(f"conversation_id={conversation_id}")
    print(f"messages={len(rows)}")
    print(rows[-1]["content"])


if __name__ == "__main__":
    main()
