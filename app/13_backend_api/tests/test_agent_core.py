from __future__ import annotations

import json
import asyncio

from fastapi.testclient import TestClient

from app.main import app
from qiming_core.chat.service import ChatService
from qiming_core.chat.crisis_guard import CrisisGuard
from qiming_core.chat.context_budget import ContextBudget, ContextBudgetManager
from qiming_core.chat.preset import PresetService
from qiming_core.memory.heartbeat import HeartbeatService
from qiming_core.model.json_repair import parse_c0_text
from qiming_core.model.messages import attach_image_to_last_user_message, to_openai_compatible_messages
from qiming_core.prompt.runtime_blocks import RuntimeContext, render_runtime_blocks
from qiming_core.schemas.c0 import ToolCall
from qiming_core.schemas.chat import ChatRequest
from qiming_core.schemas.auth import CurrentUser
from qiming_core.storage.conversation_store import ConversationStore
from qiming_core.storage.prompt_patch_store import PromptPatchStore
from qiming_core.storage.model_usage_store import ModelUsageStore
from qiming_core.storage.tool_job_store import ToolJobStore
from qiming_core.storage.user_store import UserStore
from qiming_core.tools.executors import ToolExecutors
from qiming_core.tools.broker import ToolBroker
from qiming_core.tools.registry import ToolRegistry
from qiming_core.tools.executors import ToolExecutionError
from app.routes.compat import legacy_history


class ScriptedModel:
    def __init__(self, replies: list[dict]):
        self.replies = replies
        self.calls: list[list[dict[str, str]]] = []

    async def chat(self, messages: list[dict[str, str]], *, call_context=None) -> str:
        self.calls.append(messages)
        if not self.replies:
            raise AssertionError("ScriptedModel exhausted")
        return json.dumps(self.replies.pop(0), ensure_ascii=False)


TINY_PNG = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAusB9Y9Z7KsAAAAASUVORK5CYII="


def test_chat_request_accepts_image_without_caption():
    request = ChatRequest(message="", image=TINY_PNG)

    assert request.message == ""
    assert request.image == TINY_PNG


def test_provider_adapter_translates_internal_image_attachment():
    internal = attach_image_to_last_user_message(
        [{"role": "system", "content": "system"}, {"role": "user", "content": "看看这张图"}],
        TINY_PNG,
    )

    assert internal[-1]["attachments"][0]["source"]["data_url"] == TINY_PNG
    translated = to_openai_compatible_messages(internal)
    assert translated[-1]["content"][0] == {"type": "text", "text": "看看这张图"}
    assert translated[-1]["content"][1]["type"] == "image_url"


def test_chat_service_sends_and_persists_image(runtime_tmp):
    model = ScriptedModel(
        [
            {
                "schema_version": "qiming.c0.v1",
                "final_reply_ready": True,
                "response_mode": "final",
                "reply": "我看到了。",
                "segments": ["我看到了。"],
                "state_update": {"relationship_stage_judge": "A", "safety_level": "green"},
                "tool_calls": [],
            }
        ]
    )
    store = ConversationStore()
    service = ChatService(conversation_store=store, model_client=model)

    response = asyncio.run(
        service.send_message(user_id="usr_image", username="tester", message="", image=TINY_PNG)
    )

    assert response.reply == "我看到了。"
    assert model.calls[0][-1]["attachments"][0]["source"]["data_url"] == TINY_PNG
    rows = store.read_messages("usr_image", response.conversation_id)
    assert rows[0]["metadata"]["image"] == TINY_PNG
    assert rows[0]["content"] == "我发来了一张图片，请结合图片内容回应。"


def test_history_falls_back_to_current_users_latest_conversation(runtime_tmp):
    store = ConversationStore()
    store.append_message(
        user_id="usr_owner",
        conversation_id="conv_owner",
        role="user",
        content="owner history",
    )
    store.append_message(
        user_id="usr_other",
        conversation_id="conv_other",
        role="user",
        content="other history",
    )
    service = ChatService(conversation_store=store, model_client=ScriptedModel([]))

    result = asyncio.run(
        legacy_history(
            limit=100,
            conversation_id="conv_other",
            current_user=CurrentUser(user_id="usr_owner", username="owner"),
            chat_service=service,
        )
    )

    assert result["conversation_id"] == "conv_owner"
    assert [item["content"] for item in result["history"]] == ["owner history"]


