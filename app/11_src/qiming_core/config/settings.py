"""Runtime settings loaded from environment and 4_model_config/.env."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from qiming_core.config.paths import ProjectPaths, get_project_paths
from qiming_core.config.runtime_config import RuntimeConfigStore


def _parse_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.exists():
        return values

    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip().lstrip("\ufeff")
        value = value.strip().strip('"').strip("'")
        if key:
            values[key] = value
    return values


def _env_value(key: str, file_values: dict[str, str], default: str = "") -> str:
    return os.getenv(key) or file_values.get(key) or default


@dataclass(frozen=True)
class Settings:
    """Application settings.

    The default model follows the user's current implementation choice. Keep it
    configurable because provider-side model ids can change.
    """

    project_paths: ProjectPaths
    openrouter_api_key: str
    openrouter_base_url: str
    qiming_model: str
    qiming_env: str
    provider_id: str = "openrouter"
    provider_kind: str = "openai_compatible"
    model_context_tokens: int = 1_000_000
    model_max_output_tokens: int = 2_200
    context_soft_limit_tokens: int = 256_000
    context_hard_limit_tokens: int = 1_000_000
    context_min_recent_rounds: int = 20
    context_target_recent_rounds: int = 100
    context_tool_loop_reserve_tokens: int = 16_000
    context_safety_margin_tokens: int = 8_000

    @property
    def has_model_key(self) -> bool:
        return bool(self.openrouter_api_key.strip())

    @property
    def debug_routes_enabled(self) -> bool:
        return self.qiming_env.strip().lower() in {"local", "dev", "development", "test"}


def load_settings(paths: ProjectPaths | None = None) -> Settings:
    project_paths = paths or get_project_paths()
    file_values = _parse_env_file(project_paths.env_file)
    runtime_store = RuntimeConfigStore(project_paths)
    runtime_config = runtime_store.read()
    provider = runtime_store.active_provider(runtime_config)
    runtime_config_exists = runtime_store.config_path.exists()
    provider_id = str(provider.get("id") or "openrouter")
    env_api_key = _env_value("OPENROUTER_API_KEY", file_values)
    base_url = str(provider.get("base_url") or "") if runtime_config_exists else _env_value(
        "OPENROUTER_BASE_URL", file_values, str(provider.get("base_url") or "https://openrouter.ai/api/v1")
    )
    model = str(provider.get("model") or "") if runtime_config_exists else _env_value(
        "QIMING_MODEL", file_values, str(provider.get("model") or "google/gemini-3-flash-preview")
    )
    context = runtime_config.get("context") or {}
    return Settings(
        project_paths=project_paths,
        openrouter_api_key=runtime_store.get_api_key(provider_id, fallback=env_api_key),
        openrouter_base_url=base_url,
        qiming_model=model,
        qiming_env=_env_value("QIMING_ENV", file_values, "local"),
        provider_id=provider_id,
        provider_kind=str(provider.get("kind") or "openai_compatible"),
        model_context_tokens=int(provider.get("context_window_tokens") or 1_000_000),
        model_max_output_tokens=int(provider.get("max_output_tokens") or 2_200),
        context_soft_limit_tokens=int(context.get("soft_limit_tokens") or 256_000),
        context_hard_limit_tokens=int(context.get("hard_limit_tokens") or 1_000_000),
        context_min_recent_rounds=int(context.get("min_recent_rounds") or 20),
        context_target_recent_rounds=int(context.get("target_recent_rounds") or 100),
        context_tool_loop_reserve_tokens=int(context.get("tool_loop_reserve_tokens") or 16_000),
        context_safety_margin_tokens=int(context.get("safety_margin_tokens") or 8_000),
    )


def main() -> None:
    settings = load_settings()
    print(f"qiming_env={settings.qiming_env}")
    print(f"openrouter_base_url={settings.openrouter_base_url}")
    print(f"qiming_model={settings.qiming_model}")
    print(f"has_model_key={settings.has_model_key}")


if __name__ == "__main__":
    main()
