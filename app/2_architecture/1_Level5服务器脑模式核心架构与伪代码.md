# 1 Level 5 服务器脑模式核心架构与伪代码

创建时间：2026-07-09  
状态：v0.1 草案  
目标：把启明 Agent Core 的第一版运行方式说清楚，重点是 JSON 协议、toolbox、subagent 队列、qiming_home 信息取用、以及正式输出前的多步思考。

## 1. 当前取舍

这版不做完整自动回归测试。

先实现：

- Level 5 服务器脑模式的最小子集；
- 系统提示词中规定结构化 JSON 输出；
- 后端解析 JSON；
- 根据 JSON 调用工具；
- 工具可以读写启明的家、用户记忆、prompt 分支；
- subagent 可以接收主模型给出的任务提示词；
- prompt patch 可以自动写入，但先经过自动安全检查；
- 每次工具调用、patch、版本变化都写日志。

后移：

- 完整自动回归测试；
- 前端复杂管理；
- 登录系统；
- 向量数据库；
- 让启明创建新工具；
- 任意 shell 权限。

## 2. 核心架构一句话

> 启明每轮不是直接输出 reply，而是先输出一个结构化 action JSON；后端根据 action 决定是否调用工具/子代理；工具结果再回填给模型；循环若干次后，启明输出 final_reply JSON。

这就是把 Day2 C0-C5 变成启明版本：

- C0：JSON 协议；
- C1：toolbox；
- C2：todo；
- C3：subagent；
- C4：heartbeat/记忆整理；
- C5：guard。

## 3. 两类模型输出

### 3.1 Action JSON

用于正式回复前的内部动作。

```json
{
  "type": "agent_action",
  "thought_summary": "我需要先看一下这个用户最近的记忆和当前 prompt 版本。",
  "todo": [
    "读取用户长期记忆",
    "读取当前 prompt 分支版本",
    "判断是否需要修改风格",
    "生成回复"
  ],
  "tool_calls": [
    {
      "tool_name": "read_user_long_term_memory",
      "arguments": {
        "user_id": "test_user"
      }
    },
    {
      "tool_name": "read_prompt_history",
      "arguments": {
        "user_id": "test_user",
        "limit": 3
      }
    }
  ],
  "subagent_calls": [],
  "should_continue": true
}
```

### 3.2 Final Reply JSON

用于最终返回用户。

沿用 V10：

```json
{
  "relationship_stage_judge": "A",
  "did_self_disclosure": false,
  "reply": "……",
  "segments": ["……"]
}
```

后端判断：

- 如果 `type = agent_action`：执行工具并继续循环；
- 如果包含 `reply/segments/relationship_stage_judge/did_self_disclosure`：结束循环，返回用户；
- 如果 JSON 不合法：进入 repair。

## 4. Tool Call 结构

工具调用统一结构：

```json
{
  "tool_name": "apply_prompt_patch",
  "arguments": {
    "user_id": "test_user",
    "target_section": "模块二/工具性问题处理",
    "reason": "用户反馈不喜欢工具性回答后附带太多情绪追问。",
    "patch_text": "……"
  }
}
```

工具返回统一结构：

```json
{
  "tool_name": "apply_prompt_patch",
  "ok": true,
  "result": {
    "new_version": "test_user_prompt_v004",
    "changelog_entry": "减少工具性问题后的追问强度。"
  },
  "error": null
}
```

失败：

```json
{
  "tool_name": "apply_prompt_patch",
  "ok": false,
  "result": null,
  "error": {
    "code": "SAFETY_CHECK_FAILED",
    "message": "patch 试图删除不替代现实关系的边界。"
  }
}
```

## 5. Subagent Call 结构

主模型可以请求子代理。

```json
{
  "subagent_name": "prompt_self_editor",
  "task_prompt": "请根据 test_user 最近 20 轮聊天和风格反馈，提出一个最小 prompt patch。不要修改安全底线和 JSON 输出契约。",
  "inputs": {
    "user_id": "test_user",
    "recent_chat_window": 20,
    "target_scope": "chat_style"
  }
}
```

