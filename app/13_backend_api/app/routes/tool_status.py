"""Realtime-ish status polling for async tool jobs and prompt patches."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query

from app.dependencies import get_current_user
from qiming_core.schemas.auth import CurrentUser
from qiming_core.storage.prompt_patch_store import PromptPatchStore
from qiming_core.storage.tool_job_store import ToolJobStore


router = APIRouter(prefix="/api", tags=["tool-status"])


def _parse_csv(value: str | None) -> set[str]:
    if not value:
        return set()
    return {item.strip() for item in value.split(",") if item.strip()}


@router.get("/tool-status")
async def tool_status(
    job_ids: str | None = Query(default=None, description="Comma separated async tool job ids."),
    patch_ids: str | None = Query(default=None, description="Comma separated prompt patch ids."),
    limit: int = Query(default=100, ge=1, le=300),
    current_user: CurrentUser = Depends(get_current_user),
) -> dict[str, Any]:
    requested_job_ids = _parse_csv(job_ids)
    requested_patch_ids = _parse_csv(patch_ids)

    tool_store = ToolJobStore()
    patch_store = PromptPatchStore()

    jobs = tool_store.list_user_jobs(
        user_id=current_user.user_id,
        job_ids=requested_job_ids or None,
        limit=limit,
    )

    patches = patch_store.list_patches(current_user.user_id)
    if requested_patch_ids:
        patches = [item for item in patches if item.get("patch_id") in requested_patch_ids]
    patches = patches[-limit:]

    return {
        "user_id": current_user.user_id,
        "tool_jobs": jobs,
        "prompt_patches": patches,
    }
