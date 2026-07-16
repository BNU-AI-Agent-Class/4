"""Persistent model usage ledger."""

from __future__ import annotations

from typing import Any

from qiming_core.config.paths import ProjectPaths, get_project_paths
from qiming_core.storage.jsonl_store import JsonlStore
from qiming_core.utils.time import iso_now


class ModelUsageStore:
    def __init__(self, paths: ProjectPaths | None = None):
        self.paths = paths or get_project_paths()
        self.jsonl_store = JsonlStore()

    @property
    def path(self):
        return self.paths.logs_root / "model_usage.jsonl"

    def append(
        self,
        *,
        provider_id: str,
        model: str,
        usage: dict[str, Any],
        latency_ms: int,
        call_context: dict[str, Any] | None = None,
        status: str = "completed",
        error: str = "",
    ) -> dict[str, Any]:
        item = {
            "created_at": iso_now(),
            "provider_id": provider_id,
            "model": model,
            "status": status,
            "latency_ms": latency_ms,
            "usage": usage if isinstance(usage, dict) else {},
            "error": error,
            **(call_context or {}),
        }
        self.jsonl_store.append(self.path, item)
        return item

    def recent(self, limit: int = 200) -> list[dict[str, Any]]:
        return self.jsonl_store.read_all(self.path)[-max(1, min(limit, 5_000)) :]

    def summary(self, limit: int = 5_000) -> dict[str, Any]:
        rows = self.recent(limit)
        prompt_tokens = 0
        completion_tokens = 0
        total_tokens = 0
        cost = 0.0
        failures = 0
        for row in rows:
            usage = row.get("usage") if isinstance(row.get("usage"), dict) else {}
            prompt_tokens += int(usage.get("prompt_tokens") or usage.get("input_tokens") or 0)
            completion_tokens += int(usage.get("completion_tokens") or usage.get("output_tokens") or 0)
            total_tokens += int(usage.get("total_tokens") or 0)
            cost += float(usage.get("cost") or row.get("cost") or 0.0)
            failures += 1 if row.get("status") == "failed" else 0
        if total_tokens == 0:
            total_tokens = prompt_tokens + completion_tokens
        return {
            "call_count": len(rows),
            "failure_count": failures,
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "total_tokens": total_tokens,
            "cost_usd": round(cost, 8),
        }
