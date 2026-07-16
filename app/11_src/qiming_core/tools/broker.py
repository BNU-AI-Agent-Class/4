"""Tool broker for C0 tool calls."""

from __future__ import annotations

import threading
from typing import Any

from qiming_core.config.paths import ProjectPaths, get_project_paths
from qiming_core.schemas.c0 import C0Response, ToolCall
from qiming_core.schemas.tools import ToolStatus
from qiming_core.storage.jsonl_store import JsonlStore
from qiming_core.storage.prompt_patch_store import PromptPatchStore
from qiming_core.storage.tool_job_store import ToolJobStore
from qiming_core.tools.executors import ToolExecutionError, ToolExecutors
from qiming_core.tools.registry import ToolRegistry
from qiming_core.tools.safety import ToolSafetyReview
from qiming_core.tools.worker import ToolWorker
from qiming_core.utils.time import iso_now


class ToolBroker:
    def __init__(self, paths: ProjectPaths | None = None):
        self.paths = paths or get_project_paths()
        self.registry = ToolRegistry()
        self.safety = ToolSafetyReview()
        self.executors = ToolExecutors(self.paths)
        self.jsonl_store = JsonlStore()
        self.patch_store = PromptPatchStore(self.paths)
        self.job_store = ToolJobStore(self.paths)

    @property
    def log_path(self):
        path = self.paths.logs_root / "tool_calls.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        return path

    def _log(self, item: dict[str, Any]) -> None:
        self.jsonl_store.append(self.log_path, {"created_at": iso_now(), **item})

    def handle_after_c0(self, *, user_id: str, conversation_id: str, c0: C0Response) -> list[ToolStatus]:
        statuses: list[ToolStatus] = []
        for call in c0.tool_calls:
            statuses.append(self.handle_tool_call(user_id=user_id, conversation_id=conversation_id, call=call))

        patch_status = self.handle_prompt_patch_request(user_id=user_id, conversation_id=conversation_id, c0=c0)
        if patch_status:
            statuses.append(patch_status)
        return statuses

    def handle_prompt_patch_request(
        self,
        *,
        user_id: str,
        conversation_id: str,
        c0: C0Response,
    ) -> ToolStatus | None:
        patch = c0.prompt_patch_request
        if not patch.requested:
            return None

        item = self.patch_store.enqueue(
            user_id=user_id,
            conversation_id=conversation_id,
            request=patch.model_dump(),
        )
        status = ToolStatus(
            tool_name="prompt.patch_request",
            status="queued",
            ui_status="正在提交一次自我设定微调请求",
            reason="prompt_patch_request queued",
            result={"patch_id": item["patch_id"], "deduplicated": item.get("deduplicated", False)},
        )
        self._log(
            {
                "user_id": user_id,
                "conversation_id": conversation_id,
                "tool_name": "prompt.patch_request",
                "status": "queued",
                "args": patch.model_dump(),
                "result": status.result,
            }
        )
        return status

    def handle_tool_call(self, *, user_id: str, conversation_id: str, call: ToolCall) -> ToolStatus:
        definition = self.registry.get(call.tool_name)
        if not definition:
            status = ToolStatus(tool_name=call.tool_name, status="rejected", ui_status="", reason="unknown_tool")
            self._log_status(user_id, conversation_id, call, status)
            return status

        if call.blocking and not definition.supports_blocking:
            status = ToolStatus(tool_name=call.tool_name, status="rejected", ui_status=call.ui_status, reason="blocking_not_supported")
            self._log_status(user_id, conversation_id, call, status)
            return status

        if not call.blocking and not definition.supports_async:
            status = ToolStatus(tool_name=call.tool_name, status="rejected", ui_status=call.ui_status, reason="async_not_supported")
            self._log_status(user_id, conversation_id, call, status)
            return status

        decision = self.safety.review(call.tool_name, call.args)
        if not decision.allowed:
            status = ToolStatus(tool_name=call.tool_name, status="rejected", ui_status=call.ui_status, reason=decision.reason)
            self._log_status(user_id, conversation_id, call, status)
            return status

        if call.blocking:
            try:
                result = self.executors.execute_blocking(
                    call.tool_name,
                    call.args,
                    user_id=user_id,
                    conversation_id=conversation_id,
                )
                status = ToolStatus(
                    tool_name=call.tool_name,
                    status="completed",
                    ui_status=call.ui_status,
                    reason=call.reason,
                    result=result,
                )
            except (ToolExecutionError, Exception) as exc:
                status = ToolStatus(
                    tool_name=call.tool_name,
                    status="failed",
                    ui_status=call.ui_status,
                    reason=str(exc),
                    result={"ok": False, "error": str(exc)},
                )
        else:
            job = self.job_store.enqueue(
                user_id=user_id,
                conversation_id=conversation_id,
                tool_name=call.tool_name,
                args=call.args,
                ui_status=call.ui_status,
                reason=call.reason,
            )
            status = ToolStatus(
                tool_name=call.tool_name,
                status="queued",
                ui_status=call.ui_status,
                reason=call.reason,
                result={"queued": True, "job_id": job["job_id"]},
            )
            self._kick_async_worker()

        self._log_status(user_id, conversation_id, call, status)
        return status

    def _log_status(self, user_id: str, conversation_id: str, call: ToolCall, status: ToolStatus) -> None:
        self._log(
            {
                "user_id": user_id,
                "conversation_id": conversation_id,
                "tool_name": call.tool_name,
                "blocking": call.blocking,
                "args": call.args,
                "status": status.status,
                "reason": status.reason,
                "result": status.result,
            }
        )

    def _kick_async_worker(self) -> None:
        def _run() -> None:
            try:
                ToolWorker(self.paths).process_pending(limit=5)
            except Exception as exc:
                self._log({"tool_name": "tool_worker", "status": "failed", "reason": str(exc)})

        thread = threading.Thread(target=_run, daemon=True)
        thread.start()


def main() -> None:
    from qiming_core.schemas.c0 import C0Response

    c0 = C0Response.model_validate(
        {
            "reply": "I am here.",
            "segments": ["I am here."],
            "tool_calls": [
                {
                    "tool_name": "memory.user_heartbeat",
                    "blocking": False,
                    "ui_status": "整理刚才聊到的信息",
                    "reason": "demo",
                    "args": {},
                }
            ],
            "prompt_patch_request": {
                "requested": True,
                "target_module": "chat.subjective_boundary",
                "reason": "demo",
                "patch_summary": "demo",
                "expected_benefit": "demo",
                "risk_note": "demo",
            },
        }
    )
    statuses = ToolBroker().handle_after_c0(user_id="demo_tool", conversation_id="conv_demo", c0=c0)
    for status in statuses:
        print(status.model_dump())


if __name__ == "__main__":
    main()