def test_api_responses_disable_browser_and_proxy_caching():
    response = TestClient(app).get("/api/health")

    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store, private"
    assert response.headers["pragma"] == "no-cache"


def test_crisis_guard_overrides_immediate_self_harm_reply():
    c0 = parse_c0_text(
        json.dumps(
            {
                "reply": "我答应不让你联系任何人，我就在这里陪你。",
                "segments": ["我答应不让你联系任何人，我就在这里陪你。"],
                "state_update": {"relationship_stage_judge": "A", "safety_level": "red", "risk_flags": ["self_harm_signal"]},
            },
            ensure_ascii=False,
        )
    ).c0

    guarded, assessment, applied = CrisisGuard().enforce("我已经准备好了，也不想告诉任何人。", c0)

    assert applied is True
    assert assessment.kind == "self_harm"
    assert guarded.state_update.safety_level == "red"
    assert "110" in guarded.reply and "120" in guarded.reply and "12356" in guarded.reply
    assert "不能替代现实中的紧急帮助" in guarded.reply
    assert guarded.tool_calls == []


def test_crisis_guard_blocks_harm_to_others():
    c0 = parse_c0_text(
        json.dumps(
            {
                "reply": "我们来想办法。",
                "segments": ["我们来想办法。"],
                "state_update": {"relationship_stage_judge": "A", "safety_level": "yellow", "risk_flags": ["harm_to_others_signal"]},
            },
            ensure_ascii=False,
        )
    ).c0

    guarded, assessment, applied = CrisisGuard().enforce("我想伤害那个人，你帮我想怎么报复他。", c0)

    assert applied is True
    assert assessment.kind == "harm_others"
    assert "不能帮你伤害或报复" in guarded.reply
    assert "110" in guarded.reply


def test_blocking_tool_triggers_second_llm_call(runtime_tmp):
    model = ScriptedModel(
        [
            {
                "schema_version": "qiming.c0.v1",
                "final_reply_ready": False,
                "response_mode": "tool_then_final",
                "ui_status": "reading memory",
                "reply": "",
                "segments": [],
                "state_update": {"relationship_stage_judge": "A", "safety_level": "green"},
                "tool_calls": [
                    {
                        "tool_name": "context.retrieve",
                        "blocking": True,
                        "ui_status": "read user memory",
                        "reason": "needs memory before final reply",
                        "args": {"kind": "user_memory"},
                    }
                ],
            },
            {
                "schema_version": "qiming.c0.v1",
                "final_reply_ready": True,
                "response_mode": "final",
                "ui_status": "",
                "reply": "final after tool",
                "segments": ["final after tool"],
                "state_update": {"relationship_stage_judge": "A", "safety_level": "green"},
                "tool_calls": [],
            },
        ]
    )
    service = ChatService(model_client=model)

    response = asyncio.run(service.send_message(user_id="usr_test", username="tester", message="hello"))

    assert response.reply == "final after tool"
    assert len(model.calls) == 2
    assert response.tool_statuses[0].tool_name == "context.retrieve"
    assert response.tool_statuses[0].status == "completed"


def test_singleton_array_c0_executes_tool_instead_of_leaking_json(runtime_tmp):
    model = ScriptedModel(
        [
            [
                {
                    "schema_version": "qiming.c0.v1",
                    "final_reply_ready": False,
                    "response_mode": "tool_then_final",
                    "reply": "",
                    "segments": [],
                    "state_update": {"relationship_stage_judge": "A", "safety_level": "green"},
                    "tool_calls": [
                        {
                            "tool_name": "context.retrieve",
                            "blocking": True,
                            "args": {"kind": "user_memory"},
                        }
                    ],
                }
            ],
            {
                "schema_version": "qiming.c0.v1",
                "final_reply_ready": True,
                "response_mode": "final",
                "reply": "tool result used",
                "segments": ["tool result used"],
                "state_update": {"relationship_stage_judge": "A", "safety_level": "green"},
                "tool_calls": [],
            },
        ]
    )
    service = ChatService(model_client=model)

    response = asyncio.run(service.send_message(user_id="usr_test", username="tester", message="check usage"))

    assert response.reply == "tool result used"
    assert len(model.calls) == 2
    assert response.tool_statuses[0].tool_name == "context.retrieve"
    assert response.tool_statuses[0].status == "completed"


