"""Local debug routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.dependencies import get_current_user
from qiming_core.config.paths import get_project_paths
from qiming_core.prompt.builder import PromptPackageBuilder
from qiming_core.prompt.loader import PromptManifestLoader
from qiming_core.prompt.runtime_blocks import demo_runtime_context


router = APIRouter(prefix="/api/debug", tags=["debug"], dependencies=[Depends(get_current_user)])


@router.get("/active-manifest")
async def active_manifest() -> dict:
    package = PromptManifestLoader().load()
    return {
        "name": package.manifest.name,
        "version": package.manifest.version,
        "static_modules": [module.spec.id for module in package.modules],
        "runtime_blocks": [block.id for block in package.manifest.runtime_blocks],
    }


@router.get("/runtime-paths")
async def runtime_paths() -> dict[str, str]:
    paths = get_project_paths()
    return {
        "root": str(paths.root),
        "prompt_root": str(paths.prompt_root),
        "data_root": str(paths.data_root),
        "logs_root": str(paths.logs_root),
    }


@router.get("/prompt-preview")
async def prompt_preview(message: str = "我今天有点睡不着", user: str = "debug") -> dict:
    runtime = demo_runtime_context(user_id=user, username=user)
    result = PromptPackageBuilder().build_messages(message, runtime)
    return {
        "system_chars": result.system_char_count,
        "message_count": len(result.messages),
        "contains_c0": "qiming.c0.v1" in result.system_content,
        "contains_agent_map": "上下文地图" in result.system_content,
    }
