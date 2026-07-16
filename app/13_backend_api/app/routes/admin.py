"""Authenticated administration APIs for Qiming Agent Core."""

from __future__ import annotations

import io
import json
import os
import time
import zipfile
from pathlib import Path
from typing import Any

import httpx
from fastapi import APIRouter, Body, Depends, HTTPException, Query
from fastapi.responses import PlainTextResponse, Response

from app.dependencies import get_current_admin
from qiming_core.auth.password import hash_password
from qiming_core.config.paths import get_project_paths
from qiming_core.config.runtime_config import RuntimeConfigStore
from qiming_core.config.settings import load_settings
from qiming_core.memory.heartbeat import HeartbeatService
from qiming_core.schemas.auth import CurrentUser
from qiming_core.storage.conversation_store import ConversationStore
from qiming_core.storage.file_store import FileStore
from qiming_core.storage.jsonl_store import JsonlStore
from qiming_core.storage.model_usage_store import ModelUsageStore
from qiming_core.storage.user_store import UserStore


router = APIRouter(prefix="/api/admin", tags=["admin"])


def _paths():
    return get_project_paths()


def _user_public(user: dict[str, Any]) -> dict[str, Any]:
    value = {key: item for key, item in user.items() if key != "password_hash"}
    bootstrap_admins = {
        item.strip().lower()
        for item in os.getenv("QIMING_ADMIN_USERNAMES", "").split(",")
        if item.strip()
    }
    if str(value.get("username") or "").lower() in bootstrap_admins:
        value["role"] = "admin"
    return value


def _user_stats(user_id: str) -> dict[str, Any]:
    store = ConversationStore()
    paths = store.list_conversation_paths(user_id)
    message_count = 0
    last_message_at = None
    for path in paths:
        rows = store.jsonl_store.read_all(path)
        message_count += len(rows)
        if rows:
            candidate = rows[-1].get("created_at")
            if candidate and (last_message_at is None or str(candidate) > str(last_message_at)):
                last_message_at = candidate
    return {
        "conversation_count": len(paths),
        "message_count": message_count,
        "last_message_at": last_message_at,
    }


@router.get("/overview")
async def overview(_: CurrentUser = Depends(get_current_admin)) -> dict[str, Any]:
    users = UserStore().list_users()
    usage = ModelUsageStore().summary()
    heartbeat_path = _paths().ai_global_root / "heartbeat_runs.jsonl"
    heartbeat_rows = JsonlStore().read_all(heartbeat_path)
    return {
        "user_count": len(users),
        "usage": usage,
        "last_global_heartbeat": heartbeat_rows[-1] if heartbeat_rows else None,
        "runtime_config_updated_at": RuntimeConfigStore().read().get("updated_at"),
    }


@router.get("/users")
async def list_users(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=30, ge=1, le=200),
    search: str = Query(default=""),
    _: CurrentUser = Depends(get_current_admin),
) -> dict[str, Any]:
    users = UserStore().list_users()
    if search.strip():
        needle = search.strip().lower()
        users = [
            user
            for user in users
            if needle in str(user.get("username") or "").lower()
            or needle in str(user.get("user_id") or "").lower()
        ]
    users.sort(key=lambda item: str(item.get("created_at") or ""), reverse=True)
    start = (page - 1) * page_size
    items = []
    for user in users[start : start + page_size]:
        public = _user_public(user)
        public.update(_user_stats(str(user.get("user_id") or "")))
        items.append(public)
    return {"items": items, "page": page, "page_size": page_size, "total": len(users)}


@router.get("/users/{user_id}")
async def user_detail(user_id: str, _: CurrentUser = Depends(get_current_admin)) -> dict[str, Any]:
    user = UserStore().get_user_by_id(user_id)
    if not user:
        raise HTTPException(status_code=404, detail="用户不存在")
    value = _user_public(user)
    value.update(_user_stats(user_id))
    root = _paths().users_root / user_id
    value["files"] = _tree_entries(root, root, max_depth=3, limit=500)
    return value


