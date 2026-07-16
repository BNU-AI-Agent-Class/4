"""Data structures for the active prompt manifest."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class StaticPromptModule:
    id: str
    file: str
    layer: str
    load_policy: str
    editable_by_ai: bool

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "StaticPromptModule":
        return cls(
            id=str(data["id"]),
            file=str(data["file"]),
            layer=str(data["layer"]),
            load_policy=str(data.get("load_policy", "always")),
            editable_by_ai=bool(data.get("editable_by_ai", False)),
        )


@dataclass(frozen=True)
class RuntimeBlockSpec:
    id: str
    source: str
    required: bool
    fields: tuple[str, ...] = ()

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "RuntimeBlockSpec":
        fields = tuple(str(x) for x in data.get("fields", []) if isinstance(x, str))
        return cls(
            id=str(data["id"]),
            source=str(data["source"]),
            required=bool(data.get("required", False)),
            fields=fields,
        )


@dataclass(frozen=True)
class ActivePromptManifest:
    name: str
    version: str
    description: str
    base_dir: str
    notes: tuple[str, ...]
    static_modules: tuple[StaticPromptModule, ...]
    runtime_blocks: tuple[RuntimeBlockSpec, ...]
    manifest_path: Path

    @classmethod
    def from_dict(cls, data: dict[str, Any], manifest_path: Path) -> "ActivePromptManifest":
        return cls(
            name=str(data["name"]),
            version=str(data["version"]),
            description=str(data.get("description", "")),
            base_dir=str(data["base_dir"]),
            notes=tuple(str(x) for x in data.get("notes", []) if isinstance(x, str)),
            static_modules=tuple(
                StaticPromptModule.from_dict(item)
                for item in data.get("static_modules", [])
                if isinstance(item, dict)
            ),
            runtime_blocks=tuple(
                RuntimeBlockSpec.from_dict(item)
                for item in data.get("runtime_blocks", [])
                if isinstance(item, dict)
            ),
            manifest_path=manifest_path,
        )


@dataclass(frozen=True)
class LoadedPromptModule:
    spec: StaticPromptModule
    path: Path
    content: str

    @property
    def char_count(self) -> int:
        return len(self.content)
