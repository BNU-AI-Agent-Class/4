"""Process queued async tool jobs."""

from __future__ import annotations

import argparse
import json
import time

from qiming_core.config.paths import ProjectPaths, get_project_paths
from qiming_core.storage.tool_job_store import ToolJobStore
from qiming_core.tools.executors import ToolExecutionError, ToolExecutors


class ToolWorker:
    def __init__(self, paths: ProjectPaths | None = None):
        self.paths = paths or get_project_paths()
        self.store = ToolJobStore(self.paths)
        self.executors = ToolExecutors(self.paths)

    def process_pending(self, limit: int = 20) -> list[dict]:
        results = []
        for job in self.store.list_jobs(status="queued", limit=limit):
            results.append(self.process_job(job))
        return results

    def process_job(self, job: dict) -> dict:
        running = self.store.mark_running(job)
        try:
            result = self.executors.execute(
                str(running.get("tool_name") or ""),
                running.get("args") if isinstance(running.get("args"), dict) else {},
                user_id=str(running.get("user_id") or ""),
                conversation_id=str(running.get("conversation_id") or ""),
            )
            return self.store.mark_completed(running, result)
        except (ToolExecutionError, Exception) as exc:
            return self.store.mark_failed(running, str(exc))


def main() -> None:
    parser = argparse.ArgumentParser(description="Run queued Qiming tool jobs.")
    parser.add_argument("--limit", type=int, default=20)
    parser.add_argument("--watch", action="store_true")
    parser.add_argument("--interval", type=float, default=5.0)
    args = parser.parse_args()

    worker = ToolWorker()
    if args.watch:
        while True:
            results = worker.process_pending(limit=args.limit)
            if results:
                print(json.dumps(results, ensure_ascii=False, indent=2))
            time.sleep(args.interval)
    else:
        print(json.dumps(worker.process_pending(limit=args.limit), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