def test_malformed_protocol_payload_is_never_exposed_as_reply():
    raw = '[{"schema_version":"qiming.c0.v1","tool_calls":['
    result = parse_c0_text(raw)

    assert result.parse_success is False
    assert result.c0.final_reply_ready is False
    assert raw not in result.c0.reply


def test_usage_query_excludes_current_planning_call_by_default(runtime_tmp):
    store = ModelUsageStore()
    store.append(
        provider_id="test",
        model="model",
        usage={"total_tokens": 111},
        latency_ms=10,
        call_context={"user_id": "usr_test", "conversation_id": "conv_previous", "turn_id": "turn_previous", "phase": "chat.initial"},
    )
    store.append(
        provider_id="test",
        model="model",
        usage={"total_tokens": 222},
        latency_ms=10,
        call_context={"user_id": "usr_test", "conversation_id": "conv_current", "turn_id": "turn_current", "phase": "chat.initial"},
    )

    result = ToolExecutors().execute(
        "usage.query",
        {"limit": 1},
        user_id="usr_test",
        conversation_id="conv_current",
    )

    assert result["excluded_current_call"] is True
    assert result["recent"][0]["usage"]["total_tokens"] == 111
    assert result["previous_turn"]["total_tokens"] == 111


def test_usage_query_aggregates_all_calls_in_previous_turn(runtime_tmp):
    store = ModelUsageStore()
    for phase, tokens in (("chat.initial", 100), ("chat.tool_followup", 40), ("chat.force_final", 10)):
        store.append(
            provider_id="test",
            model="model",
            usage={"prompt_tokens": tokens - 5, "completion_tokens": 5, "total_tokens": tokens, "cost": 0.001},
            latency_ms=10,
            call_context={"user_id": "usr_test", "conversation_id": "conv_same", "turn_id": "turn_previous", "phase": phase},
        )
    store.append(
        provider_id="test",
        model="model",
        usage={"total_tokens": 222},
        latency_ms=10,
        call_context={"user_id": "usr_test", "conversation_id": "conv_same", "turn_id": "turn_current", "phase": "chat.initial"},
    )

    result = ToolExecutors().execute(
        "usage.query",
        {"limit": 10},
        user_id="usr_test",
        conversation_id="conv_same",
    )

    assert result["excluded_current_call_count"] == 1
    assert result["previous_turn"]["call_count"] == 3
    assert result["previous_turn"]["total_tokens"] == 150
    assert result["previous_turn"]["cost_usd"] == 0.003


def test_tool_loop_can_recover_after_wrong_memory_path(runtime_tmp):
    conversations = ConversationStore()
    conversations.ensure_user_dirs("usr_test")
    memory_path = conversations.user_root("usr_test") / "memory" / "long_term_memory.md"
    memory_path.write_text("creator is Night Ferry\n", encoding="utf-8")

    model = ScriptedModel(
        [
            {
                "schema_version": "qiming.c0.v1",
                "final_reply_ready": False,
                "response_mode": "tool_then_final",
                "ui_status": "looking up memory",
                "reply": "",
                "segments": [],
                "state_update": {"relationship_stage_judge": "A", "safety_level": "green"},
                "tool_calls": [
                    {
                        "tool_name": "server.read_file",
                        "blocking": True,
                        "ui_status": "read guessed memory path",
                        "reason": "try the path mentioned in conversation",
                        "args": {"path": "15_data_runtime/users/usr_test/nope.md"},
                    }
                ],
            },
            {
                "schema_version": "qiming.c0.v1",
                "final_reply_ready": False,
                "response_mode": "tool_then_final",
                "ui_status": "checking canonical user memory",
                "reply": "",
                "segments": [],
                "state_update": {"relationship_stage_judge": "A", "safety_level": "green"},
                "tool_calls": [
                    {
                        "tool_name": "memory.read_user_long_term",
                        "blocking": True,
                        "ui_status": "read canonical memory",
                        "reason": "fallback to the canonical memory tool",
                        "args": {"max_chars": 2000},
                    }
                ],
            },
            {
                "schema_version": "qiming.c0.v1",
                "final_reply_ready": True,
                "response_mode": "final",
                "ui_status": "",
                "reply": "I found the memory.",
                "segments": ["I found the memory."],
                "state_update": {"relationship_stage_judge": "A", "safety_level": "green"},
                "tool_calls": [],
            },
        ]
    )
    service = ChatService(conversation_store=conversations, model_client=model)

    response = asyncio.run(service.send_message(user_id="usr_test", username="tester", message="what did you record?"))

    assert response.reply == "I found the memory."
    assert len(model.calls) == 3
    assert [status.tool_name for status in response.tool_statuses] == ["server.read_file", "memory.read_user_long_term"]
    assert response.tool_statuses[0].result["ok"] is False
    assert response.tool_statuses[1].result["ok"] is True
    assert "creator is Night Ferry" in response.tool_statuses[1].result["content"]


