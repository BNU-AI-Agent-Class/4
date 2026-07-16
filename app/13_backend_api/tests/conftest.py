from __future__ import annotations

import pytest

from qiming_core.config.paths import get_project_paths


@pytest.fixture()
def runtime_tmp(monkeypatch, tmp_path):
    monkeypatch.setenv("QIMING_DATA_ROOT", str(tmp_path / "runtime"))
    get_project_paths.cache_clear()
    yield tmp_path / "runtime"
    get_project_paths.cache_clear()
