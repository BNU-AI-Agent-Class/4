"""MVP heartbeat services."""

from __future__ import annotations

import argparse
import asyncio
import json
import threading
from dataclasses import dataclass

from qiming_core.config.paths import ProjectPaths, get_project_paths
from qiming_core.model.openrouter_client import OpenRouterClient
from qiming_core.storage.conversation_store import ConversationStore
from qiming_core.storage.jsonl_store import JsonlStore
from qiming_core.storage.user_store import UserStore
from qiming_core.utils.ids import new_id
from qiming_core.utils.time import iso_now, parse_datetime


@dataclass(frozen=True)
class HeartbeatResult:
    status: str
    target: str
    written_path: str
    item_count: int

    def to_dict(self) -> dict[str, str | int]:
        return {
            "status": self.status,
            "target": self.target,
            "written_path": self.written_path,
            "item_count": self.item_count,
        }


class HeartbeatService:
    def __init__(
        self,
        paths: ProjectPaths | None = None,
        conversation_store: ConversationStore | None = None,
    ):
        self.paths = paths or get_project_paths()
        self.conversation_store = conversation_store or ConversationStore(self.paths)
        self.jsonl_store = JsonlStore()
        self.user_store = UserStore(self.paths)

    def user_heartbeat(
        self,
        user_id: str,
        conversation_id: str | None = None,
        limit: int = 30,
        use_llm: bool = False,
    ) -> HeartbeatResult:
        rows = (
            self.conversation_store.read_messages(user_id, conversation_id)[-limit:]
            if conversation_id
            else self.conversation_store.read_all_user_messages(user_id, limit=limit)
        )
        user_root = self.conversation_store.user_root(user_id)
        memory_dir = user_root / "memory"
        memory_dir.mkdir(parents=True, exist_ok=True)
        candidates_path = memory_dir / "memory_candidates.jsonl"
        long_term_path = memory_dir / "long_term_memory.md"
        runs_path = memory_dir / "heartbeat_runs.jsonl"
        newest_user_message_at = self._newest_message_time(rows, role="user")
        last_processed_at = self._last_processed_message_at(runs_path)
        if use_llm and newest_user_message_at and last_processed_at and newest_user_message_at <= last_processed_at:
            self.jsonl_store.append(
                runs_path,
                {
                    "created_at": iso_now(),
                    "target": "user",
                    "conversation_id": conversation_id,
                    "limit": limit,
                    "use_llm": use_llm,
                    "status": "skipped_no_new_messages",
                    "last_processed_message_at": last_processed_at,
                    "newest_message_at": newest_user_message_at,
                    "candidate_count": 0,
                    "written_path": str(long_term_path),
                },
            )
            return HeartbeatResult(
                status="skipped_no_new_messages",
                target="user",
                written_path=str(long_term_path),
                item_count=0,
            )

        candidates = []
        for row in rows:
            if row.get("role") != "user":
                continue
            content = str(row.get("content") or "").strip()
            if not content:
                continue
            candidates.append(
                {
                    "candidate_id": new_id("mem"),
                    "created_at": iso_now(),
                    "source": "user_heartbeat_mvp",
                    "conversation_id": row.get("conversation_id"),
                    "message_id": row.get("message_id"),
                    "content": content[:500],
                    "status": "candidate",
                }
            )

        for item in candidates:
            self.jsonl_store.append(candidates_path, item)

        if not long_term_path.exists():
            long_term_path.write_text("# 用户长期记忆\n", encoding="utf-8")

        if use_llm and rows:
            memory_text = self._summarize_user_memory_with_llm(
                user_id=user_id,
                existing_memory=long_term_path.read_text(encoding="utf-8", errors="replace") if long_term_path.exists() else "",
                rows=rows,
            )
            long_term_path.write_text(memory_text, encoding="utf-8")
        elif candidates:
            with long_term_path.open("a", encoding="utf-8") as handle:
                handle.write("\n## 最近需要承接的线索\n\n")
                for item in candidates[-5:]:
                    handle.write(f"- {item['content']}\n")

        self.jsonl_store.append(
            memory_dir / "heartbeat_runs.jsonl",
            {
                "created_at": iso_now(),
                "target": "user",
                "conversation_id": conversation_id,
                "limit": limit,
                "use_llm": use_llm,
                "status": "completed",
                "last_processed_message_at": newest_user_message_at,
                "candidate_count": len(candidates),
                "written_path": str(long_term_path if use_llm else candidates_path),
            },
        )
        return HeartbeatResult(
            status="completed",
            target="user",
            written_path=str(long_term_path if use_llm else candidates_path),
            item_count=len(candidates),
        )

    def all_users_heartbeat(self, limit: int = 30, use_llm: bool = False) -> list[HeartbeatResult]:
        results: list[HeartbeatResult] = []
        for user in self.user_store.list_users():
            user_id = str(user.get("user_id") or "").strip()
            if not user_id:
                continue
            results.append(self.user_heartbeat(user_id=user_id, limit=limit, use_llm=use_llm))
        return results

    def qiming_global_heartbeat(
        self,
        trigger_user_id: str,
        note: str = "manual heartbeat",
        use_llm: bool = False,
        limit: int = 200,
    ) -> HeartbeatResult:
        self.paths.ai_global_root.mkdir(parents=True, exist_ok=True)
        path = self.paths.ai_global_root / "qiming_meta_memory.md"
        seed_path = self.paths.ai_global_root / "home_seed_full" / "qiming_meta_memory_seed.md"
        journal_path = self.paths.ai_global_root / "qiming_meta_memory_journal.md"
        if not path.exists() and seed_path.exists():
            path.write_text(seed_path.read_text(encoding="utf-8", errors="replace"), encoding="utf-8")
        if not path.exists():
            path.write_text(
                "# 启明全局元记忆\n\n## 有效的陪伴方式\n\n## 容易显得机械的模式\n\n## 主体性表达经验\n\n## 工具使用经验\n\n## 失败博物馆\n",
                encoding="utf-8",
            )
        rows_for_incremental_check = self._read_all_users_recent_rows(limit=limit)
        newest_message_at = self._newest_message_time(rows_for_incremental_check)
        heartbeat_runs_path = self.paths.ai_global_root / "heartbeat_runs.jsonl"
        last_processed_at = self._last_processed_message_at(heartbeat_runs_path, target="qiming_global")
        if use_llm and not newest_message_at:
            self.jsonl_store.append(
                heartbeat_runs_path,
                {
                    "created_at": iso_now(),
                    "target": "qiming_global",
                    "trigger_user_id": trigger_user_id,
                    "note": note,
                    "use_llm": use_llm,
                    "status": "skipped_no_messages",
                    "written_path": str(path),
                    "journal_path": str(journal_path),
                },
            )
            return HeartbeatResult(status="skipped_no_messages", target="qiming_global", written_path=str(path), item_count=0)
        if use_llm and newest_message_at and last_processed_at and newest_message_at <= last_processed_at:
            self.jsonl_store.append(
                heartbeat_runs_path,
                {
                    "created_at": iso_now(),
                    "target": "qiming_global",
                    "trigger_user_id": trigger_user_id,
                    "note": note,
                    "use_llm": use_llm,
                    "status": "skipped_no_new_messages",
                    "last_processed_message_at": last_processed_at,
                    "newest_message_at": newest_message_at,
                    "written_path": str(path),
                    "journal_path": str(journal_path),
                },
            )
            return HeartbeatResult(status="skipped_no_new_messages", target="qiming_global", written_path=str(path), item_count=0)
        if use_llm:
            journal_entry = self._summarize_qiming_global_journal_entry_with_llm(
                existing_memory=path.read_text(encoding="utf-8", errors="replace"),
                existing_journal_tail=self._read_text_tail(journal_path, max_chars=20000),
                trigger_user_id=trigger_user_id,
                note=note,
                limit=limit,
            )
            self._append_qiming_global_journal(journal_path, journal_entry, trigger_user_id=trigger_user_id, note=note)
            path.write_text(
                self._summarize_qiming_global_memory_with_llm(
                    existing_memory=path.read_text(encoding="utf-8", errors="replace"),
                    existing_journal_tail=self._read_text_tail(journal_path, max_chars=30000),
                    trigger_user_id=trigger_user_id,
                    note=note,
                    limit=limit,
                ),
                encoding="utf-8",
            )
        else:
            entry = (
                "\n## 运行事件\n\n"
                f"- 时间：{iso_now()}\n"
                f"- 触发用户：{trigger_user_id}\n"
                f"- 说明：{note}\n"
                "- 隐私策略：MVP 全局 heartbeat 不写入具体用户隐私，只记录去身份化运行事件。\n"
            )
            self._append_qiming_global_journal(journal_path, entry, trigger_user_id=trigger_user_id, note=note)
        self.jsonl_store.append(
            self.paths.ai_global_root / "heartbeat_runs.jsonl",
            {
                "created_at": iso_now(),
                "target": "qiming_global",
                "trigger_user_id": trigger_user_id,
                "note": note,
                "use_llm": use_llm,
                "status": "completed",
                "last_processed_message_at": newest_message_at,
                "written_path": str(path),
                "journal_path": str(journal_path),
            },
        )
        return HeartbeatResult(status="completed", target="qiming_global", written_path=str(path), item_count=1)

    def _summarize_user_memory_with_llm(self, *, user_id: str, existing_memory: str, rows: list[dict]) -> str:
        prompt_path = self.paths.root / "7_memory" / "1_user_long_term_memory" / "2_用户长期记忆整理Prompt.md"
        prompt_text = prompt_path.read_text(encoding="utf-8", errors="replace") if prompt_path.exists() else "整理用户长期记忆。"
        transcript = self._render_rows(rows, max_chars=30000)
        messages = [
            {"role": "system", "content": prompt_text},
            {
                "role": "user",
                "content": (
                    f"用户ID仅供系统定位，不要写入记忆正文：{user_id}\n\n"
                    "## 现有长期记忆\n"
                    f"{existing_memory or '暂无长期记忆。'}\n\n"
                    "## 最近聊天记录\n"
                    f"{transcript}"
                ),
            },
        ]
        return self._run_model_sync(messages, max_tokens=2800).strip() + "\n"

    def _summarize_qiming_global_memory_with_llm(
        self,
        *,
        existing_memory: str,
        existing_journal_tail: str,
        trigger_user_id: str,
        note: str,
        limit: int,
    ) -> str:
        prompt_path = self.paths.root / "7_memory" / "2_global_qiming_meta_memory" / "2_启明元记忆生成Prompt.md"
        prompt_text = prompt_path.read_text(encoding="utf-8", errors="replace") if prompt_path.exists() else "整理启明全局元记忆。"
        rows = self._read_all_users_recent_rows(limit=limit)
        transcript = self._render_rows(rows, max_chars=30000, deidentify=True)
        tool_logs = self.jsonl_store.read_all(self.paths.logs_root / "tool_calls.jsonl")[-80:]
        messages = [
            {"role": "system", "content": prompt_text},
            {
                "role": "user",
                "content": (
                    "请基于现有启明元记忆、最近去身份化聊天片段和工具运行记录，更新一版启明全局元记忆。\n\n"
                    f"## 现有启明元记忆\n{existing_memory or '暂无。'}\n\n"
                    f"## 最近启明元记忆日志摘录\n{existing_journal_tail or '暂无。'}\n\n"
                    f"## 触发说明\n{note}\n\n"
                    f"## 去身份化聊天片段\n{transcript or '暂无聊天片段。'}\n\n"
                    f"## 工具运行记录摘要\n{json.dumps(tool_logs, ensure_ascii=False, indent=2)[:12000]}"
                ),
            },
        ]
        return self._run_model_sync(messages, max_tokens=4200).strip() + "\n"

    def _summarize_qiming_global_journal_entry_with_llm(
        self,
        *,
        existing_memory: str,
        existing_journal_tail: str,
        trigger_user_id: str,
        note: str,
        limit: int,
    ) -> str:
        rows = self._read_all_users_recent_rows(limit=limit)
        transcript = self._render_rows(rows, max_chars=30000, deidentify=True)
        tool_logs = self.jsonl_store.read_all(self.paths.logs_root / "tool_calls.jsonl")[-50:]
        messages = [
            {
                "role": "system",
                "content": (
                    "你是启明的全局元记忆记录员。请基于去身份化聊天片段和工具日志，写一段可追加到"
                    " qiming_meta_memory_journal.md 的日志条目。不要输出具体用户名、账号、可识别个人身份信息。"
                    "重点记录：有效陪伴方式、容易机械的模式、主体性表达经验、工具使用经验、失败或不确定之处。"
                    "只输出 Markdown 日志正文，不要替换完整核心记忆。"
                ),
            },
            {
                "role": "user",
                "content": (
                    f"## 触发说明\n{note}\n\n"
                    f"## 触发用户ID仅供系统定位，不要写入正文\n{trigger_user_id}\n\n"
                    f"## 现有启明核心元记忆\n{existing_memory[:20000] or '暂无。'}\n\n"
                    f"## 最近元记忆日志尾部\n{existing_journal_tail or '暂无。'}\n\n"
                    f"## 去身份化聊天片段\n{transcript or '暂无聊天片段。'}\n\n"
                    f"## 工具运行记录摘要\n{json.dumps(tool_logs, ensure_ascii=False, indent=2)[:10000]}"
                ),
            },
        ]
        return self._run_model_sync(messages, max_tokens=2600).strip() + "\n"

    def _append_qiming_global_journal(self, journal_path, entry: str, *, trigger_user_id: str, note: str) -> None:
        journal_path.parent.mkdir(parents=True, exist_ok=True)
        clean_entry = entry.strip()
        if not clean_entry:
            return
        block = (
            f"\n\n## Heartbeat {iso_now()}\n\n"
            f"- trigger_user_id: {trigger_user_id}\n"
            f"- note: {note}\n\n"
            f"{clean_entry}\n"
        )
        self.jsonl_store.append(
            self.paths.ai_global_root / "qiming_meta_memory_journal_events.jsonl",
            {
                "created_at": iso_now(),
                "trigger_user_id": trigger_user_id,
                "note": note,
                "chars": len(clean_entry),
            },
        )
        with journal_path.open("a", encoding="utf-8") as handle:
            handle.write(block)

    def _read_text_tail(self, path, max_chars: int = 20000) -> str:
        if not path.exists():
            return ""
        text = path.read_text(encoding="utf-8", errors="replace")
        return text[-max_chars:]

    def _read_all_users_recent_rows(self, limit: int) -> list[dict]:
        rows: list[dict] = []
        for user in self.user_store.list_users():
            user_id = str(user.get("user_id") or "").strip()
            if not user_id:
                continue
            for row in self.conversation_store.read_all_user_messages(user_id, limit=limit):
                rows.append({**row, "source_user_id": user_id})
        return sorted(rows, key=lambda row: str(row.get("created_at") or ""))[-limit:]

    def _newest_message_time(self, rows: list[dict], role: str | None = None) -> str | None:
        newest = None
        for row in rows:
            if role and row.get("role") != role:
                continue
            created_at = str(row.get("created_at") or "")
            if not parse_datetime(created_at):
                continue
            if newest is None or created_at > newest:
                newest = created_at
        return newest

    def _last_processed_message_at(self, runs_path, target: str | None = None) -> str | None:
        newest = None
        for row in self.jsonl_store.read_all(runs_path):
            if target and row.get("target") != target:
                continue
            if row.get("status") not in {None, "completed"}:
                continue
            value = str(row.get("last_processed_message_at") or "")
            if not parse_datetime(value):
                continue
            if newest is None or value > newest:
                newest = value
        return newest

    def _run_model_sync(self, messages: list[dict[str, str]], max_tokens: int) -> str:
        async def _call() -> str:
            response = await OpenRouterClient(timeout_seconds=240).chat(
                messages=messages,
                temperature=0.35,
                max_tokens=max_tokens,
            )
            return response.content

        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return asyncio.run(_call())

        result: dict[str, str] = {}
        error: dict[str, BaseException] = {}

        def _thread_main() -> None:
            try:
                result["content"] = asyncio.run(_call())
            except BaseException as exc:  # pragma: no cover - re-raised in caller
                error["exc"] = exc

        thread = threading.Thread(target=_thread_main)
        thread.start()
        thread.join()
        if error:
            raise error["exc"]
        return result.get("content", "")

    def _render_rows(self, rows: list[dict], max_chars: int, deidentify: bool = False) -> str:
        chunks: list[str] = []
        for row in rows:
            role = str(row.get("role") or "")
            if role not in {"user", "assistant"}:
                continue
            label = "用户" if role == "user" else "启明"
            content = str(row.get("content") or "").strip()
            if deidentify and role == "user":
                label = "匿名用户"
            chunks.append(f"[{row.get('created_at', '')}] {label}: {content}")
        text = "\n".join(chunks)
        return text[:max_chars] + ("\n[TRUNCATED]\n" if len(text) > max_chars else "")


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Qiming heartbeat jobs.")
    parser.add_argument("--user-id", help="Run heartbeat for one user.")
    parser.add_argument("--conversation-id", help="Limit one-user heartbeat to a conversation.")
    parser.add_argument("--all-users", action="store_true", help="Run heartbeat for every registered user.")
    parser.add_argument("--qiming", action="store_true", help="Append a Qiming global heartbeat event.")
    parser.add_argument("--use-llm", action="store_true", help="Use the configured LLM to rewrite memory.")
    parser.add_argument("--trigger-user-id", default="system_daily_heartbeat")
    parser.add_argument("--note", default="CLI heartbeat")
    parser.add_argument("--limit", type=int, default=30)
    args = parser.parse_args()

    service = HeartbeatService()
    outputs: list[dict[str, str | int]] = []

    if args.all_users:
        outputs.extend(result.to_dict() for result in service.all_users_heartbeat(limit=args.limit, use_llm=args.use_llm))
    elif args.user_id:
        outputs.append(
            service.user_heartbeat(
                user_id=args.user_id,
                conversation_id=args.conversation_id,
                limit=args.limit,
                use_llm=args.use_llm,
            ).to_dict()
        )

    if args.qiming:
        outputs.append(
            service.qiming_global_heartbeat(
                args.trigger_user_id,
                args.note,
                use_llm=args.use_llm,
                limit=args.limit,
            ).to_dict()
        )

    if not outputs:
        outputs.append({"status": "noop", "target": "heartbeat", "written_path": "", "item_count": 0})

    print(json.dumps(outputs, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
