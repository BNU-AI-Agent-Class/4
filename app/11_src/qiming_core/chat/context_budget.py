"""Token-budgeted selection of recent conversation history."""

from __future__ import annotations

import math
import unicodedata
from dataclasses import asdict, dataclass
from typing import Any

from qiming_core.config.settings import Settings


@dataclass(frozen=True)
class ContextBudget:
    soft_limit_tokens: int
    hard_limit_tokens: int
    model_context_tokens: int
    max_output_tokens: int
    tool_loop_reserve_tokens: int
    safety_margin_tokens: int
    min_recent_rounds: int
    target_recent_rounds: int

    @classmethod
    def from_settings(cls, settings: Settings) -> "ContextBudget":
        return cls(
            soft_limit_tokens=settings.context_soft_limit_tokens,
            hard_limit_tokens=min(settings.context_hard_limit_tokens, settings.model_context_tokens),
            model_context_tokens=settings.model_context_tokens,
            max_output_tokens=settings.model_max_output_tokens,
            tool_loop_reserve_tokens=settings.context_tool_loop_reserve_tokens,
            safety_margin_tokens=settings.context_safety_margin_tokens,
            min_recent_rounds=settings.context_min_recent_rounds,
            target_recent_rounds=settings.context_target_recent_rounds,
        )


@dataclass(frozen=True)
class ContextSelection:
    messages: tuple[dict[str, str], ...]
    candidate_message_count: int
    selected_message_count: int
    dropped_message_count: int
    selected_rounds: int
    estimated_system_tokens: int
    estimated_history_tokens: int
    estimated_current_message_tokens: int
    estimated_total_input_tokens: int
    soft_limit_exceeded_for_minimum_rounds: bool
    hard_limit_reached: bool

    def to_dict(self) -> dict:
        value = asdict(self)
        value.pop("messages", None)
        return value


class TokenEstimator:
    """Conservative provider-neutral token estimate for preflight budgeting.

    Exact usage is recorded from the provider response. This estimator only
    keeps requests below a configurable budget before the request is sent.
    """

    def text_tokens(self, text: str) -> int:
        if not text:
            return 0
        cjk = 0
        ascii_chars = 0
        other = 0
        for char in text:
            name = unicodedata.name(char, "")
            if any(label in name for label in ("CJK", "HIRAGANA", "KATAKANA", "HANGUL")):
                cjk += 1
            elif ord(char) < 128:
                ascii_chars += 1
            else:
                other += 1
        estimate = cjk * 1.15 + ascii_chars / 3.2 + other * 1.1 + text.count("\n") * 0.25
        return max(1, math.ceil(estimate))

    def message_tokens(self, message: dict[str, Any]) -> int:
        attachment_reserve = 1_800 * len(message.get("attachments") or [])
        return 5 + self.text_tokens(str(message.get("role") or "")) + self.text_tokens(str(message.get("content") or "")) + attachment_reserve

    def messages_tokens(self, messages: list[dict[str, Any]] | tuple[dict[str, Any], ...]) -> int:
        return 3 + sum(self.message_tokens(message) for message in messages)


class ContextBudgetManager:
    def __init__(self, estimator: TokenEstimator | None = None):
        self.estimator = estimator or TokenEstimator()

    def select_history(
        self,
        *,
        system_content: str,
        current_user_message: str,
        candidates: list[dict[str, str]],
        budget: ContextBudget,
    ) -> ContextSelection:
        system_tokens = self.estimator.message_tokens({"role": "system", "content": system_content})
        current_tokens = self.estimator.message_tokens({"role": "user", "content": current_user_message})
        fixed_tokens = (
            system_tokens
            + current_tokens
            + budget.max_output_tokens
            + budget.tool_loop_reserve_tokens
            + budget.safety_margin_tokens
        )
        soft_history_budget = max(0, budget.soft_limit_tokens - fixed_tokens)
        hard_limit = min(budget.hard_limit_tokens, budget.model_context_tokens)
        hard_history_budget = max(0, hard_limit - fixed_tokens)

        selected_reversed: list[dict[str, str]] = []
        history_tokens = 0
        selected_rounds = 0
        hard_limit_reached = False

        for raw in reversed(candidates):
            role = str(raw.get("role") or "")
            content = str(raw.get("content") or "")
            if role not in {"user", "assistant"} or not content:
                continue
            message = {"role": role, "content": content}
            message_tokens = self.estimator.message_tokens(message)
            new_round_count = selected_rounds + (1 if role == "user" else 0)
            keeping_minimum = selected_rounds < budget.min_recent_rounds
            active_budget = hard_history_budget if keeping_minimum else soft_history_budget

            if history_tokens + message_tokens > active_budget:
                if keeping_minimum:
                    hard_limit_reached = True
                break

            selected_reversed.append(message)
            history_tokens += message_tokens
            selected_rounds = new_round_count
            if selected_rounds >= budget.target_recent_rounds:
                break

        selected = tuple(reversed(selected_reversed))
        estimated_total = system_tokens + history_tokens + current_tokens
        return ContextSelection(
            messages=selected,
            candidate_message_count=len(candidates),
            selected_message_count=len(selected),
            dropped_message_count=max(0, len(candidates) - len(selected)),
            selected_rounds=selected_rounds,
            estimated_system_tokens=system_tokens,
            estimated_history_tokens=history_tokens,
            estimated_current_message_tokens=current_tokens,
            estimated_total_input_tokens=estimated_total,
            soft_limit_exceeded_for_minimum_rounds=history_tokens > soft_history_budget,
            hard_limit_reached=hard_limit_reached,
        )
