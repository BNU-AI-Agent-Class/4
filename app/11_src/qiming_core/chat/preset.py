"""Preset calculation from conversation history."""

from __future__ import annotations

from dataclasses import asdict, dataclass

from qiming_core.storage.conversation_store import ConversationStore
from qiming_core.utils.time import china_now, humanize_minutes, local_time_bucket, parse_datetime


WEEKDAY_NAMES = ("星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日")


@dataclass(frozen=True)
class SessionPreset:
    recent_self_disclosure_rate: float
    last_relationship_stage: str
    conversation_duration_min: int
    local_time_bucket: str
    turn_count: int
    time_since_last_chat: int | None
    time_since_last_chat_human: str
    current_datetime_iso: str
    current_date: str
    current_time: str
    current_weekday: str
    last_chat_at_iso: str | None
    recent_self_disclosure_count_in_last_5: int = 0
    recent_self_disclosure_window_size: int = 0
    relationship_stage_judge: str = "A"
    conversation_duration_human: str = "0分钟"
    timezone: str = "UTC+8"

    def to_dict(self) -> dict:
        data = asdict(self)
        data["relationship_stage_judge"] = self.last_relationship_stage
        data["conversation_duration_human"] = humanize_minutes(self.conversation_duration_min)
        return data


class PresetService:
    def __init__(self, conversation_store: ConversationStore | None = None):
        self.conversation_store = conversation_store or ConversationStore()

    def compute(
        self,
        user_id: str,
        conversation_id: str,
        current_message_id: str | None = None,
    ) -> SessionPreset:
        current_messages = self.conversation_store.read_messages(user_id, conversation_id)
        all_messages = self.conversation_store.read_all_user_messages(user_id)
        now = china_now()

        disclosure_count, window_size, disclosure_rate = self._self_disclosure_stats(current_messages)
        last_stage = self._last_relationship_stage(current_messages) or self._last_relationship_stage(all_messages) or "A"
        duration_min = self._conversation_duration_min(current_messages)
        turn_count = sum(1 for row in current_messages if row.get("role") == "user")
        if current_message_id is None and current_messages:
            current_message_id = str(current_messages[-1].get("message_id") or "") or None
        last_chat_at = self._last_chat_at(user_id, current_message_id)
        time_since = None if last_chat_at is None else max(0, int((now - last_chat_at).total_seconds() / 60))

        return SessionPreset(
            recent_self_disclosure_rate=disclosure_rate,
            recent_self_disclosure_count_in_last_5=disclosure_count,
            recent_self_disclosure_window_size=window_size,
            last_relationship_stage=last_stage,
            relationship_stage_judge=last_stage,
            conversation_duration_min=duration_min,
            conversation_duration_human=humanize_minutes(duration_min),
            local_time_bucket=local_time_bucket(now),
            turn_count=turn_count,
            time_since_last_chat=time_since,
            time_since_last_chat_human=humanize_minutes(time_since),
            current_datetime_iso=now.isoformat(),
            current_date=now.strftime("%Y-%m-%d"),
            current_time=now.strftime("%H:%M:%S"),
            current_weekday=WEEKDAY_NAMES[now.weekday()],
            last_chat_at_iso=last_chat_at.isoformat() if last_chat_at else None,
        )

    def _assistant_state(self, row: dict) -> dict:
        metadata = row.get("metadata") if isinstance(row.get("metadata"), dict) else {}
        state = metadata.get("state_update") if isinstance(metadata.get("state_update"), dict) else {}
        return state

    def _last_relationship_stage(self, rows: list[dict]) -> str | None:
        for row in reversed(rows):
            if row.get("role") != "assistant":
                continue
            state = self._assistant_state(row)
            stage = state.get("relationship_stage_judge") or state.get("relationship_stage")
            if stage in {"A", "B", "C"}:
                return str(stage)
        return None

    def _self_disclosure_stats(self, rows: list[dict]) -> tuple[int, int, float]:
        assistant_rows = [row for row in rows if row.get("role") == "assistant"]
        recent = assistant_rows[-5:]
        if not recent:
            return 0, 0, 0.0
        count = 0
        for row in recent:
            state = self._assistant_state(row)
            if bool(state.get("did_self_disclosure")):
                count += 1
        return count, len(recent), count / len(recent)

    def _conversation_duration_min(self, rows: list[dict]) -> int:
        if not rows:
            return 0
        first = parse_datetime(str(rows[0].get("created_at", "")))
        if not first:
            return 0
        return max(0, int((china_now() - first).total_seconds() / 60))

    def _last_chat_at(self, user_id: str, current_message_id: str | None):
        last_time_text = self.conversation_store.last_message_time(
            user_id,
            exclude_message_id=current_message_id,
        )
        return parse_datetime(last_time_text)


def main() -> None:
    store = ConversationStore()
    user = "demo_preset"
    conv = store.new_conversation_id()
    store.append_message(user_id=user, conversation_id=conv, role="user", content="今晚睡不着")
    store.append_message(
        user_id=user,
        conversation_id=conv,
        role="assistant",
        content="我在。",
        metadata={"state_update": {"relationship_stage_judge": "B", "did_self_disclosure": True}},
    )
    preset = PresetService(store).compute(user, conv)
    print(preset.to_dict())


if __name__ == "__main__":
    main()