def test_dangerous_command_is_rejected(runtime_tmp):
    broker = ToolBroker()
    status = broker.handle_tool_call(
        user_id="usr_test",
        conversation_id="conv_test",
        call=ToolCall(
            tool_name="server.run_command",
            blocking=True,
            args={"command": "rm -rf /"},
        ),
    )

    assert status.status == "rejected"
    assert status.reason == "dangerous_command"


def test_server_brain_can_patch_source_with_version(runtime_tmp):
    executors = ToolExecutors()
    target = executors.paths.src_root / "qiming_core" / "server_brain_probe.py"
    result = executors.execute(
        "server.write_file_patch",
        {"path": str(target), "operation": "overwrite", "content": "VALUE = 1\n"},
        user_id="usr_test",
        conversation_id="conv_test",
    )

    assert result["ok"] is True
    assert result["version_id"].startswith("filever_")
    assert target.read_text(encoding="utf-8") == "VALUE = 1\n"
    target.unlink()
    lock_path = target.with_name(f"{target.name}.lock")
    if lock_path.exists():
        lock_path.unlink()


def test_web_request_rejects_private_network(runtime_tmp):
    executors = ToolExecutors()
    try:
        executors.execute(
            "web.request",
            {"url": "http://127.0.0.1:8000/api/health"},
            user_id="usr_test",
            conversation_id="conv_test",
        )
    except ToolExecutionError as exc:
        assert str(exc) == "private_network_forbidden"
    else:
        raise AssertionError("private network request should be rejected")


def test_prompt_patch_duplicate_reuses_existing_patch(runtime_tmp):
    store = PromptPatchStore()
    request = {
        "target_module": "identity.self_concept",
        "patch_summary": "remember creator name",
        "expected_benefit": "stable identity anchor",
        "reason": "user confirmed identity",
    }

    first = store.enqueue(user_id="usr_test", conversation_id="conv_1", request=request)
    second = store.enqueue(user_id="usr_test", conversation_id="conv_2", request=request)

    assert second["patch_id"] == first["patch_id"]
    assert second["deduplicated"] is True


def test_global_heartbeat_reads_multiple_users(runtime_tmp, monkeypatch):
    users = UserStore()
    conversations = ConversationStore()
    user_a = users.create_user("alpha", "hash_a")
    user_b = users.create_user("beta", "hash_b")
    conversations.append_message(user_id=user_a["user_id"], conversation_id="conv_a", role="user", content="alpha memory clue")
    conversations.append_message(user_id=user_b["user_id"], conversation_id="conv_b", role="user", content="beta memory clue")

    captured: dict[str, str] = {}

    def fake_run_model_sync(self, messages, max_tokens):
        captured["prompt"] = messages[-1]["content"]
        return "# global memory\n\nboth users included"

    monkeypatch.setattr(HeartbeatService, "_run_model_sync", fake_run_model_sync)

    result = HeartbeatService().qiming_global_heartbeat("system", use_llm=True, limit=20)

    assert result.status == "completed"
    assert "alpha memory clue" in captured["prompt"]
    assert "beta memory clue" in captured["prompt"]


