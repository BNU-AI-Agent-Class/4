"""Project path discovery.

The project intentionally keeps docs, prompts, source code, and runtime data in
numbered folders. This module is the single place that knows those locations.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path


ROOT_MARKER = Path("3_prompt") / "active_prompt_manifest.json"


@dataclass(frozen=True)
class ProjectPaths:
    """Resolved filesystem paths for the local Qiming project."""

    root: Path

    @property
    def src_root(self) -> Path:
        return self.root / "11_src"

    @property
    def backend_root(self) -> Path:
        return self.root / "13_backend_api"

    @property
    def frontend_root(self) -> Path:
        return self.root / "12_frontend"

    @property
    def prompt_root(self) -> Path:
        return self.root / "3_prompt"

    @property
    def prompt_modules_root(self) -> Path:
        return self.prompt_root / "2_prompt_modules"

    @property
    def active_prompt_manifest(self) -> Path:
        return self.prompt_root / "active_prompt_manifest.json"

    @property
    def model_config_root(self) -> Path:
        return self.root / "4_model_config"

    @property
    def env_file(self) -> Path:
        return self.model_config_root / ".env"

    @property
    def data_root(self) -> Path:
        configured = os.getenv("QIMING_DATA_ROOT")
        if configured:
            return Path(configured).expanduser().resolve()
        return self.root / "15_data_runtime"

    @property
    def ai_global_root(self) -> Path:
        return self.data_root / "ai_global"

    @property
    def users_root(self) -> Path:
        return self.data_root / "users"

    @property
    def logs_root(self) -> Path:
        return self.data_root / "logs"

    @property
    def queues_root(self) -> Path:
        return self.data_root / "queues"

    def ensure_runtime_dirs(self) -> None:
        """Create runtime directories that are safe to initialize."""

        for path in (
            self.ai_global_root,
            self.users_root,
            self.logs_root,
            self.queues_root / "tool_jobs",
            self.queues_root / "heartbeat_jobs",
            self.queues_root / "prompt_patch_jobs",
        ):
            path.mkdir(parents=True, exist_ok=True)


def discover_project_root(start: Path | None = None) -> Path:
    """Find the project root by env override or by walking upward."""

    configured = os.getenv("QIMING_PROJECT_ROOT")
    if configured:
        root = Path(configured).expanduser().resolve()
        if not (root / ROOT_MARKER).exists():
            raise FileNotFoundError(f"QIMING_PROJECT_ROOT does not contain {ROOT_MARKER}: {root}")
        return root

    current = (start or Path(__file__)).resolve()
    for candidate in (current, *current.parents):
        if (candidate / ROOT_MARKER).exists():
            return candidate

    raise FileNotFoundError(
        "Could not discover Qiming project root. Set QIMING_PROJECT_ROOT or run inside the project."
    )


@lru_cache(maxsize=1)
def get_project_paths() -> ProjectPaths:
    return ProjectPaths(discover_project_root())


def main() -> None:
    paths = get_project_paths()
    paths.ensure_runtime_dirs()
    print(f"root={paths.root}")
    print(f"src_root={paths.src_root}")
    print(f"prompt_root={paths.prompt_root}")
    print(f"active_prompt_manifest={paths.active_prompt_manifest}")
    print(f"data_root={paths.data_root}")
    print(f"logs_root={paths.logs_root}")


if __name__ == "__main__":
    main()