@router.post("/users/{user_id}/password")
async def reset_password(
    user_id: str,
    payload: dict[str, Any] = Body(...),
    _: CurrentUser = Depends(get_current_admin),
) -> dict[str, Any]:
    password = str(payload.get("password") or "")
    if len(password) < 6:
        raise HTTPException(status_code=400, detail="密码至少需要 6 位")
    updated = UserStore().update_user(user_id, {"password_hash": hash_password(password)})
    if not updated:
        raise HTTPException(status_code=404, detail="用户不存在")
    return {"ok": True, "user_id": user_id}


@router.put("/users/{user_id}/role")
async def update_role(
    user_id: str,
    payload: dict[str, Any] = Body(...),
    current_admin: CurrentUser = Depends(get_current_admin),
) -> dict[str, Any]:
    role = str(payload.get("role") or "user")
    if role not in {"user", "admin"}:
        raise HTTPException(status_code=400, detail="无效角色")
    if user_id == current_admin.user_id and role != "admin":
        raise HTTPException(status_code=400, detail="不能撤销当前管理员自身权限")
    updated = UserStore().update_user(user_id, {"role": role})
    if not updated:
        raise HTTPException(status_code=404, detail="用户不存在")
    return {"ok": True, "user_id": user_id, "role": role}


@router.get("/users/{user_id}/transcript")
async def download_transcript(user_id: str, _: CurrentUser = Depends(get_current_admin)) -> PlainTextResponse:
    user = UserStore().get_user_by_id(user_id)
    if not user:
        raise HTTPException(status_code=404, detail="用户不存在")
    store = ConversationStore()
    blocks = [f"启明聊天全文导出", f"用户：{user.get('username')} ({user_id})", ""]
    for path in store.list_conversation_paths(user_id):
        blocks.extend(["=" * 72, f"会话：{path.stem}", "=" * 72, ""])
        for row in store.jsonl_store.read_all(path):
            role = {"user": "用户", "assistant": "启明", "tool": "工具", "system": "系统"}.get(
                str(row.get("role")), str(row.get("role"))
            )
            blocks.extend([f"[{row.get('created_at', '')}] {role}", str(row.get("content") or ""), ""])
    content = "\n".join(blocks)
    headers = {"Content-Disposition": f'attachment; filename="{user_id}_transcript.txt"'}
    return PlainTextResponse(content, headers=headers)


@router.get("/users/{user_id}/export")
async def export_user(user_id: str, _: CurrentUser = Depends(get_current_admin)) -> Response:
    root = (_paths().users_root / user_id).resolve()
    if not root.exists() or not root.is_dir():
        raise HTTPException(status_code=404, detail="用户数据不存在")
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in root.rglob("*"):
            if path.is_file():
                archive.write(path, arcname=str(path.relative_to(root)))
    headers = {"Content-Disposition": f'attachment; filename="{user_id}_data.zip"'}
    return Response(buffer.getvalue(), media_type="application/zip", headers=headers)


@router.get("/config")
async def read_config(_: CurrentUser = Depends(get_current_admin)) -> dict[str, Any]:
    return _runtime_public_view()


def _runtime_public_view() -> dict[str, Any]:
    store = RuntimeConfigStore()
    view = store.public_view()
    settings = load_settings()
    for provider in view.get("providers", []):
        if provider.get("id") == settings.provider_id and not provider.get("has_api_key") and settings.has_model_key:
            provider["has_api_key"] = True
            provider["api_key_mask"] = "env...configured"
    return view


def _provider_api_key(store: RuntimeConfigStore, provider_id: str) -> str:
    key = store.get_api_key(provider_id)
    if key:
        return key
    settings = load_settings()
    return settings.openrouter_api_key if settings.provider_id == provider_id else ""


@router.put("/config")
async def update_config(
    payload: dict[str, Any] = Body(...),
    current_admin: CurrentUser = Depends(get_current_admin),
) -> dict[str, Any]:
    store = RuntimeConfigStore()
    api_keys = payload.pop("api_keys", {}) if isinstance(payload.get("api_keys"), dict) else {}
    providers = payload.get("providers")
    if isinstance(providers, list):
        for provider in providers:
            if isinstance(provider, dict):
                provider.pop("has_api_key", None)
                provider.pop("api_key_mask", None)
    try:
        updated = store.write(payload, actor=current_admin.user_id, reason="admin_dashboard")
        for provider_id, key in api_keys.items():
            if str(key).strip():
                store.set_api_key(str(provider_id), str(key))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True, "config": _runtime_public_view(), "updated_at": updated.get("updated_at")}


