"""Assemble model messages from static prompt modules and runtime context."""

from __future__ import annotations

from dataclasses import dataclass

from qiming_core.config.paths import ProjectPaths, get_project_paths
from qiming_core.prompt.loader import LoadedPromptPackage, PromptManifestLoader
from qiming_core.prompt.runtime_blocks import RuntimeContext, render_runtime_blocks
from qiming_core.storage.prompt_patch_store import PromptPatchStore


@dataclass(frozen=True)
class ChatMessage:
    role: str
    content: str

    def to_dict(self) -> dict[str, str]:
        return {"role": self.role, "content": self.content}


@dataclass(frozen=True)
class PromptBuildResult:
    system_content: str
    messages: tuple[ChatMessage, ...]
    loaded_package: LoadedPromptPackage

    @property
    def system_char_count(self) -> int:
        return len(self.system_content)


class PromptPackageBuilder:
    """Build the prompt package consumed by the model client."""

    def __init__(self, paths: ProjectPaths | None = None):
        self.paths = paths or get_project_paths()
        self.loader = PromptManifestLoader(self.paths)
        self.patch_store = PromptPatchStore(self.paths)

    def _user_overlay_path(self, user_id: str, relative_file: str):
        return self.patch_store.modules_root(user_id) / relative_file

    def build_static_system_content(self, package: LoadedPromptPackage, *, user_id: str | None = None) -> str:
        chunks: list[str] = []
        for module in package.modules:
            source_path = module.path
            content = module.content
            overlay_path = self._user_overlay_path(user_id, module.spec.file) if user_id else None
            if overlay_path and overlay_path.exists():
                source_path = overlay_path
                content = overlay_path.read_text(encoding="utf-8")
            chunks.extend(
                [
                    f"<!-- module_id: {module.spec.id} | layer: {module.spec.layer} | source: {source_path} -->",
                    content.strip(),
                    "",
                ]
            )
        return "\n".join(chunks).strip()

    def build_system_content(self, runtime_context: RuntimeContext) -> tuple[str, LoadedPromptPackage]:
        package = self.loader.load()
        static_content = self.build_static_system_content(package, user_id=runtime_context.user_id)
        runtime_content = render_runtime_blocks(runtime_context)
        system_content = "\n\n".join([static_content, runtime_content]).strip()
        return system_content, package

    def build_messages(
        self,
        current_user_message: str,
        runtime_context: RuntimeContext,
        recent_messages: list[dict[str, str]] | None = None,
    ) -> PromptBuildResult:
        system_content, package = self.build_system_content(runtime_context)
        messages: list[ChatMessage] = [ChatMessage(role="system", content=system_content)]

        for item in recent_messages or []:
            role = item.get("role", "")
            content = item.get("content", "")
            if role in {"user", "assistant"} and content:
                messages.append(ChatMessage(role=role, content=content))

        messages.append(ChatMessage(role="user", content=current_user_message))
        return PromptBuildResult(
            system_content=system_content,
            messages=tuple(messages),
            loaded_package=package,
        )