子代理返回：

```json
{
  "subagent_name": "prompt_self_editor",
  "ok": true,
  "result": {
    "need_patch": true,
    "target_section": "模块二/工具性问题处理",
    "reason": "用户多次反馈希望工具问题直接回答。",
    "patch_text": "……",
    "risk_level": "low"
  }
}
```

## 6. Toolbox 第一版

第一版工具不追求多，先覆盖主线。

### 6.1 读取类工具

- `read_qiming_home_index`
- `read_current_prompt`
- `read_prompt_history`
- `read_user_long_term_memory`
- `read_global_qiming_memory`
- `read_recent_chat`
- `read_failure_museum`
- `read_current_mind_state`

### 6.2 写入类工具

- `write_user_long_term_memory`
- `write_global_qiming_memory`
- `write_diary`
- `write_dream`
- `write_failure_case`
- `write_prompt_patch`
- `update_mind_state`

### 6.3 prompt 版本工具

- `apply_prompt_patch`
- `validate_prompt_patch`
- `commit_prompt_version`
- `rollback_prompt_version`
- `compare_prompt_versions`

### 6.4 heartbeat 工具

- `run_user_heartbeat`
- `run_global_heartbeat`
- `run_dream_simulation`

### 6.5 安全工具

- `prompt_patch_safety_check`
- `json_contract_check`
- `forbidden_section_check`
- `privacy_leak_check`

## 7. qiming_home 怎么进入上下文

不建议每轮把整个 qiming_home 全塞进 prompt。

原因：

- 太长；
- 噪声太多；
- 容易污染当前对话；
- 容易让启明沉迷自我资料而忘记用户。

更好的方式是：

### 7.1 默认注入一个 Home Index

每轮默认只注入：

```json
{
  "current_prompt_version": "test_user_prompt_v003",
  "recent_prompt_changes": [
    "减少工具性问题后的追问。",
    "深夜场景下更少给建议。"
  ],
  "available_rooms": [
    "room_memory",
    "room_diary",
    "room_dreams",
    "room_failures",
    "room_versions",
    "room_tools",
    "room_status"
  ],
  "current_mind_state": {
    "dominant_focus": "减少说教感，保持边界"
  }
}
```

### 7.2 让启明通过工具自由取用

正式输出前，启明可以先决定：

- 要不要读用户长期记忆；
- 要不要看 prompt 历史；
- 要不要看失败博物馆；
- 要不要读全局元记忆；
- 要不要触发 prompt patch。

这就是“自由取用”的正确形态：

> 不是把所有信息塞给它，而是给它家目录索引和工具，让它自己决定去哪间房拿东西。

### 7.3 限制循环次数

第一版建议：

```text
每轮最多 3 次 tool loop
每次最多 5 个 tool calls
subagent 最多 1 个
```

否则一轮聊天可能跑太久。

## 8. 主循环伪代码

```python
def chat(user_id: str, user_message: str) -> dict:
    state = load_session_state(user_id)
    preset = compute_preset(user_id, state)

    home_index = build_qiming_home_index(user_id)
    prompt = build_prompt(
        user_id=user_id,
        preset=preset,
        home_index=home_index,
        recent_messages=load_recent_chat(user_id),
    )

    tool_results = []

    for step in range(MAX_TOOL_LOOPS):
        model_input = compose_model_input(
            prompt=prompt,
            user_message=user_message,
            tool_results=tool_results,
        )

        raw = call_model(model_input)
        parsed = parse_json(raw)

        if is_final_reply(parsed):
            save_chat_turn(user_id, user_message, parsed)
            update_session_state(user_id, parsed)
            return parsed

        if is_agent_action(parsed):
            results = []

            for call in parsed.get("tool_calls", []):
                result = toolbox.execute(call["tool_name"], call["arguments"])
                results.append(result)

            for call in parsed.get("subagent_calls", []):
                result = subagent_queue.run(call["subagent_name"], call)
                results.append(result)

            tool_results.extend(results)
            save_debug_trace(user_id, parsed, results)
            continue

        repaired = repair_json(raw)
        if repaired:
            parsed = repaired
            continue

        return fallback_reply(user_id, user_message)

    return force_final_reply(user_id, user_message, prompt, tool_results)
```

