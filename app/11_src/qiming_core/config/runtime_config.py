"""Hot-reloadable provider, context, and permission configuration."""

from __future__ import annotations

import copy
import hashlib
import os
from pathlib import Path
from typing import Any

from qiming_core.config.paths import ProjectPaths, get_project_paths
from qiming_core.storage.file_store import FileStore
from qiming_core.utils.time import iso_now


DEFAULT_RUNTIME_CONFIG: dict[str, Any] = {
    "schema_version": "qiming.runtime.v1",
    "active_provider_id": "openrouter",
    "providers": [
        {
            "id": "openrouter",
            "name": "OpenRouter",
            "kind": "openai_compatible",
            "base_url": "https://openrouter.ai/api/v1",
            "model": "google/gemini-3-flash-preview",
            "model_discovery": "automatic",
            "manual_models": [],
            "context_window_tokens": 1_000_000,
            "max_output_tokens": 2_200,
        }
    ],
    "context": {
        "soft_limit_tokens": 256_000,
        "hard_limit_tokens": 1_000_000,
        "min_recent_rounds": 20,
        "target_recent_rounds": 100,
        "tool_loop_reserve_tokens": 16_000,
        "safety_margin_tokens": 8_000,
    },
    "permissions": {
        "profile": "server_brain",
        "public_network": True,
        "source_write": True,
        "command_timeout_seconds": 120,
        "command_output_chars": 16_000,
    },
    "updated_at": None,
}


def _deep_merge(base: dict[str, Any], incoming: dict[str, Any]) -> dict[str, Any]:
    merged = copy.deepcopy(base)
    for key, value in incoming.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _deep_merge(merged[key], value)
        else:
            merged[key] = copy.deepcopy(value)
    return merged


class RuntimeConfigStore:
    def __init__(self, paths: ProjectPaths | None = None):
        self.paths = paths or get_project_paths()
        self.file_store = FileStore()

    @property
    def config_path(self) -> Path:
        return self.paths.data_root / "config" / "runtime_config.json"

    @property
    def audit_path(self) -> Path:
        return self.paths.data_root / "logs" / "config_audit.jsonl"

    def secret_path(self, provider_id: str) -> Path:
        safe_id = "".join(char for char in provider_id if char.isalnum() or char in {"-", "_"})
        if not safe_id:
            raise ValueError("invalid_provider_id")
        return self.paths.data_root / "secrets" / "providers" / f"{safe_id}.key"

    def read(self) -> dict[str, Any]:
        stored = self.file_store.read_json(self.config_path, {})
        if not isinstance(stored, dict):
            stored = {}
        config = _deep_merge(DEFAULT_RUNTIME_CONFIG, stored)
        self._validate(config)
        return config

    def write(self, config: dict[str, Any], *, actor: str = "system", reason: str = "update") -> dict[str, Any]:
        merged = _deep_merge(DEFAULT_RUNTIME_CONFIG, config)
        merged["updated_at"] = iso_now()
        self._validate(merged)
        before = self.read()
        self.file_store.write_json(self.config_path, merged)
        self._append_audit(actor=actor, reason=reason, before=before, after=merged)
        return merged

    def update(self, patch: dict[str, Any], *, actor: str, reason: str = "admin_update") -> dict[str, Any]:
        return self.write(_deep_merge(self.read(), patch), actor=actor, reason=reason)

    def active_provider(self, config: dict[str, Any] | None = None) -> dict[str, Any]:
        value = config or self.read()
        provider_id = str(value.get("active_provider_id") or "")
        for provider in value.get("providers", []):
            if isinstance(provider, dict) and str(provider.get("id")) == provider_id:
                return copy.deepcopy(provider)
        raise ValueError("active_provider_not_found")

    def set_api_key(self, provider_id: str, api_key: str) -> None:
        api_key = api_key.strip()
        if not api_key:
            raise ValueError("api_key_required")
        path = self.secret_path(provider_id)
        self.file_store.write_text(path, api_key + "\n")
        if os.name != "nt":
            path.chmod(0o600)

    def get_api_key(self, provider_id: str, fallback: str = "") -> str:
        path = self.secret_path(provider_id)
        if path.exists():
            return path.read_text(encoding="utf-8").strip()
        return fallback.strip()

    def public_view(self) -> dict[str, Any]:
        config = self.read()
        providers: list[dict[str, Any]] = []
        for provider in config.get("providers", []):
            if not isinstance(provider, dict):
                continue
            provider_copy = copy.deepcopy(provider)
            key = self.get_api_key(str(provider_copy.get("id") or ""))
            provider_copy["has_api_key"] = bool(key)
            provider_copy["api_key_mask"] = self._mask_key(key)
            providers.append(provider_copy)
        config["providers"] = providers
        return config

    def _validate(self, config: dict[str, Any]) -> None:
        providers = config.get("providers")
        if not isinstance(providers, list) or not providers:
            raise ValueError("at_least_one_provider_required")
        ids: set[str] = set()
        for provider in providers:
            if not isinstance(provider, dict):
                raise ValueError("provider_must_be_object")
            provider_id = str(provider.get("id") or "").strip()
            if not provider_id or provider_id in ids:
                raise ValueError("provider_id_missing_or_duplicate")
            ids.add(provider_id)
            if str(provider.get("kind") or "") not in {"openai_compatible"}:
                raise ValueError("unsupported_provider_kind")
            if not str(provider.get("base_url") or "").startswith(("http://", "https://")):
                raise ValueError("provider_base_url_invalid")
            if not str(provider.get("model") or "").strip():
                raise ValueError("provider_model_required")
        if str(config.get("active_provider_id") or "") not in ids:
            raise ValueError("active_provider_not_found")

        context = config.get("context") or {}
        soft = int(context.get("soft_limit_tokens") or 0)
        hard = int(context.get("hard_limit_tokens") or 0)
        minimum = int(context.get("min_recent_rounds") or 0)
        target = int(context.get("target_recent_rounds") or 0)
        if not (16_000 <= soft <= hard <= 2_000_000):
            raise ValueError("context_token_limits_invalid")
        if not (1 <= minimum <= target <= 1_000):
            raise ValueError("context_round_limits_invalid")

    def _append_audit(self, *, actor: str, reason: str, before: dict[str, Any], after: dict[str, Any]) -> None:
        from qiming_core.storage.jsonl_store import JsonlStore

        JsonlStore().append(
            self.audit_path,
            {
                "created_at": iso_now(),
                "actor": actor,
                "reason": reason,
                "before_hash": self._config_hash(before),
                "after_hash": self._config_hash(after),
            },
        )

    def _config_hash(self, value: dict[str, Any]) -> str:
        import json

        payload = json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    def _mask_key(self, key: str) -> str:
        if not key:
            return ""
        if len(key) <= 8:
            return "*" * len(key)
        return f"{key[:4]}...{key[-4:]}"
