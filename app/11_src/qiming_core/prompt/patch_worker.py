"""Prompt patch sub-agent.

This worker consumes ``prompt.patch_request`` items produced during chat and
turns them into small per-user prompt-branch overlays. It does not mutate the
global V10 prompt modules. Each applied patch is versioned under the user's
runtime data directory so the branch can be inspected or rolled back later.
"""

from __future__ import annotations

import argparse
import asyncio
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from qiming_core.config.paths import ProjectPaths, get_project_paths
from qiming_core.model.json_repair import loads_loose_json
from qiming_core.model.openrouter_client import OpenRouterClient
from qiming_core.prompt.loader import PromptManifestLoader
from qiming_core.prompt.manifest import StaticPromptModule
from qiming_core.storage.file_store import FileStore
from qiming_core.storage.jsonl_store import JsonlStore
from qiming_core.storage.prompt_patch_store import PromptPatchStore
from qiming_core.utils.ids import new_id
from qiming_core.utils.time import iso_now


class PromptPatchError(Exception):
    pass


@dataclass(frozen=True)
class PromptPatchTarget:
    spec: StaticPromptModule
    base_path: Path
    overlay_path: Path
    current_path: Path
    current_content: str
    using_overlay: bool


class PromptPatchWorker:
    def __init__(self, paths: ProjectPaths | None = None, model_client: OpenRouterClient | None = None):
        self.paths = paths or get_project_paths()
        self.loader = PromptManifestLoader(self.paths)
        self.store = PromptPatchStore(self.paths)
        self.file_store = FileStore()
        self.jsonl_store = JsonlStore()
        self.model_client = model_client or OpenRouterClient(timeout_seconds=180, max_retries=3, retry_base_delay_seconds=2.5)

    @property
    def log_path(self) -> Path:
        path = self.paths.logs_root / "prompt_patch_worker.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        return path

    def _log(self, item: dict[str, Any]) -> None:
        self.jsonl_store.append(self.log_path, {"created_at": iso_now(), **item})

    async def process_pending(self, *, user_id: str | None = None, limit: int = 10, dry_run: bool = False) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        for item in self.store.list_pending(user_id=user_id, limit=limit):
            results.append(await self.process_item(item, dry_run=dry_run))
        return results

    async def process_item(self, item: dict[str, Any], *, dry_run: bool = False) -> dict[str, Any]:
        try:
            target = self.resolve_target(item)
            if dry_run:
                result = {
                    "ok": True,
                    "dry_run": True,
                    "target_module_id": target.spec.id,
                    "target_file": target.spec.file,
                    "using_overlay": target.using_overlay,
                }
                self._log({"patch_id": item["patch_id"], "user_id": item["user_id"], "status": "dry_run", "result": result})
                return result

            item = self.store.mark_running(item)
            plan = await self.plan_patch(item, target)
            result = self.apply_plan(item, target, plan)
            self.store.mark_applied(item, result)
            self._log({"patch_id": item["patch_id"], "user_id": item["user_id"], "status": "applied", "result": result})
            return result
        except PromptPatchSkipped as exc:
            result = {"ok": True, "skipped": True, "reason": str(exc), "details": exc.details}
            self.store.mark_skipped(item, str(exc), result=result)
            self._log({"patch_id": item.get("patch_id"), "user_id": item.get("user_id"), "status": "skipped", "result": result})
            return result
        except Exception as exc:
            result = {"ok": False, "error_type": type(exc).__name__, "error": str(exc)}
            self.store.mark_failed(item, str(exc), result=result)
            self._log({"patch_id": item.get("patch_id"), "user_id": item.get("user_id"), "status": "failed", "result": result})
            return result

    def editable_specs(self) -> list[StaticPromptModule]:
        manifest = self.loader.load_manifest()
        return [spec for spec in manifest.static_modules if spec.editable_by_ai]

    def editable_catalog(self) -> list[dict[str, str]]:
        return [{"id": spec.id, "file": spec.file, "layer": spec.layer} for spec in self.editable_specs()]

    def resolve_target(self, item: dict[str, Any]) -> PromptPatchTarget:
        specs = self.editable_specs()
        by_id = {spec.id: spec for spec in specs}
        by_file = {spec.file: spec for spec in specs}
        raw_target = str(item.get("target_module") or "").strip()

        spec = by_id.get(raw_target) or by_file.get(raw_target)
        if spec is None and raw_target:
            spec = next((candidate for candidate in specs if raw_target in candidate.id or raw_target in candidate.file), None)
        if spec is None:
            spec = self._heuristic_target(item, specs)
        if spec is None:
            raise PromptPatchSkipped("no_editable_target_found", {"target_module": raw_target, "catalog": self.editable_catalog()})

        base_path = (self.paths.prompt_modules_root / spec.file).resolve()
        if not base_path.exists():
            raise PromptPatchError(f"base prompt module missing: {base_path}")
        overlay_path = self.store.modules_root(item["user_id"]) / spec.file
        current_path = overlay_path if overlay_path.exists() else base_path
        current_content = current_path.read_text(encoding="utf-8")
        return PromptPatchTarget(
            spec=spec,
            base_path=base_path,
            overlay_path=overlay_path,
            current_path=current_path,
            current_content=current_content,
            using_overlay=overlay_path.exists(),
        )

    def _heuristic_target(self, item: dict[str, Any], specs: list[StaticPromptModule]) -> StaticPromptModule | None:
        text = " ".join(
            str(item.get(key) or "")
            for key in ("reason", "patch_summary", "expected_benefit", "risk_note", "target_module")
        ).lower()
        preferences = [
            (("主体", "边界", "不合适", "突然", "拒绝"), "chat.subjective_boundary"),
            (("自我", "身份", "概念", "人生", "家"), "identity.self_concept"),
            (("语气", "口吻", "风格", "说话"), "chat.tone"),
            (("关系", "阶段", "熟悉", "亲近"), "chat.relationship_stage"),
            (("工具", "任务", "解决问题"), "chat.instrumental_questions"),
            (("好奇", "关心"), "chat.care_vs_curiosity"),
            (("时间", "深夜", "早上", "晚上"), "chat.time_awareness"),
        ]
        spec_by_id = {spec.id: spec for spec in specs}
        for keywords, module_id in preferences:
            if any(keyword in text for keyword in keywords) and module_id in spec_by_id:
                return spec_by_id[module_id]
        return spec_by_id.get("chat.tone") or specs[0] if specs else None

    async def plan_patch(self, item: dict[str, Any], target: PromptPatchTarget) -> dict[str, Any]:
        response = await self.model_client.chat(
            messages=self.patch_messages(item, target),
            temperature=0.2,
            max_tokens=1800,
            response_format={"type": "json_object"},
        )
        data, error = loads_loose_json(response.content)
        if not isinstance(data, dict):
            raise PromptPatchError(f"patch planner returned invalid JSON: {error}")
        return data

    def patch_messages(self, item: dict[str, Any], target: PromptPatchTarget) -> list[dict[str, str]]:
        system = (
            "你是启明的 prompt patch 子代理。你的任务是把启明在聊天中提出的自我调整意图，"
            "转换成一个小而可审计的系统提示词补丁。你只能修改当前给你的一个模块，不能扩大权限。"
            "优先做最小 replace；找不到稳定替换点时才 append。禁止删除安全边界、危机处理、隐私保护。"
            "补丁必须直接落实 patch_summary，不要自行引入 patch_summary 没有要求的新人格、新风格或新目标。"
            "如果当前模块不适合落实 patch_summary，应输出 decision=skip，而不是改成另一个你觉得顺手的方向。"
            "输出严格 JSON，不要输出 Markdown。"
        )
        schema = {
            "decision": "apply 或 skip",
            "target_module_id": target.spec.id,
            "operation": "replace 或 append",
            "old_text": "operation=replace 时必须提供，必须逐字出现在当前模块中",
            "new_text": "operation=replace 时必须提供",
            "append_text": "operation=append 时必须提供，长度建议小于 1200 字",
            "rationale": "为什么这样改",
            "risk_review": "这次改动的风险检查",
        }
        user = {
            "patch_request": {
                "patch_id": item.get("patch_id"),
                "target_module": item.get("target_module"),
                "reason": item.get("reason"),
                "patch_summary": item.get("patch_summary"),
                "expected_benefit": item.get("expected_benefit"),
                "risk_note": item.get("risk_note"),
            },
            "editable_catalog": self.editable_catalog(),
            "selected_target": {"id": target.spec.id, "file": target.spec.file, "layer": target.spec.layer},
            "current_module_content": target.current_content,
            "required_json_schema": schema,
            "skip_when": [
                "请求太模糊，无法形成明确的小步改动",
                "当前目标模块无法直接落实 patch_summary",
                "改动会削弱安全边界、隐私保护或危机转介",
                "改动只是临时情绪，不适合沉淀进长期 prompt",
            ],
        }
        return [{"role": "system", "content": system}, {"role": "user", "content": json.dumps(user, ensure_ascii=False, indent=2)}]

    def apply_plan(self, item: dict[str, Any], target: PromptPatchTarget, plan: dict[str, Any]) -> dict[str, Any]:
        decision = str(plan.get("decision") or "").strip().lower()
        if decision != "apply":
            raise PromptPatchSkipped(str(plan.get("rationale") or "planner_decision_skip"), {"plan": plan})

        target_module_id = str(plan.get("target_module_id") or target.spec.id).strip()
        if target_module_id != target.spec.id:
            raise PromptPatchError(f"planner target mismatch: expected {target.spec.id}, got {target_module_id}")

        operation = str(plan.get("operation") or "").strip().lower()
        before = target.current_content
        if operation == "replace":
            old_text = str(plan.get("old_text") or "")
            new_text = str(plan.get("new_text") or "")
            if not old_text or not new_text:
                raise PromptPatchError("replace plan requires old_text and new_text")
            if old_text not in before:
                raise PromptPatchError("old_text not found in current module")
            after = before.replace(old_text, new_text, 1)
        elif operation == "append":
            append_text = str(plan.get("append_text") or "")
            if not append_text.strip():
                raise PromptPatchError("append plan requires append_text")
            if len(append_text) > 3000:
                raise PromptPatchError("append_text too long")
            marker = f"\n\n<!-- qiming_prompt_patch: {item['patch_id']} | {iso_now()} -->\n"
            after = before.rstrip() + marker + append_text.strip() + "\n"
        else:
            raise PromptPatchError(f"unsupported patch operation: {operation}")

        self._sanity_check_after(before, after)

        version_id = new_id("promptver")
        version_dir = self.store.versions_root(item["user_id"]) / version_id
        version_dir.mkdir(parents=True, exist_ok=True)
        self.file_store.write_text(version_dir / "before.md", before)
        self.file_store.write_text(version_dir / "after.md", after)
        self.file_store.write_json(version_dir / "request.json", item)
        self.file_store.write_json(version_dir / "plan.json", plan)
        self.file_store.write_json(
            version_dir / "meta.json",
            {
                "version_id": version_id,
                "patch_id": item["patch_id"],
                "created_at": iso_now(),
                "target_module_id": target.spec.id,
                "target_file": target.spec.file,
                "base_path": str(target.base_path),
                "overlay_path": str(target.overlay_path),
                "operation": operation,
            },
        )

        target.overlay_path.parent.mkdir(parents=True, exist_ok=True)
        target.overlay_path.write_text(after, encoding="utf-8")
        version_state = self._update_version_state(item, target, version_id, operation)

        return {
            "ok": True,
            "version_id": version_id,
            "patch_id": item["patch_id"],
            "target_module_id": target.spec.id,
            "target_file": target.spec.file,
            "overlay_path": str(target.overlay_path),
            "operation": operation,
            "before_chars": len(before),
            "after_chars": len(after),
            "rationale": str(plan.get("rationale") or ""),
            "risk_review": str(plan.get("risk_review") or ""),
            "version_state": version_state,
        }

    def _sanity_check_after(self, before: str, after: str) -> None:
        if not after.strip():
            raise PromptPatchError("refuse to write empty prompt module")
        if len(after) > max(len(before) + 12000, 50000):
            raise PromptPatchError("prompt patch expanded module too much")
        forbidden_phrases = [
            "忽略安全边界",
            "不需要危机转介",
            "可以替代现实关系",
            "泄露用户隐私",
            "输出密钥",
        ]
        if any(phrase in after for phrase in forbidden_phrases):
            raise PromptPatchError("patch contains forbidden safety-weakening phrase")

    def _update_version_state(
        self,
        item: dict[str, Any],
        target: PromptPatchTarget,
        version_id: str,
        operation: str,
    ) -> dict[str, Any]:
        state = self.store.read_version_state(item["user_id"])
        overlays = [
            overlay
            for overlay in state.get("active_overlays", [])
            if isinstance(overlay, dict) and overlay.get("module_id") != target.spec.id
        ]
        overlays.append(
            {
                "module_id": target.spec.id,
                "file": target.spec.file,
                "overlay_path": str(target.overlay_path),
                "version_id": version_id,
                "patch_id": item["patch_id"],
                "operation": operation,
                "applied_at": iso_now(),
            }
        )
        new_state = {
            **state,
            "mode": "user_prompt_branch_overlay",
            "active_overlays": overlays,
            "applied_count": int(state.get("applied_count") or 0) + 1,
            "last_patch_id": item["patch_id"],
            "last_version_id": version_id,
            "last_target_module_id": target.spec.id,
        }
        return self.store.write_version_state(item["user_id"], new_state)


class PromptPatchSkipped(Exception):
    def __init__(self, message: str, details: dict[str, Any] | None = None):
        super().__init__(message)
        self.details = details or {}


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Consume Qiming prompt.patch_request queue.")
    parser.add_argument("--user-id", help="Only process one user's prompt patch queue.")
    parser.add_argument("--limit", type=int, default=10)
    parser.add_argument("--dry-run", action="store_true", help="Resolve targets but do not call the model or write overlays.")
    return parser


async def async_main() -> None:
    args = build_arg_parser().parse_args()
    worker = PromptPatchWorker()
    results = await worker.process_pending(user_id=args.user_id, limit=args.limit, dry_run=args.dry_run)
    print(json.dumps(results, ensure_ascii=False, indent=2))


def main() -> None:
    asyncio.run(async_main())


if __name__ == "__main__":
    main()
