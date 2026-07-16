"""Small JSON file storage utilities."""

from __future__ import annotations

import json
import os
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any


class FileStore:
    """Read and write JSON files with conservative defaults."""

    def ensure_dir(self, path: Path) -> Path:
        path.mkdir(parents=True, exist_ok=True)
        return path

    def read_text(self, path: Path, default: str = "") -> str:
        if not path.exists():
            return default
        return path.read_text(encoding="utf-8")

    def write_text(self, path: Path, content: str) -> None:
        self.ensure_dir(path.parent)
        with self.locked(path):
            temp_path = self._temp_path(path)
            temp_path.write_text(content, encoding="utf-8")
            os.replace(temp_path, path)

    def read_json(self, path: Path, default: Any) -> Any:
        if not path.exists():
            return default
        try:
            return json.loads(path.read_text(encoding="utf-8-sig"))
        except json.JSONDecodeError:
            return default

    def write_json(self, path: Path, value: Any) -> None:
        self.ensure_dir(path.parent)
        with self.locked(path):
            temp_path = self._temp_path(path)
            temp_path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(temp_path, path)

    def update_json(self, path: Path, default: Any, updater) -> Any:
        self.ensure_dir(path.parent)
        with self.locked(path):
            value = self.read_json(path, default)
            updated = updater(value)
            temp_path = self._temp_path(path)
            temp_path.write_text(json.dumps(updated, ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(temp_path, path)
            return updated

    def _temp_path(self, path: Path) -> Path:
        ident = f"{os.getpid()}_{threading.get_ident()}"
        return path.with_name(f"{path.name}.{ident}.tmp")

    @contextmanager
    def locked(self, path: Path):
        lock_path = path.with_name(f"{path.name}.lock")
        self.ensure_dir(lock_path.parent)
        with lock_path.open("a+b") as handle:
            if os.name == "nt":
                import msvcrt

                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
                try:
                    yield
                finally:
                    handle.seek(0)
                    msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
                try:
                    yield
                finally:
                    fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
