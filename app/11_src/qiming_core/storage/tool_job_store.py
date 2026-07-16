"""File-backed tool job queue."""

from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from typing import Any

from qiming_core.config.paths import ProjectPaths, get_project_paths
from qiming_core.utils.ids import new_id
from qiming_core.utils.time import iso_now


class ToolJobStore:
    def __init__(self, paths: ProjectPaths | None = None):
        self.paths = paths or get_project_paths()

    @property
    def jobs_root(self) -> Path:
        path = self.paths.queues_root / "tool_jobs"
        path.mkdir(parents=True, exist_ok=True)
        return path

    def job_path(self, job_id: str) -> Path:
        return self.jobs_root / f"{job_id}.json"

    def user_jobs_root(self, user_id: str) -> Path:
        path = self.paths.users_root / user_id / "tool_jobs"
        path.mkdir(parents=True, exist_ok=True)
        return path

    def user_job_path(self, user_id: str, job_id: str) -> Path:
        return self.user_jobs_root(user_id) / f"{job_id}.json"

    def enqueue(
        self,
        *,
        user_id: str,
        conversation_id: str,
        tool_name: str,
        args: dict[str, Any],
        ui_status: str = "",
        reason: str = "",
    ) -> dict[str, Any]:
        job = {
            "job_id": new_id("job"),
            "created_at": iso_now(),
            "updated_at": iso_now(),
            "user_id": user_id,
            "conversation_id": conversation_id,
            "tool_name": tool_name,
            "args": args,
            "ui_status": ui_status,
            "reason": reason,
            "status": "queued",
            "attempts": 0,
            "result": {},
            "error": "",
        }
        self.write(job)
        return job

    def write(self, job: dict[str, Any]) -> None:
        job_id = str(job["job_id"])
        self._write_json_atomic(self.job_path(job_id), job)
        user_id = str(job.get("user_id") or "").strip()
        if user_id:
            self._write_json_atomic(self.user_job_path(user_id, job_id), job)

    def _write_json_atomic(self, path: Path, value: dict[str, Any]) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        temp_path = path.with_name(f"{path.name}.{os.getpid()}_{threading.get_ident()}.tmp")
        temp_path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(temp_path, path)

    def read(self, job_id: str) -> dict[str, Any] | None:
        path = self.job_path(job_id)
        if not path.exists():
            return None
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return None
        return value if isinstance(value, dict) else None

    def list_jobs(self, status: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
        jobs: list[dict[str, Any]] = []
        for path in sorted(self.jobs_root.glob("job_*.json"), key=lambda p: p.stat().st_mtime):
            try:
                value = json.loads(path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                continue
            if not isinstance(value, dict):
                continue
            if status and value.get("status") != status:
                continue
            jobs.append(value)
            if len(jobs) >= limit:
                break
        return jobs

    def list_user_jobs(
        self,
        *,
        user_id: str,
        job_ids: set[str] | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        jobs: list[dict[str, Any]] = []
        root = self.user_jobs_root(user_id)
        paths = sorted(root.glob("job_*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
        for path in paths:
            try:
                value = json.loads(path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                continue
            if not isinstance(value, dict):
                continue
            if value.get("user_id") != user_id:
                continue
            if job_ids and value.get("job_id") not in job_ids:
                continue
            jobs.append(value)
            if len(jobs) >= limit:
                break
        return jobs

    def mark_running(self, job: dict[str, Any]) -> dict[str, Any]:
        job = dict(job)
        job["status"] = "running"
        job["attempts"] = int(job.get("attempts") or 0) + 1
        job["updated_at"] = iso_now()
        self.write(job)
        return job

    def mark_completed(self, job: dict[str, Any], result: dict[str, Any]) -> dict[str, Any]:
        job = dict(job)
        job["status"] = "completed"
        job["result"] = result
        job["updated_at"] = iso_now()
        self.write(job)
        return job

    def mark_failed(self, job: dict[str, Any], error: str, result: dict[str, Any] | None = None) -> dict[str, Any]:
        job = dict(job)
        job["status"] = "failed"
        job["error"] = error
        job["result"] = result or {}
        job["updated_at"] = iso_now()
        self.write(job)
        return job
