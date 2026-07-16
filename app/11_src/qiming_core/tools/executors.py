"""Tool executors for Qiming Agent Core."""

from __future__ import annotations

import ipaddress
import json
import os
import socket
import subprocess
from fnmatch import fnmatch
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlparse

import httpx

from qiming_core.config.paths import ProjectPaths, get_project_paths
from qiming_core.memory.heartbeat import HeartbeatService
from qiming_core.storage.file_store import FileStore
from qiming_core.storage.model_usage_store import ModelUsageStore
from qiming_core.storage.prompt_patch_store import PromptPatchStore
from qiming_core.utils.ids import new_id
from qiming_core.utils.time import iso_now


class ToolExecutionError(Exception):
    pass


class ToolExecutors:
    def __init__(self, paths: ProjectPaths | None = None):
        self.paths = paths or get_project_paths()
        self.file_store = FileStore()

    def execute(
        self,
        tool_name: str,
        args: dict[str, Any],
        *,
        user_id: str,
        conversation_id: str,
    ) -> dict[str, Any]:
        if tool_name == "server.read_file":
            return self._read_file(args)
        if tool_name == "server.list_dir":
            return self._list_dir(args)
        if tool_name == "server.find_file":
            return self._find_file(args)
        if tool_name == "server.search_text":
            return self._search_text(args)
        if tool_name == "server.write_file_patch":
            return self._write_file_patch(args, user_id=user_id, conversation_id=conversation_id)
        if tool_name == "server.run_command":
            return self._run_command(args)
        if tool_name == "server.rollback_file_version":
            return self._rollback_file_version(args, user_id=user_id, conversation_id=conversation_id)
        if tool_name == "logs.list":
            return self._logs_list(args)
        if tool_name == "logs.tail":
            return self._logs_tail(args)
        if tool_name == "logs.search":
            return self._logs_search(args)
        if tool_name == "usage.query":
            return self._usage_query(args, user_id=user_id, conversation_id=conversation_id)
        if tool_name == "web.request":
            return self._web_request(args)
        if tool_name == "server.service_status":
            return self._service_status(args)
        if tool_name == "server.service_logs":
            return self._service_logs(args)
        if tool_name == "context.retrieve":
            return self._retrieve_context(args, user_id=user_id)
        if tool_name == "memory.read_user_long_term":
            return self._read_memory_file(
                self.paths.users_root / user_id / "memory" / "long_term_memory.md",
                kind="user_long_term_memory",
                max_chars=int(args.get("max_chars") or 6000),
            )
        if tool_name == "memory.read_qiming_global":
            return self._read_memory_file(
                self.paths.ai_global_root / "qiming_meta_memory.md",
                kind="qiming_global_memory",
                max_chars=int(args.get("max_chars") or 8000),
            )
        if tool_name == "runtime.resolve_path":
            return self._resolve_runtime_path(args, user_id=user_id)
        if tool_name == "memory.user_heartbeat":
            return HeartbeatService(self.paths).user_heartbeat(
                user_id=user_id,
                conversation_id=conversation_id,
                use_llm=bool(args.get("use_llm", True)),
                limit=int(args.get("limit") or 40),
            ).to_dict()
        if tool_name == "memory.qiming_global_heartbeat":
            return HeartbeatService(self.paths).qiming_global_heartbeat(
                trigger_user_id=user_id,
                note=str(args.get("note") or "tool heartbeat"),
                use_llm=bool(args.get("use_llm", True)),
                limit=int(args.get("limit") or 200),
            ).to_dict()
        if tool_name == "prompt.patch_request":
            item = PromptPatchStore(self.paths).enqueue(
                user_id=user_id,
                conversation_id=conversation_id,
                request=args,
            )
            return {"ok": True, "patch_id": item["patch_id"], "status": "pending"}
        return {"ok": False, "error": "executor_not_implemented", "tool_name": tool_name, "args": args}

    def execute_blocking(self, tool_name: str, args: dict[str, Any], *, user_id: str, conversation_id: str) -> dict[str, Any]:
        return self.execute(tool_name, args, user_id=user_id, conversation_id=conversation_id)

    def _read_file(self, args: dict[str, Any]) -> dict[str, Any]:
        path = self._resolve_path(str(args.get("path") or ""), write=False)
        if not path.exists():
            fallback_path = self._fallback_read_path(path)
            if fallback_path is not None:
                path = fallback_path
        if not path.exists() or not path.is_file():
            return {"ok": False, "error": "file_not_found", "path": str(path)}
        text = path.read_text(encoding="utf-8", errors="replace")
        max_chars = int(args.get("max_chars") or 4000)
        return {"ok": True, "path": str(path), "content": text[:max_chars], "truncated": len(text) > max_chars}

    def _read_memory_file(self, path: Path, *, kind: str, max_chars: int) -> dict[str, Any]:
        if not path.exists() or not path.is_file():
            return {"ok": False, "kind": kind, "path": str(path), "error": "not_found"}
        text = path.read_text(encoding="utf-8", errors="replace")
        return {
            "ok": True,
            "kind": kind,
            "path": str(path),
            "content": text[:max_chars],
            "truncated": len(text) > max_chars,
        }

    def _resolve_runtime_path(self, args: dict[str, Any], *, user_id: str) -> dict[str, Any]:
        kind = str(args.get("kind") or "index").strip()
        paths = {
            "project_root": self.paths.root,
            "data_root": self.paths.data_root,
            "ai_global_root": self.paths.ai_global_root,
            "users_root": self.paths.users_root,
            "current_user_root": self.paths.users_root / user_id,
            "current_user_memory": self.paths.users_root / user_id / "memory" / "long_term_memory.md",
            "qiming_global_memory": self.paths.ai_global_root / "qiming_meta_memory.md",
            "tool_logs": self.paths.logs_root / "tool_calls.jsonl",
        }
        if kind == "index":
            return {"ok": True, "paths": {key: str(value) for key, value in paths.items()}}
        path = paths.get(kind)
        if path is None:
            return {"ok": False, "error": "unknown_path_kind", "kind": kind, "available": sorted(paths)}
        return {"ok": True, "kind": kind, "path": str(path), "exists": path.exists()}

    def _list_dir(self, args: dict[str, Any]) -> dict[str, Any]:
        path = self._resolve_path(str(args.get("path") or "15_data_runtime"), write=False)
        if not path.exists() or not path.is_dir():
            return {"ok": False, "error": "dir_not_found", "path": str(path)}
        limit = min(int(args.get("limit") or 80), 200)
        entries = []
        for child in sorted(path.iterdir(), key=lambda item: (not item.is_dir(), item.name.lower()))[:limit]:
            entries.append(
                {
                    "name": child.name,
                    "path": str(child),
                    "type": "dir" if child.is_dir() else "file",
                    "size": child.stat().st_size if child.is_file() else None,
                }
            )
        return {"ok": True, "path": str(path), "entries": entries, "truncated": len(entries) >= limit}

    def _find_file(self, args: dict[str, Any]) -> dict[str, Any]:
        root = self._resolve_path(str(args.get("root") or args.get("path") or "15_data_runtime"), write=False)
        if not root.exists() or not root.is_dir():
            return {"ok": False, "error": "root_not_found", "root": str(root)}
        pattern = str(args.get("pattern") or args.get("name") or "*").strip() or "*"
        limit = min(int(args.get("limit") or args.get("max_results") or 50), 200)
        matches = []
        for child in root.rglob("*"):
            if len(matches) >= limit:
                break
            if fnmatch(child.name, pattern):
                matches.append(
                    {
                        "name": child.name,
                        "path": str(child),
                        "type": "dir" if child.is_dir() else "file",
                        "size": child.stat().st_size if child.is_file() else None,
                    }
                )
        return {"ok": True, "root": str(root), "pattern": pattern, "matches": matches, "truncated": len(matches) >= limit}

    def _search_text(self, args: dict[str, Any]) -> dict[str, Any]:
        root = self._resolve_path(str(args.get("root") or args.get("path") or "15_data_runtime"), write=False)
        query = str(args.get("query") or args.get("text") or "").strip()
        if not query:
            raise ToolExecutionError("query_required")
        if not root.exists() or not root.is_dir():
            return {"ok": False, "error": "root_not_found", "root": str(root)}

        limit = min(int(args.get("limit") or args.get("max_results") or 30), 100)
        max_file_chars = min(int(args.get("max_file_chars") or 120_000), 300_000)
        allowed_suffixes = {".md", ".txt", ".json", ".jsonl", ".log"}
        results = []
        lowered_query = query.lower()
        for path in root.rglob("*"):
            if len(results) >= limit:
                break
            if not path.is_file() or path.suffix.lower() not in allowed_suffixes:
                continue
            try:
                text = path.read_text(encoding="utf-8", errors="replace")[:max_file_chars]
            except OSError:
                continue
            idx = text.lower().find(lowered_query)
            if idx < 0:
                continue
            start = max(0, idx - 160)
            end = min(len(text), idx + len(query) + 240)
            results.append({"path": str(path), "snippet": text[start:end]})
        return {"ok": True, "root": str(root), "query": query, "results": results, "truncated": len(results) >= limit}

    def _write_file_patch(self, args: dict[str, Any], *, user_id: str, conversation_id: str) -> dict[str, Any]:
        path = self._resolve_path(str(args.get("path") or ""), write=True)
        operation = str(args.get("operation") or "").strip().lower()
        before = path.read_text(encoding="utf-8", errors="replace") if path.exists() else ""

        if not operation:
            if "old_text" in args and "new_text" in args:
                operation = "replace"
            elif "append_text" in args:
                operation = "append"
            elif "content" in args or "new_content" in args:
                operation = "overwrite"
            else:
                raise ToolExecutionError("write_file_patch requires operation or old_text/new_text/append_text/content")

        if operation == "replace":
            old_text = str(args.get("old_text") or "")
            new_text = str(args.get("new_text") or "")
            if not old_text:
                raise ToolExecutionError("replace operation requires old_text")
            if old_text not in before:
                raise ToolExecutionError("old_text not found")
            after = before.replace(old_text, new_text, 1)
        elif operation == "append":
            append_text = str(args.get("append_text") or args.get("content") or "")
            if not append_text:
                raise ToolExecutionError("append operation requires append_text")
            separator = "" if before.endswith("\n") or not before else "\n"
            after = before + separator + append_text.rstrip() + "\n"
        elif operation == "overwrite":
            after = str(args.get("new_content") if "new_content" in args else args.get("content") or "")
            if not after.strip():
                raise ToolExecutionError("refuse to overwrite with empty content")
            if not after.endswith("\n"):
                after += "\n"
        else:
            raise ToolExecutionError(f"unsupported write operation: {operation}")

        self._validate_write_content(path, after)

        version_id = new_id("filever")
        version_dir = self.paths.data_root / "tool_versions" / "server_write_file_patch" / version_id
        version_dir.mkdir(parents=True, exist_ok=True)
        self.file_store.write_text(version_dir / "before.txt", before)
        self.file_store.write_text(version_dir / "after.txt", after)
        self.file_store.write_json(
            version_dir / "request.json",
            {
                "version_id": version_id,
                "created_at": iso_now(),
                "user_id": user_id,
                "conversation_id": conversation_id,
                "path": str(path),
                "operation": operation,
                "patch_summary": args.get("patch_summary", ""),
            },
        )

        self.file_store.write_text(path, after)
        return {
            "ok": True,
            "path": str(path),
            "operation": operation,
            "version_id": version_id,
            "before_chars": len(before),
            "after_chars": len(after),
        }

    def _run_command(self, args: dict[str, Any]) -> dict[str, Any]:
        command = args.get("command")
        if isinstance(command, list):
            command_text = " ".join(str(part) for part in command)
            popen_command: str | list[str] = [str(part) for part in command]
            shell = False
        else:
            command_text = str(command or "")
            popen_command = command_text
            shell = True

        if not command_text.strip():
            raise ToolExecutionError("command_required")
        self._reject_dangerous_command(command_text)

        cwd = self._resolve_cwd(str(args.get("cwd") or "."))
        timeout_seconds = min(int(args.get("timeout_seconds") or 20), 120)
        completed = subprocess.run(
            popen_command,
            cwd=str(cwd),
            shell=shell,
            text=True,
            capture_output=True,
            timeout=timeout_seconds,
            env=self._command_environment(),
        )
        return {
            "ok": completed.returncode == 0,
            "returncode": completed.returncode,
            "cwd": str(cwd),
            "stdout": completed.stdout[-16000:],
            "stderr": completed.stderr[-16000:],
        }

    def _rollback_file_version(
        self,
        args: dict[str, Any],
        *,
        user_id: str,
        conversation_id: str,
    ) -> dict[str, Any]:
        version_id = str(args.get("version_id") or "").strip()
        if not version_id or not all(char.isalnum() or char in "_-" for char in version_id):
            raise ToolExecutionError("valid_version_id_required")
        version_dir = self.paths.data_root / "tool_versions" / "server_write_file_patch" / version_id
        request = self.file_store.read_json(version_dir / "request.json", {})
        before_path = version_dir / "before.txt"
        if not request or not before_path.exists():
            return {"ok": False, "error": "version_not_found", "version_id": version_id}

        path = self._resolve_path(str(request.get("path") or ""), write=True)
        restored = before_path.read_text(encoding="utf-8", errors="replace")
        if restored:
            self._validate_write_content(path, restored)
        current = path.read_text(encoding="utf-8", errors="replace") if path.exists() else ""

        rollback_id = new_id("filever")
        rollback_dir = self.paths.data_root / "tool_versions" / "server_write_file_patch" / rollback_id
        self.file_store.write_text(rollback_dir / "before.txt", current)
        self.file_store.write_text(rollback_dir / "after.txt", restored)
        self.file_store.write_json(
            rollback_dir / "request.json",
            {
                "version_id": rollback_id,
                "created_at": iso_now(),
                "user_id": user_id,
                "conversation_id": conversation_id,
                "path": str(path),
                "operation": "rollback",
                "rolled_back_version_id": version_id,
            },
        )
        if restored:
            self.file_store.write_text(path, restored)
        elif path.exists():
            path.unlink()
        return {
            "ok": True,
            "path": str(path),
            "rolled_back_version_id": version_id,
            "version_id": rollback_id,
            "restored_chars": len(restored),
        }

    def _logs_list(self, args: dict[str, Any]) -> dict[str, Any]:
        self.paths.logs_root.mkdir(parents=True, exist_ok=True)
        limit = min(max(int(args.get("limit") or 100), 1), 500)
        entries = []
        for path in sorted(self.paths.logs_root.rglob("*"), key=lambda item: item.stat().st_mtime, reverse=True):
            if not path.is_file():
                continue
            entries.append(
                {
                    "name": str(path.relative_to(self.paths.logs_root)),
                    "size": path.stat().st_size,
                    "modified_at": path.stat().st_mtime,
                }
            )
            if len(entries) >= limit:
                break
        return {"ok": True, "logs": entries, "truncated": len(entries) >= limit}

    def _logs_tail(self, args: dict[str, Any]) -> dict[str, Any]:
        path = self._resolve_log_file(str(args.get("file") or args.get("path") or "tool_calls.jsonl"))
        if not path.exists() or not path.is_file():
            return {"ok": False, "error": "log_not_found", "path": str(path)}
        line_count = min(max(int(args.get("lines") or 100), 1), 1000)
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        selected = lines[-line_count:]
        return {"ok": True, "path": str(path), "content": "\n".join(selected), "lines": len(selected)}

    def _logs_search(self, args: dict[str, Any]) -> dict[str, Any]:
        query = str(args.get("query") or "").strip()
        if not query:
            raise ToolExecutionError("query_required")
        limit = min(max(int(args.get("limit") or 100), 1), 500)
        file_name = str(args.get("file") or "").strip()
        candidates = [self._resolve_log_file(file_name)] if file_name else list(self.paths.logs_root.rglob("*"))
        results: list[dict[str, Any]] = []
        lowered = query.lower()
        for path in candidates:
            if not path.is_file():
                continue
            try:
                for line_number, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
                    if lowered in line.lower():
                        results.append(
                            {
                                "file": str(path.relative_to(self.paths.logs_root)),
                                "line": line_number,
                                "content": line[:4000],
                            }
                        )
                        if len(results) >= limit:
                            return {"ok": True, "query": query, "results": results, "truncated": True}
            except OSError:
                continue
        return {"ok": True, "query": query, "results": results, "truncated": False}

    def _usage_query(self, args: dict[str, Any], *, user_id: str, conversation_id: str) -> dict[str, Any]:
        store = ModelUsageStore(self.paths)
        limit = min(max(int(args.get("limit") or 50), 1), 500)
        exclude_current = bool(args.get("exclude_current_call", True))
        rows = [row for row in store.recent(limit=5000) if row.get("user_id") == user_id]
        excluded_rows: list[dict[str, Any]] = []
        if exclude_current:
            current = next((row for row in reversed(rows) if row.get("conversation_id") == conversation_id), None)
            current_turn_id = current.get("turn_id") if current else None
            if current_turn_id:
                excluded_rows = [row for row in rows if row.get("turn_id") == current_turn_id]
                rows = [row for row in rows if row.get("turn_id") != current_turn_id]
            elif current:
                rows.remove(current)
                excluded_rows = [current]

        previous_turn_rows: list[dict[str, Any]] = []
        if rows:
            previous_turn_id = rows[-1].get("turn_id")
            previous_turn_rows = (
                [row for row in rows if row.get("turn_id") == previous_turn_id]
                if previous_turn_id
                else [rows[-1]]
            )
        return {
            "ok": True,
            "summary": store.summary(),
            "recent": rows[-limit:],
            "previous_turn": self._aggregate_usage_rows(previous_turn_rows),
            "excluded_current_call": bool(excluded_rows),
            "excluded_current_call_count": len(excluded_rows),
            "excluded_phase": excluded_rows[-1].get("phase") if excluded_rows else None,
        }

    def _aggregate_usage_rows(self, rows: list[dict[str, Any]]) -> dict[str, Any] | None:
        if not rows:
            return None
        prompt_tokens = 0
        completion_tokens = 0
        total_tokens = 0
        cost = 0.0
        for row in rows:
            usage = row.get("usage") if isinstance(row.get("usage"), dict) else {}
            prompt_tokens += int(usage.get("prompt_tokens") or usage.get("input_tokens") or 0)
            completion_tokens += int(usage.get("completion_tokens") or usage.get("output_tokens") or 0)
            total_tokens += int(usage.get("total_tokens") or 0)
            cost += float(usage.get("cost") or row.get("cost") or 0.0)
        if total_tokens == 0:
            total_tokens = prompt_tokens + completion_tokens
        return {
            "turn_id": rows[-1].get("turn_id"),
            "call_count": len(rows),
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "total_tokens": total_tokens,
            "cost_usd": round(cost, 8),
            "phases": [row.get("phase") for row in rows],
            "completed_at": rows[-1].get("created_at"),
        }

    def _web_request(self, args: dict[str, Any]) -> dict[str, Any]:
        method = str(args.get("method") or "GET").upper()
        if method not in {"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD"}:
            raise ToolExecutionError("unsupported_http_method")
        current_url = str(args.get("url") or "").strip()
        self._validate_public_url(current_url)
        headers = {
            str(key): str(value)
            for key, value in dict(args.get("headers") or {}).items()
            if str(key).lower() not in {"authorization", "cookie", "proxy-authorization", "x-api-key"}
        }
        timeout = min(max(float(args.get("timeout_seconds") or 20), 1), 60)
        response: httpx.Response | None = None
        with httpx.Client(timeout=timeout, follow_redirects=False) as client:
            for _ in range(4):
                response = client.request(
                    method,
                    current_url,
                    headers=headers,
                    json=args.get("json"),
                    content=args.get("body"),
                )
                if response.status_code not in {301, 302, 303, 307, 308}:
                    break
                location = response.headers.get("location")
                if not location:
                    break
                current_url = urljoin(current_url, location)
                self._validate_public_url(current_url)
                if response.status_code == 303:
                    method = "GET"
            assert response is not None
        content = response.text
        max_chars = min(max(int(args.get("max_chars") or 20000), 1), 100000)
        return {
            "ok": response.is_success,
            "url": str(response.url),
            "status_code": response.status_code,
            "content_type": response.headers.get("content-type", ""),
            "content": content[:max_chars],
            "truncated": len(content) > max_chars,
        }

    def _service_status(self, args: dict[str, Any]) -> dict[str, Any]:
        service = self._allowed_service(str(args.get("service") or "qiming-agent-core"))
        if os.name == "nt":
            return {"ok": False, "error": "systemd_unavailable", "service": service}
        completed = subprocess.run(
            ["systemctl", "show", service, "--no-pager", "--property=Id,ActiveState,SubState,MainPID,MemoryCurrent"],
            text=True,
            capture_output=True,
            timeout=15,
        )
        return {
            "ok": completed.returncode == 0,
            "service": service,
            "status": completed.stdout.strip(),
            "stderr": completed.stderr.strip(),
        }

    def _service_logs(self, args: dict[str, Any]) -> dict[str, Any]:
        service = self._allowed_service(str(args.get("service") or "qiming-agent-core"))
        if os.name == "nt":
            return {"ok": False, "error": "systemd_unavailable", "service": service}
        lines = min(max(int(args.get("lines") or 100), 1), 1000)
        completed = subprocess.run(
            ["journalctl", "-u", service, "-n", str(lines), "--no-pager", "--output=short-iso"],
            text=True,
            capture_output=True,
            timeout=20,
        )
        return {
            "ok": completed.returncode == 0,
            "service": service,
            "content": completed.stdout[-50000:],
            "stderr": completed.stderr[-4000:],
        }

    def _retrieve_context(self, args: dict[str, Any], *, user_id: str) -> dict[str, Any]:
        kind = str(args.get("kind") or args.get("target") or "file")
        max_chars = int(args.get("max_chars") or 5000)
        if kind == "user_memory":
            path = self.paths.users_root / user_id / "memory" / "long_term_memory.md"
        elif kind in {"qiming_global_memory", "global_memory"}:
            path = self.paths.ai_global_root / "qiming_meta_memory.md"
        elif kind == "prompt_module":
            path = self._resolve_path(str(args.get("path") or ""), write=False)
            if self.paths.prompt_modules_root not in path.parents and path != self.paths.active_prompt_manifest:
                raise ToolExecutionError("prompt_module path must be inside prompt modules")
        elif kind in {"file", "qiming_home"}:
            path = self._resolve_path(str(args.get("path") or ""), write=False)
        else:
            raise ToolExecutionError(f"unsupported context kind: {kind}")

        if not path.exists():
            return {"ok": False, "kind": kind, "path": str(path), "error": "not_found"}
        content = path.read_text(encoding="utf-8", errors="replace")
        return {"ok": True, "kind": kind, "path": str(path), "content": content[:max_chars], "truncated": len(content) > max_chars}

    def _fallback_read_path(self, path: Path) -> Path | None:
        try:
            relative_to_data = path.relative_to(self.paths.data_root)
        except ValueError:
            try:
                relative_to_data = path.relative_to(self.paths.root / "15_data_runtime")
            except ValueError:
                return None

        parts = relative_to_data.parts
        if len(parts) == 3 and parts[0] == "users" and parts[2] == "long_term_memory.md":
            candidate = self.paths.data_root / parts[0] / parts[1] / "memory" / parts[2]
            if candidate.exists():
                return candidate
        return None

    def _validate_write_content(self, path: Path, content: str) -> None:
        if not content.strip():
            raise ToolExecutionError("refuse to write empty file")
        if len(content) > 300_000:
            raise ToolExecutionError("refuse to write file larger than 300000 chars")
        suffix = path.suffix.lower()
        if suffix == ".py":
            try:
                compile(content, str(path), "exec")
            except SyntaxError as exc:
                raise ToolExecutionError(f"python_syntax_error: {exc}") from exc
        if suffix == ".json":
            try:
                json.loads(content)
            except json.JSONDecodeError as exc:
                raise ToolExecutionError(f"json_syntax_error: {exc}") from exc

    def _resolve_log_file(self, name: str) -> Path:
        if not name.strip():
            raise ToolExecutionError("log_file_required")
        path = (self.paths.logs_root / name).resolve()
        root = self.paths.logs_root.resolve()
        if path != root and root not in path.parents:
            raise ToolExecutionError("log_path_outside_logs_root")
        return path

    def _validate_public_url(self, url: str) -> None:
        parsed = urlparse(url)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise ToolExecutionError("public_http_url_required")
        if parsed.username or parsed.password:
            raise ToolExecutionError("url_credentials_forbidden")
        if parsed.hostname.lower() in {"localhost", "localhost.localdomain"}:
            raise ToolExecutionError("private_network_forbidden")
        try:
            addresses = {item[4][0] for item in socket.getaddrinfo(parsed.hostname, parsed.port or 443)}
        except socket.gaierror as exc:
            raise ToolExecutionError(f"dns_resolution_failed: {exc}") from exc
        for address in addresses:
            ip = ipaddress.ip_address(address)
            if any(
                (
                    ip.is_private,
                    ip.is_loopback,
                    ip.is_link_local,
                    ip.is_reserved,
                    ip.is_multicast,
                    ip.is_unspecified,
                )
            ):
                raise ToolExecutionError("private_network_forbidden")

    def _allowed_service(self, service: str) -> str:
        allowed = {
            "qiming-agent-core",
            "qiming-heartbeat",
            "qiming-tool-worker",
            "qiming-prompt-patch-worker",
        }
        if service not in allowed:
            raise ToolExecutionError("service_not_allowed")
        return service

    def _command_environment(self) -> dict[str, str]:
        blocked_fragments = ("KEY", "TOKEN", "SECRET", "PASSWORD", "CREDENTIAL")
        return {
            key: value
            for key, value in os.environ.items()
            if not any(fragment in key.upper() for fragment in blocked_fragments)
        }

    def _resolve_path(self, path_text: str, *, write: bool) -> Path:
        if not path_text.strip():
            raise ToolExecutionError("path_required")
        normalized_path_text = path_text.replace("\\", "/").strip()
        if normalized_path_text == "15_data_runtime" or normalized_path_text.startswith("15_data_runtime/"):
            suffix = normalized_path_text.removeprefix("15_data_runtime").lstrip("/")
            path = self.paths.data_root / suffix
        else:
            path = Path(path_text).expanduser()
        if not path.is_absolute():
            path = self.paths.root / path
        path = path.resolve()

        forbidden_names = {".env", "id_rsa", "id_ed25519", "authorized_keys", "credentials", "secrets"}
        if any(part.lower() in forbidden_names for part in path.parts):
            raise ToolExecutionError("forbidden_path")

        if write:
            allowed_roots = [self.paths.root.resolve(), self.paths.data_root.resolve()]
            if not any(path == root or root in path.parents for root in allowed_roots):
                raise ToolExecutionError(f"write path outside allowed roots: {path}")
        else:
            allowed_roots = [self.paths.root.resolve(), self.paths.data_root.resolve()]
            if not any(path == root or root in path.parents for root in allowed_roots):
                raise ToolExecutionError(f"read path outside allowed roots: {path}")
        return path

    def _resolve_cwd(self, cwd_text: str) -> Path:
        cwd = Path(cwd_text).expanduser()
        if not cwd.is_absolute():
            cwd = self.paths.root / cwd
        cwd = cwd.resolve()
        allowed_roots = [self.paths.root.resolve(), self.paths.data_root.resolve()]
        if not any(cwd == root or root in cwd.parents for root in allowed_roots):
            raise ToolExecutionError(f"cwd outside allowed roots: {cwd}")
        return cwd

    def _reject_dangerous_command(self, command: str) -> None:
        lowered = command.lower()
        dangerous = [
            "rm -rf /",
            "rm -fr /",
            "del /f",
            "format ",
            "shutdown",
            "reboot",
            "mkfs",
            "dd if=",
            "chmod -r 777 /",
            "scp ",
            "ssh ",
            "useradd ",
            "userdel ",
            "passwd ",
            "iptables ",
            "nft ",
            "systemctl stop ssh",
            "systemctl disable ssh",
            ":(){ :|:& };:",
            "/etc/shadow",
            "/proc/self/environ",
            "169.254.169.254",
            "4_model_config/.env",
            "4_model_config\\.env",
            "authorized_keys",
            "id_rsa",
            "id_ed25519",
        ]
        if any(pattern in lowered for pattern in dangerous):
            raise ToolExecutionError("command rejected by safety filter")