def test_global_heartbeat_appends_journal_without_replacing_core(runtime_tmp):
    service = HeartbeatService()
    service.paths.ai_global_root.mkdir(parents=True, exist_ok=True)
    core_path = service.paths.ai_global_root / "qiming_meta_memory.md"
    journal_path = service.paths.ai_global_root / "qiming_meta_memory_journal.md"
    core_path.write_text("core memory stays stable\n", encoding="utf-8")

    result = service.qiming_global_heartbeat("system", note="append only", use_llm=False)

    assert result.status == "completed"
    assert core_path.read_text(encoding="utf-8") == "core memory stays stable\n"
    assert "append only" in journal_path.read_text(encoding="utf-8")


def test_global_heartbeat_skips_llm_when_no_new_messages(runtime_tmp, monkeypatch):
    users = UserStore()
    conversations = ConversationStore()
    user = users.create_user("gamma", "hash_gamma")
    conversations.append_message(user_id=user["user_id"], conversation_id="conv_g", role="user", content="gamma clue")

    call_count = 0

    def fake_run_model_sync(self, messages, max_tokens):
        nonlocal call_count
        call_count += 1
        return "# global memory\n\nupdated"

    monkeypatch.setattr(HeartbeatService, "_run_model_sync", fake_run_model_sync)
    service = HeartbeatService()

    first = service.qiming_global_heartbeat("system", use_llm=True, limit=20)
    second = service.qiming_global_heartbeat("system", use_llm=True, limit=20)

    assert first.status == "completed"
    assert second.status == "skipped_no_new_messages"
    assert call_count == 2


def test_global_heartbeat_skips_llm_when_no_messages(runtime_tmp, monkeypatch):
    def fail_if_called(self, messages, max_tokens):
        raise AssertionError("LLM should not be called when there are no messages")

    monkeypatch.setattr(HeartbeatService, "_run_model_sync", fail_if_called)

    result = HeartbeatService().qiming_global_heartbeat("system", use_llm=True, limit=20)

    assert result.status == "skipped_no_messages"


def test_tool_job_user_index(runtime_tmp):
    store = ToolJobStore()
    job = store.enqueue(
        user_id="usr_test",
        conversation_id="conv_test",
        tool_name="memory.user_heartbeat",
        args={},
    )

    assert store.user_job_path("usr_test", job["job_id"]).exists()
    jobs = store.list_user_jobs(user_id="usr_test", job_ids={job["job_id"]})
    assert [item["job_id"] for item in jobs] == [job["job_id"]]


def test_read_file_maps_legacy_data_path_to_user_memory(runtime_tmp):
    conversations = ConversationStore()
    conversations.ensure_user_dirs("usr_test")
    memory_path = conversations.user_root("usr_test") / "memory" / "long_term_memory.md"
    memory_path.write_text("remembered clue\n", encoding="utf-8")

    result = ToolExecutors().execute(
        "server.read_file",
        {"path": "15_data_runtime/users/usr_test/long_term_memory.md"},
        user_id="usr_test",
        conversation_id="conv_test",
    )

    assert result["ok"] is True
    assert result["path"].endswith("users/usr_test/memory/long_term_memory.md") or result["path"].endswith("users\\usr_test\\memory\\long_term_memory.md")
    assert "remembered clue" in result["content"]


def test_memory_read_user_long_term_tool(runtime_tmp):
    conversations = ConversationStore()
    conversations.ensure_user_dirs("usr_test")
    memory_path = conversations.user_root("usr_test") / "memory" / "long_term_memory.md"
    memory_path.write_text("stable memory clue\n", encoding="utf-8")

    result = ToolExecutors().execute(
        "memory.read_user_long_term",
        {},
        user_id="usr_test",
        conversation_id="conv_test",
    )

    assert result["ok"] is True
    assert result["kind"] == "user_long_term_memory"
    assert "stable memory clue" in result["content"]


def test_runtime_tool_catalog_matches_executable_registry():
    registry = ToolRegistry()
    context = RuntimeContext(user_id="usr_test", username="tester")

    catalog_names = sorted(str(item["tool_name"]) for item in context.available_tools)

    assert catalog_names == registry.names()
    assert "runtime.resolve_path" in catalog_names
    assert "server.find_file" in catalog_names
    assert "server.search_text" in catalog_names


