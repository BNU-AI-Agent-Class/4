"""OpenRouter chat client."""

from __future__ import annotations

import argparse
import asyncio
import random
from dataclasses import dataclass
from typing import Any

import httpx

from qiming_core.config.settings import Settings, load_settings


@dataclass(frozen=True)
class ModelResponse:
    content: str
    model: str
    raw: dict[str, Any]


class OpenRouterClient:
    """Small OpenAI-compatible client for OpenRouter."""

    def __init__(
        self,
        settings: Settings | None = None,
        timeout_seconds: float = 120.0,
        max_retries: int = 2,
        retry_base_delay_seconds: float = 2.0,
    ):
        self.settings = settings or load_settings()
        self.timeout_seconds = timeout_seconds
        self.max_retries = max(0, max_retries)
        self.retry_base_delay_seconds = max(0.1, retry_base_delay_seconds)

    @property
    def chat_completions_url(self) -> str:
        return self.settings.openrouter_base_url.rstrip("/") + "/chat/completions"

    def _headers(self) -> dict[str, str]:
        if not self.settings.openrouter_api_key.strip():
            raise RuntimeError(
                "OPENROUTER_API_KEY is not configured. Put it in 4_model_config/.env or the process environment."
            )
        return {
            "Authorization": f"Bearer {self.settings.openrouter_api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": "http://localhost/qiming-agent-core",
            "X-Title": "Qiming Agent Core",
        }

    async def chat(
        self,
        messages: list[dict[str, str]],
        *,
        temperature: float = 0.7,
        max_tokens: int | None = None,
        response_format: dict[str, Any] | None = None,
    ) -> ModelResponse:
        payload: dict[str, Any] = {
            "model": self.settings.qiming_model,
            "messages": messages,
            "temperature": temperature,
        }
        if max_tokens is not None:
            payload["max_tokens"] = max_tokens
        if response_format is not None:
            payload["response_format"] = response_format

        data: dict[str, Any] | None = None
        last_error: Exception | None = None
        async with httpx.AsyncClient(timeout=self.timeout_seconds, trust_env=True) as client:
            for attempt in range(self.max_retries + 1):
                try:
                    response = await client.post(self.chat_completions_url, headers=self._headers(), json=payload)
                    response.raise_for_status()
                    data = response.json()
                    break
                except httpx.HTTPStatusError as exc:
                    last_error = exc
                    status_code = exc.response.status_code
                    if status_code not in {408, 409, 425, 429, 500, 502, 503, 504} or attempt >= self.max_retries:
                        raise RuntimeError(
                            f"OpenRouter HTTP {status_code}: {exc.response.text[:800]}"
                        ) from exc
                except (httpx.ConnectError, httpx.ConnectTimeout, httpx.ReadTimeout, httpx.WriteTimeout, httpx.RemoteProtocolError) as exc:
                    last_error = exc
                    if attempt >= self.max_retries:
                        raise RuntimeError(
                            "OpenRouter connection failed after retries. "
                            "Check network/proxy/VPN and OPENROUTER_BASE_URL."
                        ) from exc

                delay = self.retry_base_delay_seconds * (2**attempt) + random.uniform(0, 0.5)
                await asyncio.sleep(delay)

        if data is None:
            raise RuntimeError("OpenRouter request failed without response data") from last_error

        choices = data.get("choices") or []
        if not choices:
            raise RuntimeError(f"OpenRouter response has no choices: {data}")
        message = choices[0].get("message") or {}
        content = message.get("content") or ""
        if isinstance(content, list):
            content = "".join(str(part.get("text", "")) if isinstance(part, dict) else str(part) for part in content)
        return ModelResponse(content=str(content), model=str(data.get("model") or self.settings.qiming_model), raw=data)


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Ping OpenRouter with Qiming model settings.")
    parser.add_argument("--ping", action="store_true", help="Send a tiny test request.")
    parser.add_argument("--message", default="请只回复一个很短的 JSON：{\"reply\":\"ok\"}", help="Ping message.")
    return parser


async def _ping(message: str) -> None:
    client = OpenRouterClient()
    response = await client.chat(
        messages=[
            {"role": "system", "content": "You are a JSON-only smoke test."},
            {"role": "user", "content": message},
        ],
        temperature=0,
        max_tokens=200,
    )
    print(f"model={response.model}")
    print(response.content)


def main() -> None:
    args = build_arg_parser().parse_args()
    if args.ping:
        asyncio.run(_ping(args.message))
    else:
        settings = load_settings()
        print(f"base_url={settings.openrouter_base_url}")
        print(f"model={settings.qiming_model}")
        print(f"has_key={settings.has_model_key}")


if __name__ == "__main__":
    main()
