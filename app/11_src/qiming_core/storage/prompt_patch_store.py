"""Prompt patch queue storage.

The append-only JSONL queue keeps the original history. Per-patch JSON state
files make it possible for a background worker to mark requests as running,
applied, skipped, or failed without rewriting the log.
"""

from __future__ import annotations

import hashlib
from datetime import timedelta
from typing import Any

from qiming_core.config.paths import ProjectPaths, get_project_paths
from qiming_core.storage.file_store import FileStore
from qiming_core.storage.jsonl_store import JsonlStore
from qiming_core.utils.ids import new_id
from qiming_core.utils.time import china_now, iso_now, parse_datetime


TERMINAL_STATUSES = {"applied", "failed", "skipped", "rejected"}


class PromptPatchStore:
    def __init__(self, paths: ProjectPaths | None = None):
        self.paths = paths or get_project_paths()
        self.file_store = FileStore()
        self.jsonl_store = JsonlStore()

    def user_prompt_branch_root(self, user_id: str):
        path = self.paths.users_root / user_id / "prompt_branch"
        path.mkdir(parents=True, exist_ok=True)
        return path

    def patch_queue_path(self, user_id: str):
        path = self.user_prompt_branch_root(user_id) / "patch_queue.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        return path

    def status_dir(self, user_id: str):
        path = self.user_prompt_branch_root(user_id) / "patch_status"
        path.mkdir(parents=True, exist_ok=True)
        return path

    def status_path(self, user_id: str, patch_id: str):
        return self.status_dir(user_id) / f"{patch_id}.json"

    def modules_root(self, user_id: str):
        path = self.user_prompt_branch_root(user_id) / "modules"
        path.mkdir(parents=True, exist_ok=True)
        return path

    def versions_root(self, user_id: str):
        path = self.user_prompt_branch_root(user_id) / "versions"
        path.mkdir(parents=True, exist_ok=True)
        return path

    def version_state_path(self, user_id: str):
        return self.user_prompt_branch_root(user_id) / "version_state.json"

    def read_version_state(self, user_id: str) -> dict[str, Any]:
        path = self.version_state_path(user_id)
        if not path.exists():
            return {
                "mode": "user_prompt_branch_overlay",
                "active_overlays": [],
                "applied_count": 0,
                "last_patch_id": "",
                "last_version_id": "",
            }
        return self.file_store.read_json(path, default={})

    def write_version_state(self, user_id: str, state: dict[str, Any]) -> dict[str, Any]:
        state = {**state, "updated_at": iso_now()}
        self.file_store.write_json(self.version_state_path(user_id), state)
        return state

    def enqueue(
        self,
        *,
        user_id: str,
        conversation_id: str,
        request: dict[str, Any],
    ) -> dict[str, Any]:
        fingerprint = self.request_fingerprint(request)
        duplicate = self.find_recent_duplicate(user_id, fingerprint)
        if duplicate:
            return {
                **duplicate,
                "deduplicated": True,
                "duplicate_reason": "same_user_target_and_summary",
            }

        item = {
            "patch_id": new_id("patch"),
            "created_at": iso_now(),
            "updated_at": iso_now(),
            "user_id": user_id,
            "conversation_id": conversation_id,
            "target_module": request.get("target_module", ""),
            "reason": request.get("reason", ""),
            "patch_summary": request.get("patch_summary", ""),
            "expected_benefit": request.get("expected_benefit", ""),
            "risk_note": request.get("risk_note", ""),
            "fingerprint": fingerprint,
            "status": "pending",
            "result": {},
        }
        self.jsonl_store.append(self.patch_queue_path(user_id), item)
        self.write_status(item)
        return item

    def request_fingerprint(self, request: dict[str, Any]) -> str:
        payload = "|".join(
            " ".join(str(request.get(key) or "").strip().lower().split())
            for key in ("target_module", "patch_summary", "expected_benefit")
        )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:24]

    def find_recent_duplicate(
        self,
        user_id: str,
        fingerprint: str,
        *,
        cooldown: timedelta = timedelta(hours=24),
    ) -> dict[str, Any] | None:
        if not fingerprint:
            return None
        threshold = china_now() - cooldown
        for item in reversed(self.list_patches(user_id)):
            if item.get("fingerprint") != fingerprint:
                continue
            created_at = parse_datetime(str(item.get("created_at") or ""))
            if created_at and created_at < threshold:
                continue
            if item.get("status") in {"failed", "rejected"}:
                continue
            return item
        return None

    def write_status(self, item: dict[str, Any]) -> dict[str, Any]:
        item = {**item, "updated_at": iso_now()}
        self.file_store.write_json(self.status_path(item["user_id"], item["patch_id"]), item)
        return item

    def read_status(self, user_id: str, patch_id: str) -> dict[str, Any] | None:
        path = self.status_path(user_id, patch_id)
        if not path.exists():
            return None
        return self.file_store.read_json(path, default=None)

    def list_patches(self, user_id: str) -> list[dict[str, Any]]:
        rows = self.jsonl_store.read_all(self.patch_queue_path(user_id))
        merged = []
        for row in rows:
            status = self.read_status(user_id, row.get("patch_id", ""))
            merged.append(status or row)
        return merged

    def list_users_with_patch_queues(self) -> list[str]:
        if not self.paths.users_root.exists():
            return []
        users: list[str] = []
        for user_dir in sorted(item for item in self.paths.users_root.iterdir() if item.is_dir()):
            queue = user_dir / "prompt_branch" / "patch_queue.jsonl"
            if queue.exists():
                users.append(user_dir.name)
        return users

    def list_pending(self, user_id: str | None = None, limit: int = 20) -> list[dict[str, Any]]:
        users = [user_id] if user_id else self.list_users_with_patch_queues()
        pending: list[dict[str, Any]] = []
        for current_user_id in users:
            for item in self.list_patches(current_user_id):
                if item.get("status") not in TERMINAL_STATUSES and item.get("status") != "running":
                    pending.append(item)
                    if len(pending) >= limit:
                        return pending
        return pending

    def mark_running(self, item: dict[str, Any]) -> dict[str, Any]:
        return self.write_status({**item, "status": "running", "started_at": iso_now()})

    def mark_applied(self, item: dict[str, Any], result: dict[str, Any]) -> dict[str, Any]:
        return self.write_status({**item, "status": "applied", "completed_at": iso_now(), "result": result})

    def mark_failed(self, item: dict[str, Any], error: str, *, result: dict[str, Any] | None = None) -> dict[str, Any]:
        return self.write_status(
            {
                **item,
                "status": "failed",
                "completed_at": iso_now(),
                "error": error,
                "result": result or {},
            }
        )

    def mark_skipped(self, item: dict[str, Any], reason: str, *, result: dict[str, Any] | None = None) -> dict[str, Any]:
        return self.write_status(
            {
                **item,
                "status": "skipped",
                "completed_at": iso_now(),
                "skip_reason": reason,
                "result": result or {},
            }
        )
