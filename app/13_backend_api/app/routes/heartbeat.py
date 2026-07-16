"""Heartbeat routes, MVP placeholders."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from app.dependencies import get_current_user
from qiming_core.memory.heartbeat import HeartbeatService
from qiming_core.schemas.auth import CurrentUser


router = APIRouter(prefix="/api/heartbeat", tags=["heartbeat"])


@router.post("/user")
async def user_heartbeat(
    current_user: CurrentUser = Depends(get_current_user),
    use_llm: bool = Query(default=False),
) -> dict:
    return HeartbeatService().user_heartbeat(current_user.user_id, use_llm=use_llm).to_dict()


@router.post("/qiming")
async def qiming_heartbeat(
    current_user: CurrentUser = Depends(get_current_user),
    use_llm: bool = Query(default=False),
) -> dict:
    return HeartbeatService().qiming_global_heartbeat(current_user.user_id, "manual api heartbeat", use_llm=use_llm).to_dict()