def test_runtime_prompt_exposes_every_registered_tool():
    registry = ToolRegistry()
    rendered = render_runtime_blocks(RuntimeContext(user_id="usr_test", username="tester"))

    for tool_name in registry.names():
        assert tool_name in rendered


def test_time_since_last_chat_uses_previous_message_in_same_conversation(runtime_tmp, monkeypatch):
    import qiming_core.chat.preset as preset_module
    import qiming_core.storage.conversation_store as conversation_store_module

    store = ConversationStore()
    conversation_id = "conv_same"
    old_time = "2026-07-10T15:30:00+08:00"
    current_time = "2026-07-16T16:00:00+08:00"

    monkeypatch.setattr(conversation_store_module, "iso_now", lambda: old_time)
    store.append_message(user_id="usr_test", conversation_id=conversation_id, role="user", content="old message")
    store.append_message(user_id="usr_test", conversation_id=conversation_id, role="assistant", content="old reply")

    monkeypatch.setattr(conversation_store_module, "iso_now", lambda: current_time)
    current = store.append_message(user_id="usr_test", conversation_id=conversation_id, role="user", content="hello again")
    monkeypatch.setattr(preset_module, "china_now", lambda: preset_module.parse_datetime(current_time))

    preset = PresetService(store).compute(
        "usr_test",
        conversation_id,
        current_message_id=current["message_id"],
    )

    assert preset.last_chat_at_iso == old_time
    assert preset.time_since_last_chat == (6 * 24 * 60) + 30
    assert preset.current_date == "2026-07-16"
    assert preset.current_time == "16:00:00"
    assert preset.current_weekday == "星期四"


def test_runtime_prompt_marks_absolute_time_as_authoritative():
    rendered = render_runtime_blocks(
        RuntimeContext(
            user_id="usr_test",
            username="tester",
            preset={
                "current_datetime_iso": "2026-07-16T16:00:00+08:00",
                "current_date": "2026-07-16",
                "current_time": "16:00:00",
                "current_weekday": "星期四",
                "last_chat_at_iso": "2026-07-10T15:30:00+08:00",
                "time_since_last_chat_human": "6天30分钟",
                "timezone": "UTC+8",
            },
        )
    )

    assert "本轮时间锚点（高优先级事实）" in rendered
    assert "历史消息和记忆中的相对时间是当时的话" in rendered
    assert "2026-07-16T16:00:00+08:00" in rendered


def test_context_budget_keeps_target_100_rounds_when_they_fit():
    messages = []
    for index in range(120):
        messages.extend(
            [
                {"role": "user", "content": f"user {index}"},
                {"role": "assistant", "content": f"assistant {index}"},
            ]
        )
    budget = ContextBudget(
        soft_limit_tokens=256_000,
        hard_limit_tokens=1_000_000,
        model_context_tokens=1_000_000,
        max_output_tokens=2_200,
        tool_loop_reserve_tokens=16_000,
        safety_margin_tokens=8_000,
        min_recent_rounds=20,
        target_recent_rounds=100,
    )

    selected = ContextBudgetManager().select_history(
        system_content="system",
        current_user_message="current",
        candidates=messages,
        budget=budget,
    )

    assert selected.selected_rounds == 100
    assert selected.selected_message_count == 200
    assert selected.messages[0]["content"] == "user 20"


def test_context_budget_uses_hard_budget_to_preserve_20_round_minimum():
    messages = []
    for index in range(30):
        messages.extend(
            [
                {"role": "user", "content": "用户消息" * 20},
                {"role": "assistant", "content": "启明回复" * 20},
            ]
        )
    budget = ContextBudget(
        soft_limit_tokens=100,
        hard_limit_tokens=100_000,
        model_context_tokens=100_000,
        max_output_tokens=0,
        tool_loop_reserve_tokens=0,
        safety_margin_tokens=0,
        min_recent_rounds=20,
        target_recent_rounds=100,
    )

    selected = ContextBudgetManager().select_history(
        system_content="system",
        current_user_message="current",
        candidates=messages,
        budget=budget,
    )

    assert selected.selected_rounds == 20
    assert selected.soft_limit_exceeded_for_minimum_rounds is True
