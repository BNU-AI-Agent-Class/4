"""Prompt patch worker routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query

from app.dependencies import get_current_user
from qiming_core.prompt.patch_worker import PromptPatchWorker
from qiming_core.schemas.auth import CurrentUser
from qiming_core.storage.prompt_patch_store import PromptPatchStore


router = APIRouter(prefix="/api/prompt-patches", tags=["prompt-patches"])


@router.get("")
async def list_prompt_patches(current_user: CurrentUser = Depends(get_current_user)) -> dict[str, Any]:
    store = PromptPatchStore()
    return {
        "user_id": current_user.user_id,
        "patches": store.list_patches(current_user.user_id),
        "version_state": store.read_version_state(current_user.user_id),
    }


@router.post("/process")
async def process_prompt_patches(
    limit: int = Query(default=5, ge=1, le=20),
    dry_run: bool = Query(default=False),
    current_user: CurrentUser = Depends(get_current_user),
) -> dict[str, Any]:
    worker = PromptPatchWorker()
    results = await worker.process_pending(user_id=current_user.user_id, limit=limit, dry_run=dry_run)
    return {"user_id": current_user.user_id, "processed": len(results), "results": results}