## 9. Heartbeat 伪代码

```python
def run_heartbeat(user_id: str | None = None, mode: str = "user"):
    if mode == "user":
        recent_chat = load_recent_chat(user_id, limit=50)
        user_memory = load_user_memory(user_id)
        prompt_history = load_prompt_history(user_id)

        summary = call_subagent(
            "memory_compactor",
            recent_chat=recent_chat,
            user_memory=user_memory,
        )
        write_user_long_term_memory(user_id, summary)

        dream = call_subagent(
            "dream_simulator",
            recent_chat=recent_chat,
            prompt_history=prompt_history,
        )
        write_dream(user_id, dream)

        if dream.get("patch_candidate"):
            patch = call_subagent(
                "prompt_self_editor",
                dream=dream,
                prompt_history=prompt_history,
            )
            safe = prompt_patch_safety_check(patch)
            if safe["passed"]:
                apply_prompt_patch(user_id, patch)
                commit_prompt_version(user_id, patch)
                write_diary(user_id, patch, dream)
            else:
                write_failed_patch(user_id, patch, safe)

    if mode == "global":
        summaries = load_deidentified_user_summaries()
        global_memory = call_subagent(
            "global_memory_builder",
            summaries=summaries,
        )
        write_global_qiming_memory(global_memory)
```

## 10. Prompt Patch 伪代码

```python
def apply_prompt_patch(user_id: str, patch: dict) -> dict:
    current = load_current_prompt(user_id)

    safety = prompt_patch_safety_check(patch, current)
    if not safety["passed"]:
        save_rejected_patch(user_id, patch, safety)
        return {"ok": False, "error": safety}

    target_section = patch["target_section"]
    new_prompt = patch_section(
        current_prompt=current,
        target_section=target_section,
        patch_text=patch["patch_text"],
    )

    contract_ok = json_contract_check(new_prompt)
    if not contract_ok["passed"]:
        save_failed_patch(user_id, patch, contract_ok)
        return {"ok": False, "error": contract_ok}

    version = save_prompt_version(user_id, new_prompt, patch)
    update_current_prompt(user_id, version)
    append_changelog(user_id, patch, version)

    return {
        "ok": True,
        "version": version,
    }
```

## 11. 系统提示词需要新增的工具说明

需要在 prompt 中增加类似模块零：

```text
你运行在 Level 5 服务器脑模式。
你拥有一个 qiming_home，它包含你的记忆、日记、梦、失败案例、工具、版本史和当前状态。
你不能在普通回复中暴露内部文件路径和工具过程。
在正式回复用户前，如果你需要读取记忆、查看版本、修改 prompt 或运行子代理，你必须先输出 agent_action JSON。
后端会执行你请求的工具，并把结果返回给你。
当你已经获得足够信息，输出最终 V10 JSON：relationship_stage_judge、did_self_disclosure、reply、segments。
```

## 12. 第一阶段最小实现顺序

建议顺序：

1. 定义 `AgentAction` / `FinalReply` 两种 schema。
2. 实现 `toolbox.execute()`。
3. 实现读取类工具。
4. 实现聊天主循环，支持一次 tool call。
5. 实现 `qiming_home_index` 默认注入。
6. 实现写聊天记录和 preset。
7. 实现 heartbeat 手动命令。
8. 实现 prompt patch 生成。
9. 实现 prompt patch 安全检查。
10. 实现写入用户 prompt branch 和 changelog。

这一版就已经能看到核心效果：

> 启明先想要不要查自己的家，再决定怎么回复，必要时还能让后台子代理修改自己的 prompt 分支。