@router.get("/providers/{provider_id}/models")
async def discover_models(
    provider_id: str,
    force: bool = Query(default=False),
    _: CurrentUser = Depends(get_current_admin),
) -> dict[str, Any]:
    store = RuntimeConfigStore()
    config = store.read()
    provider = next((item for item in config.get("providers", []) if item.get("id") == provider_id), None)
    if not provider:
        raise HTTPException(status_code=404, detail="Provider 不存在")
    cache_path = _paths().data_root / "cache" / "provider_models" / f"{provider_id}.json"
    cache = FileStore().read_json(cache_path, {})
    if not force and cache and time.time() - float(cache.get("cached_at_epoch") or 0) < 3600:
        return {**cache, "cached": True}

    models = [str(item) for item in provider.get("manual_models", []) if str(item).strip()]
    source = "manual"
    error = ""
    if provider.get("model_discovery") == "automatic":
        try:
            key = _provider_api_key(store, provider_id)
            headers = {"Authorization": f"Bearer {key}"} if key else {}
            async with httpx.AsyncClient(timeout=20) as client:
                response = await client.get(str(provider["base_url"]).rstrip("/") + "/models", headers=headers)
                response.raise_for_status()
                body = response.json()
            rows = body.get("data", body) if isinstance(body, dict) else body
            discovered = []
            if isinstance(rows, list):
                for row in rows:
                    model_id = row.get("id") if isinstance(row, dict) else row
                    if model_id:
                        discovered.append(str(model_id))
            if discovered:
                models = sorted(set(discovered))
                source = "automatic"
        except Exception as exc:  # provider errors are returned to the admin, not exposed publicly
            error = str(exc)[:500]
    result = {
        "provider_id": provider_id,
        "models": models,
        "source": source,
        "error": error,
        "cached_at_epoch": time.time(),
    }
    FileStore().write_json(cache_path, result)
    return {**result, "cached": False}


@router.post("/providers/{provider_id}/test")
async def test_provider(provider_id: str, _: CurrentUser = Depends(get_current_admin)) -> dict[str, Any]:
    store = RuntimeConfigStore()
    provider = next((item for item in store.read().get("providers", []) if item.get("id") == provider_id), None)
    if not provider:
        raise HTTPException(status_code=404, detail="Provider 不存在")
    key = _provider_api_key(store, provider_id)
    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"} if key else {"Content-Type": "application/json"}
    payload = {
        "model": provider["model"],
        "messages": [{"role": "user", "content": "Reply with OK."}],
        "max_tokens": 8,
    }
    started = time.perf_counter()
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            response = await client.post(str(provider["base_url"]).rstrip("/") + "/chat/completions", headers=headers, json=payload)
        latency_ms = int((time.perf_counter() - started) * 1000)
        return {"ok": response.is_success, "status_code": response.status_code, "latency_ms": latency_ms, "detail": response.text[:500]}
    except Exception as exc:
        return {"ok": False, "latency_ms": int((time.perf_counter() - started) * 1000), "detail": str(exc)[:500]}


def _home_roots() -> dict[str, Path]:
    paths = _paths()
    return {
        "ai_global": paths.ai_global_root,
        "logs": paths.logs_root,
        "queues": paths.queues_root,
        "prompt_modules": paths.prompt_modules_root,
    }


def _resolve_home_path(root_name: str, relative: str = "") -> tuple[Path, Path]:
    root = _home_roots().get(root_name)
    if root is None:
        raise HTTPException(status_code=400, detail="未知 Home 区域")
    root = root.resolve()
    path = (root / relative).resolve()
    if path != root and root not in path.parents:
        raise HTTPException(status_code=400, detail="路径越界")
    if any(part.lower() in {"secrets", ".env"} for part in path.parts):
        raise HTTPException(status_code=403, detail="敏感路径不可查看")
    return root, path


