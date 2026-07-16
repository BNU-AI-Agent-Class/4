"""Load active prompt modules from active_prompt_manifest.json."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from qiming_core.config.paths import ProjectPaths, get_project_paths
from qiming_core.prompt.manifest import ActivePromptManifest, LoadedPromptModule


@dataclass(frozen=True)
class LoadedPromptPackage:
    manifest: ActivePromptManifest
    modules: tuple[LoadedPromptModule, ...]

    @property
    def static_char_count(self) -> int:
        return sum(module.char_count for module in self.modules)


class PromptManifestLoader:
    """Read, validate, and load the active prompt manifest."""

    def __init__(self, paths: ProjectPaths | None = None):
        self.paths = paths or get_project_paths()

    def load_manifest(self, manifest_path: Path | None = None) -> ActivePromptManifest:
        path = manifest_path or self.paths.active_prompt_manifest
        if not path.exists():
            raise FileNotFoundError(f"Active prompt manifest not found: {path}")
        data = json.loads(path.read_text(encoding="utf-8"))
        manifest = ActivePromptManifest.from_dict(data, path)
        if not manifest.static_modules:
            raise ValueError(f"Active manifest has no static modules: {path}")
        return manifest

    def module_path(self, manifest: ActivePromptManifest, relative_file: str) -> Path:
        return (self.paths.prompt_root / manifest.base_dir / relative_file).resolve()

    def load(self, manifest_path: Path | None = None) -> LoadedPromptPackage:
        manifest = self.load_manifest(manifest_path)
        modules: list[LoadedPromptModule] = []
        missing: list[str] = []

        for spec in manifest.static_modules:
            path = self.module_path(manifest, spec.file)
            if not path.exists():
                missing.append(f"{spec.id}: {path}")
                continue
            content = path.read_text(encoding="utf-8")
            modules.append(LoadedPromptModule(spec=spec, path=path, content=content))

        if missing:
            raise FileNotFoundError("Missing active prompt modules:\n" + "\n".join(missing))

        return LoadedPromptPackage(manifest=manifest, modules=tuple(modules))


def main() -> None:
    loader = PromptManifestLoader()
    package = loader.load()
    print(f"manifest={package.manifest.manifest_path}")
    print(f"name={package.manifest.name}")
    print(f"version={package.manifest.version}")
    print(f"static_modules={len(package.modules)}")
    print(f"runtime_blocks={len(package.manifest.runtime_blocks)}")
    print(f"static_chars={package.static_char_count}")
    print("modules:")
    for module in package.modules:
        print(f"- {module.spec.id} [{module.spec.layer}] chars={module.char_count}")


if __name__ == "__main__":
    main()
