"""Main chat service."""

from __future__ import annotations

import argparse
import hashlib
import json
import time
from typing import Any, Protocol

from qiming_core.chat.context_budget import ContextBudget, ContextBudgetManager, TokenEstimator
from qiming_core.chat.crisis_guard import CrisisGuard
from qiming_core.chat.preset import PresetService
from qiming_core.config.settings import load_settings
from qiming_core.model.json_repair import C0ParseResult, parse_c0_text
from qiming_core.model.messages import ModelMessage, attach_image_to_last_user_message, message_text, to_openai_compatible_messages
from qiming_core.model.openrouter_client import OpenRouterClient
from qiming_core.prompt.builder import PromptPackageBuilder
from qiming_core.prompt.runtime_blocks import RuntimeContext
from qiming_core.schemas.c0 import C0Response, ToolCall
from qiming_core.schemas.chat import ChatResponse
from qiming_core.schemas.tools import ToolStatus
from qiming_core.storage.conversation_store import ConversationStore
from qiming_core.storage.model_usage_store import ModelUsageStore
from qiming_core.storage.prompt_patch_store import PromptPatchStore
from qiming_core.tools.broker import ToolBroker


class ModelClient(Protocol):
    async def chat(self, messages: list[ModelMessage], *, call_context: dict[str, Any] | None = None) -> str:
        ...


class FakeModelClient:
    async def chat(self, messages: list[ModelMessage], *, call_context: dict[str, Any] | None = None) -> str:
        user_message = message_text(messages[-1]) if messages else ""
        reply = f"我在。你刚才说“{user_message}”，我先陪你把这会儿放慢一点。"
        return json.dumps(
            {
                "schema_version": "qiming.c0.v1",
                "final_reply_ready": True,
                "response_mode": "final",
                "ui_status": "正在整理刚才聊到的信息",
                "reply": reply,
                "segments": ["我在。", f"你刚才说“{user_message}”，我先陪你把这会儿放慢一点。"],
                "state_update": {
                    "relationship_stage_judge": "A",
                    "did_self_disclosure": False,
                    "memory_worth_saving": True,
                    "safety_level": "green",
                    "risk_flags": [],
                },
                "tool_calls": [
                    {
                        "tool_name": "memory.user_heartbeat",
                        "blocking": False,
                        "ui_status": "正在整理刚才聊到的信息",
                        "reason": "demo fake model marks message as memory-worthy",
                        "args": {},
                    }
                ],
                "prompt_patch_request": {
                    "requested": False,
                    "reason": "",
                    "target_module": "",
                    "patch_summary": "",
                    "expected_benefit": "",
                    "risk_note": "",
                },
            },
            ensure_ascii=False,
        )


class OpenRouterChatModelClient:
    def __init__(self, client: OpenRouterClient | None = None, usage_store: ModelUsageStore | None = None):
        self.client = client or OpenRouterClient()
        self.usage_store = usage_store or ModelUsageStore(self.client.settings.project_paths)

    async def chat(self, messages: list[ModelMessage], *, call_context: dict[str, Any] | None = None) -> str:
        started = time.perf_counter()
        try:
            response = await self.client.chat(
                messages=to_openai_compatible_messages(messages),
                temperature=0.7,
                max_tokens=self.client.settings.model_max_output_tokens,
                response_format={"type": "json_object"},
            )
        except Exception as exc:
            self.usage_store.append(
                provider_id=self.client.settings.provider_id,
                model=self.client.settings.qiming_model,
                usage={},
                latency_ms=round((time.perf_counter() - started) * 1000),
                call_context=call_context,
                status="failed",
                error=str(exc)[:1000],
            )
            raise
        usage = response.raw.get("usage") if isinstance(response.raw.get("usage"), dict) else {}
        self.usage_store.append(
            provider_id=self.client.settings.provider_id,
            model=response.model,
            usage=usage,
            latency_ms=round((time.perf_counter() - started) * 1000),
            call_context=call_context,
        )
        return response.content