def _tree_entries(root: Path, start: Path, *, max_depth: int, limit: int) -> list[dict[str, Any]]:
    if not start.exists():
        return []
    entries: list[dict[str, Any]] = []
    for path in sorted(start.rglob("*"), key=lambda item: (len(item.parts), not item.is_dir(), item.name.lower())):
        if len(path.relative_to(start).parts) > max_depth:
            continue
        entries.append(
            {
                "name": path.name,
                "path": str(path.relative_to(root)).replace("\\", "/"),
                "type": "dir" if path.is_dir() else "file",
                "size": path.stat().st_size if path.is_file() else None,
                "modified_at": path.stat().st_mtime,
            }
        )
        if len(entries) >= limit:
            break
    return entries


@router.get("/home/tree")
async def home_tree(
    root: str = Query(default="ai_global"),
    path: str = Query(default=""),
    depth: int = Query(default=4, ge=1, le=8),
    _: CurrentUser = Depends(get_current_admin),
) -> dict[str, Any]:
    root_path, start = _resolve_home_path(root, path)
    if not path:
        root_path.mkdir(parents=True, exist_ok=True)
    if not start.exists() or not start.is_dir():
        raise HTTPException(status_code=404, detail="目录不存在")
    return {"root": root, "path": path, "entries": _tree_entries(root_path, start, max_depth=depth, limit=2000)}


@router.get("/home/file")
async def home_file(
    root: str,
    path: str,
    max_chars: int = Query(default=100000, ge=1, le=500000),
    _: CurrentUser = Depends(get_current_admin),
) -> dict[str, Any]:
    _, file_path = _resolve_home_path(root, path)
    if not file_path.exists() or not file_path.is_file():
        raise HTTPException(status_code=404, detail="文件不存在")
    content = file_path.read_text(encoding="utf-8", errors="replace")
    return {"root": root, "path": path, "content": content[:max_chars], "truncated": len(content) > max_chars}


@router.get("/heartbeat/status")
async def heartbeat_status(_: CurrentUser = Depends(get_current_admin)) -> dict[str, Any]:
    paths = _paths()
    global_rows = JsonlStore().read_all(paths.ai_global_root / "heartbeat_runs.jsonl")
    users = []
    for user in UserStore().list_users():
        user_id = str(user.get("user_id") or "")
        rows = JsonlStore().read_all(paths.users_root / user_id / "memory" / "heartbeat_runs.jsonl")
        users.append({"user_id": user_id, "username": user.get("username"), "last_run": rows[-1] if rows else None})
    return {"global": global_rows[-1] if global_rows else None, "users": users}


@router.post("/heartbeat/user/{user_id}")
async def run_user_heartbeat(
    user_id: str,
    use_llm: bool = Query(default=True),
    _: CurrentUser = Depends(get_current_admin),
) -> dict[str, Any]:
    if not UserStore().get_user_by_id(user_id):
        raise HTTPException(status_code=404, detail="用户不存在")
    return HeartbeatService().user_heartbeat(user_id=user_id, use_llm=use_llm, limit=100).to_dict()


@router.post("/heartbeat/all-users")
async def run_all_user_heartbeats(
    use_llm: bool = Query(default=True),
    _: CurrentUser = Depends(get_current_admin),
) -> dict[str, Any]:
    results = HeartbeatService().all_users_heartbeat(limit=100, use_llm=use_llm)
    return {"results": [item.to_dict() for item in results]}


@router.post("/heartbeat/global")
async def run_global_heartbeat(
    use_llm: bool = Query(default=True),
    current_admin: CurrentUser = Depends(get_current_admin),
) -> dict[str, Any]:
    return HeartbeatService().qiming_global_heartbeat(
        trigger_user_id=current_admin.user_id,
        note="admin dashboard manual heartbeat",
        use_llm=use_llm,
        limit=500,
    ).to_dict()


@router.get("/usage")
async def usage(limit: int = Query(default=100, ge=1, le=1000), _: CurrentUser = Depends(get_current_admin)) -> dict[str, Any]:
    store = ModelUsageStore()
    return {"summary": store.summary(), "recent": store.recent(limit)}