class ChatService:
    MAX_TOOL_LOOP_STEPS = 3
    MAX_BLOCKING_TOOLS_PER_STEP = 3

    def __init__(
        self,
        conversation_store: ConversationStore | None = None,
        preset_service: PresetService | None = None,
        prompt_builder: PromptPackageBuilder | None = None,
        tool_broker: ToolBroker | None = None,
        model_client: ModelClient | None = None,
    ):
        self.conversation_store = conversation_store or ConversationStore()
        self.preset_service = preset_service or PresetService(self.conversation_store)
        self.prompt_builder = prompt_builder or PromptPackageBuilder()
        self.tool_broker = tool_broker or ToolBroker()
        self.model_client = model_client or FakeModelClient()
        self.prompt_patch_store = PromptPatchStore(self.conversation_store.paths)
        self.settings = load_settings(self.conversation_store.paths)
        self.context_budget_manager = ContextBudgetManager()
        self.token_estimator = TokenEstimator()
        self.crisis_guard = CrisisGuard()

    async def send_message(
        self,
        *,
        user_id: str,
        username: str,
        message: str,
        image: str | None = None,
        conversation_id: str | None = None,
    ) -> ChatResponse:
        message = message.strip() or "我发来了一张图片，请结合图片内容回应。"
        conversation_id = conversation_id or self.conversation_store.new_conversation_id()
        user_record = self.conversation_store.append_message(
            user_id=user_id,
            conversation_id=conversation_id,
            role="user",
            content=message,
            metadata={"image": image} if image else None,
        )

        preset = self.preset_service.compute(
            user_id,
            conversation_id,
            current_message_id=str(user_record["message_id"]),
        )
        runtime_context = RuntimeContext(
            user_id=user_id,
            username=username,
            preset=preset.to_dict(),
            user_memory=self._read_user_memory(user_id),
            qiming_global_memory=self._read_global_memory(),
            qiming_home_index={"note": "Qiming home can be explored by runtime.resolve_path and context.retrieve."},
            prompt_version_state={
                "active_manifest": "active_prompt_manifest.json",
                "self_modification_mode": "user_branch_overlay",
                "auto_apply_prompt_patch": True,
                **self.prompt_patch_store.read_version_state(user_id),
            },
        )

        candidates = self.conversation_store.read_recent_rounds(
            user_id,
            conversation_id,
            target_rounds=self.settings.context_target_recent_rounds + 1,
        )
        if candidates and candidates[-1]["role"] == "user" and candidates[-1]["content"] == message:
            candidates = candidates[:-1]
        system_content, _ = self.prompt_builder.build_system_content(runtime_context)
        context_selection = self.context_budget_manager.select_history(
            system_content=system_content,
            current_user_message=message,
            candidates=candidates,
            budget=ContextBudget.from_settings(self.settings),
        )
        prompt_result = self.prompt_builder.build_messages(
            current_user_message=message,
            runtime_context=runtime_context,
            recent_messages=list(context_selection.messages),
        )

        base_messages = attach_image_to_last_user_message([item.to_dict() for item in prompt_result.messages], image)
        crisis_assessment = self.crisis_guard.assess(message)
        if crisis_assessment.active:
            base_messages.insert(-1, {"role": "system", "content": self.crisis_guard.entry_instruction(crisis_assessment)})
        loop_result = await self._run_c1_tool_loop(
            base_messages=base_messages,
            user_id=user_id,
            conversation_id=conversation_id,
            turn_id=str(user_record["message_id"]),
            last_relationship_stage=preset.last_relationship_stage,
        )
        c0 = loop_result["final_parse"].c0
        c0, crisis_assessment, crisis_guard_applied = self.crisis_guard.enforce(message, c0)
        tool_statuses: list[ToolStatus] = loop_result["tool_statuses"]

        assistant_record = self.conversation_store.append_message(
            user_id=user_id,
            conversation_id=conversation_id,
            role="assistant",
            content=c0.reply,
            metadata={
                "segments": c0.segments,
                "state_update": c0.state_update.model_dump(),
                "raw_c0": c0.model_dump(),
                "first_pass_c0": loop_result["first_parse"].c0.model_dump(),
                "second_pass_raw_text": loop_result.get("second_pass_raw_text", ""),
                "parse_success": loop_result["first_parse"].parse_success,
                "repaired": loop_result["first_parse"].repaired,
                "second_pass_parse_success": loop_result.get("second_pass_parse_success"),
                "second_pass_repaired": loop_result.get("second_pass_repaired"),
                "tool_statuses": [status.model_dump() for status in tool_statuses],
                "tool_loop": loop_result["tool_loop"],
                "context_budget": context_selection.to_dict(),
                "crisis_guard": {
                    "applied": crisis_guard_applied,
                    "kind": crisis_assessment.kind,
                    "matched_signals": list(crisis_assessment.matched_signals),
                },
                "user_message_id": user_record["message_id"],
            },
        )

        return ChatResponse(
            conversation_id=conversation_id,
            message_id=assistant_record["message_id"],
            reply=c0.reply,
            segments=c0.segments,
            ui_status=c0.ui_status,
            state_update=c0.state_update,
            tool_statuses=tool_statuses,
            prompt_chars=prompt_result.system_char_count,
            context_budget=context_selection.to_dict(),
        )

    async def _run_c1_tool_loop(
        self,
        *,
        base_messages: list[ModelMessage],
        user_id: str,
        conversation_id: str,
        turn_id: str,
        last_relationship_stage: str,
    ) -> dict:
        messages = list(base_messages)
        raw_texts: list[str] = []
        parses: list[C0ParseResult] = []
        tool_statuses: list[ToolStatus] = []
        loop_records: list[dict] = []
        seen_blocking_signatures: set[str] = set()

        raw_text = await self._call_model(
            messages,
            user_id=user_id,
            conversation_id=conversation_id,
            turn_id=turn_id,
            phase="chat.initial",
            step=0,
        )
        parsed = parse_c0_text(raw_text, last_relationship_stage=last_relationship_stage)
        raw_texts.append(raw_text)
        parses.append(parsed)

        stop_reason = "final_ready"
        for step_index in range(self.MAX_TOOL_LOOP_STEPS):
            c0 = parsed.c0
            step_statuses = self._handle_nonblocking_tools(user_id=user_id, conversation_id=conversation_id, c0=c0)
            blocking_calls = [call for call in c0.tool_calls if call.blocking]

            if not blocking_calls:
                tool_statuses.extend(step_statuses)
                stop_reason = "final_ready" if c0.final_reply_ready else "no_blocking_tools"
                loop_records.append(
                    {
                        "step": step_index + 1,
                        "blocking_requested": 0,
                        "statuses": [status.model_dump() for status in step_statuses],
                        "stop_reason": stop_reason,
                    }
                )
                if not c0.final_reply_ready:
                    raw_text, parsed = await self._force_final(
                        messages=messages,
                        raw_text=raw_text,
                        tool_statuses=tool_statuses,
                        last_relationship_stage=last_relationship_stage,
                        stop_reason=stop_reason,
                        user_id=user_id,
                        conversation_id=conversation_id,
                        turn_id=turn_id,
                    )
                    raw_texts.append(raw_text)
                    parses.append(parsed)
                break

            blocking_statuses = self._execute_blocking_tools(
                user_id=user_id,
                conversation_id=conversation_id,
                calls=blocking_calls,
                seen_signatures=seen_blocking_signatures,
            )
            step_statuses.extend(blocking_statuses)
            tool_statuses.extend(step_statuses)
            loop_records.append(
                {
                    "step": step_index + 1,
                    "blocking_requested": len(blocking_calls),
                    "statuses": [status.model_dump() for status in step_statuses],
                    "stop_reason": "",
                }
            )

            if step_index >= self.MAX_TOOL_LOOP_STEPS - 1:
                stop_reason = "max_tool_loop_steps"
                raw_text, parsed = await self._force_final(
                    messages=messages,
                    raw_text=raw_text,
                    tool_statuses=tool_statuses,
                    last_relationship_stage=last_relationship_stage,
                    stop_reason=stop_reason,
                    user_id=user_id,
                    conversation_id=conversation_id,
                    turn_id=turn_id,
                )
                raw_texts.append(raw_text)
                parses.append(parsed)
                loop_records[-1]["stop_reason"] = stop_reason
                break

            if not self._has_actionable_tool_result(blocking_statuses):
                stop_reason = "no_actionable_tool_result"
                raw_text, parsed = await self._force_final(
                    messages=messages,
                    raw_text=raw_text,
                    tool_statuses=tool_statuses,
                    last_relationship_stage=last_relationship_stage,
                    stop_reason=stop_reason,
                    user_id=user_id,
                    conversation_id=conversation_id,
                    turn_id=turn_id,
                )
                raw_texts.append(raw_text)
                parses.append(parsed)
                loop_records[-1]["stop_reason"] = stop_reason
                break

            messages.append({"role": "assistant", "content": raw_text})
            messages.append(
                {
                    "role": "user",
                    "content": self._render_tool_followup_prompt(
                        blocking_statuses,
                        step=step_index + 1,
                        max_steps=self.MAX_TOOL_LOOP_STEPS,
                    ),
                }
            )
            raw_text = await self._call_model(
                messages,
                user_id=user_id,
                conversation_id=conversation_id,
                turn_id=turn_id,
                phase="chat.tool_followup",
                step=step_index + 1,
            )
            parsed = parse_c0_text(raw_text, last_relationship_stage=last_relationship_stage)
            raw_texts.append(raw_text)
            parses.append(parsed)
        else:
            stop_reason = "loop_exhausted"

        final_parse = parses[-1]
        return {
            "first_parse": parses[0],
            "final_parse": final_parse,
            "second_pass_raw_text": raw_texts[1] if len(raw_texts) > 1 else "",
            "second_pass_parse_success": parses[1].parse_success if len(parses) > 1 else None,
            "second_pass_repaired": parses[1].repaired if len(parses) > 1 else None,
            "tool_statuses": tool_statuses,
            "tool_loop": {"stop_reason": stop_reason, "iterations": loop_records},
        }

    def _handle_nonblocking_tools(self, *, user_id: str, conversation_id: str, c0: C0Response) -> list[ToolStatus]:
        statuses: list[ToolStatus] = []
        for call in c0.tool_calls:
            if not call.blocking:
                statuses.append(self.tool_broker.handle_tool_call(user_id=user_id, conversation_id=conversation_id, call=call))
        patch_status = self.tool_broker.handle_prompt_patch_request(user_id=user_id, conversation_id=conversation_id, c0=c0)
        if patch_status:
            statuses.append(patch_status)
        return statuses

    def _execute_blocking_tools(
        self,
        *,
        user_id: str,
        conversation_id: str,
        calls: list[ToolCall],
        seen_signatures: set[str],
    ) -> list[ToolStatus]:
        statuses: list[ToolStatus] = []
        for index, call in enumerate(calls):
            if index >= self.MAX_BLOCKING_TOOLS_PER_STEP:
                statuses.append(
                    ToolStatus(
                        tool_name=call.tool_name,
                        status="skipped",
                        ui_status=call.ui_status,
                        reason="too_many_blocking_tools_in_one_step",
                        result={"ok": False, "max_per_step": self.MAX_BLOCKING_TOOLS_PER_STEP},
                    )
                )
                continue

            signature = self._tool_signature(call)
            if signature in seen_signatures:
                statuses.append(
                    ToolStatus(
                        tool_name=call.tool_name,
                        status="skipped",
                        ui_status=call.ui_status,
                        reason="duplicate_blocking_tool_call",
                        result={"ok": False, "duplicate": True},
                    )
                )
                continue

            seen_signatures.add(signature)
            statuses.append(self.tool_broker.handle_tool_call(user_id=user_id, conversation_id=conversation_id, call=call))
        return statuses

    async def _force_final(
        self,
        *,
        messages: list[ModelMessage],
        raw_text: str,
        tool_statuses: list[ToolStatus],
        last_relationship_stage: str,
        stop_reason: str,
        user_id: str,
        conversation_id: str,
        turn_id: str,
    ) -> tuple[str, C0ParseResult]:
        final_messages = list(messages)
        final_messages.append({"role": "assistant", "content": raw_text})
        final_messages.append(
            {
                "role": "user",
                "content": self._render_force_final_prompt(tool_statuses, stop_reason=stop_reason),
            }
        )
        final_raw_text = await self._call_model(
            final_messages,
            user_id=user_id,
            conversation_id=conversation_id,
            turn_id=turn_id,
            phase="chat.force_final",
            step=self.MAX_TOOL_LOOP_STEPS,
        )
        final_parse = parse_c0_text(final_raw_text, last_relationship_stage=last_relationship_stage)
        return final_raw_text, final_parse

    async def _call_model(
        self,
        messages: list[ModelMessage],
        *,
        user_id: str,
        conversation_id: str,
        turn_id: str,
        phase: str,
        step: int,
    ) -> str:
        return await self.model_client.chat(
            messages,
            call_context={
                "user_id": user_id,
                "conversation_id": conversation_id,
                "turn_id": turn_id,
                "phase": phase,
                "step": step,
                "estimated_input_tokens": self.token_estimator.messages_tokens(messages),
            },
        )

    def _read_user_memory(self, user_id: str) -> str:
        path = self.conversation_store.user_root(user_id) / "memory" / "long_term_memory.md"
        if not path.exists():
            return "暂无长期记忆。"
        return path.read_text(encoding="utf-8", errors="replace")

    def _read_global_memory(self) -> str:
        path = self.conversation_store.paths.ai_global_root / "qiming_meta_memory.md"
        if not path.exists():
            return "暂无启明全局元记忆。"
        return path.read_text(encoding="utf-8", errors="replace")

    def _has_actionable_tool_result(self, statuses: list[ToolStatus]) -> bool:
        for status in statuses:
            if status.status == "completed":
                return True
            if status.status == "failed":
                return True
            result = status.result if isinstance(status.result, dict) else {}
            if any(key in result for key in ("content", "entries", "matches", "results", "paths", "path")):
                return True
        return False

    def _tool_signature(self, call: ToolCall) -> str:
        payload = json.dumps({"tool_name": call.tool_name, "args": call.args}, ensure_ascii=False, sort_keys=True, default=str)
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    def _render_tool_followup_prompt(self, tool_statuses: list[ToolStatus], *, step: int, max_steps: int) -> str:
        payload = [status.model_dump() for status in tool_statuses]
        return (
            "你刚刚请求的阻塞工具已经执行完毕。下面是工具结果。\n\n"
            "请基于这些结果继续 C1 循环：\n"
            "- 如果已经足够回答用户，输出 final_reply_ready=true、response_mode=\"final\" 的 C0 JSON。\n"
            "- 如果还缺一个关键事实，可以再请求新的 blocking 工具，但不要重复同一个工具和同一组参数。\n"
            f"- 当前是第 {step} 轮工具观察，最多 {max_steps} 轮；越接近上限越应该给出自然回复。\n"
            "- 只有确实会影响最终回复的查询才设为 blocking；后台整理、记忆、prompt patch 用非阻塞。\n\n"
            f"工具结果：\n{json.dumps(payload, ensure_ascii=False, indent=2)}"
        )

    def _render_force_final_prompt(self, tool_statuses: list[ToolStatus], *, stop_reason: str) -> str:
        payload = [status.model_dump() for status in tool_statuses]
        return (
            f"工具循环已经停止，原因：{stop_reason}。\n\n"
            "现在必须输出最终 C0 JSON：\n"
            "- final_reply_ready 必须为 true。\n"
            "- response_mode 必须为 \"final\"。\n"
            "- 不要再请求 blocking 工具。\n"
            "- 可以诚实说明工具没有找到、路径不确定或只能根据已有记忆推断，但不要伪造工具结果。\n\n"
            f"本轮已经得到的工具状态：\n{json.dumps(payload, ensure_ascii=False, indent=2)}"
        )


async def demo(message: str) -> None:
    service = ChatService()
    response = await service.send_message(user_id="demo_chat", username="demo_chat", message=message)
    print(response.model_dump_json(indent=2))


def main() -> None:
    parser = argparse.ArgumentParser(description="Run a fake-model chat loop demo.")
    parser.add_argument("--demo", required=True, help="Message for fake chat loop.")
    args = parser.parse_args()

    import asyncio

    asyncio.run(demo(args.demo))


if __name__ == "__main__":
    main()
