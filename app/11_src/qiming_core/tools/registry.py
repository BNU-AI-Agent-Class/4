"""Tool registry for Qiming Agent Core."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ToolDefinition:
    name: str
    supports_blocking: bool
    supports_async: bool
    description: str


class ToolRegistry:
    def __init__(self):
        self._tools: dict[str, ToolDefinition] = {
            "context.retrieve": ToolDefinition("context.retrieve", True, False, "Read a named prompt, memory, or Qiming Home context block."),
            "logs.list": ToolDefinition("logs.list", True, False, "List Qiming runtime log files. Args: limit."),
            "logs.search": ToolDefinition("logs.search", True, False, "Search Qiming runtime logs. Args: query, file, limit."),
            "logs.tail": ToolDefinition("logs.tail", True, False, "Read the newest lines of a Qiming log. Args: file, lines."),
            "memory.user_heartbeat": ToolDefinition("memory.user_heartbeat", False, True, "Summarize new messages into the current user's long-term memory."),
            "memory.qiming_global_heartbeat": ToolDefinition("memory.qiming_global_heartbeat", False, True, "Update Qiming's deidentified global meta memory."),
            "memory.read_user_long_term": ToolDefinition("memory.read_user_long_term", True, False, "Read the current user's long-term memory. Args: max_chars."),
            "memory.read_qiming_global": ToolDefinition("memory.read_qiming_global", True, False, "Read Qiming global meta memory. Args: max_chars."),
            "prompt.patch_request": ToolDefinition("prompt.patch_request", False, True, "Submit a versioned request to evolve this user's prompt branch."),
            "runtime.resolve_path": ToolDefinition("runtime.resolve_path", True, False, "Resolve real project, data, memory, and log paths. Args: kind or index."),
            "server.find_file": ToolDefinition("server.find_file", True, False, "Find files recursively. Args: root, pattern, limit."),
            "server.list_dir": ToolDefinition("server.list_dir", True, False, "List a directory. Args: path, limit."),
            "server.read_file": ToolDefinition("server.read_file", True, False, "Read a server file. Args: path, max_chars."),
            "server.rollback_file_version": ToolDefinition("server.rollback_file_version", True, False, "Restore a file from a server.write_file_patch version. Args: version_id."),
            "server.run_command": ToolDefinition("server.run_command", True, True, "Run a broad non-root shell command in the project/data workspace. Public curl is allowed; secrets and destructive system operations are denied."),
            "server.search_text": ToolDefinition("server.search_text", True, False, "Search text under project/data directories. Args: root, query, limit."),
            "server.service_logs": ToolDefinition("server.service_logs", True, False, "Read recent journal logs for a Qiming service. Args: service, lines."),
            "server.service_status": ToolDefinition("server.service_status", True, False, "Inspect a Qiming systemd service. Args: service."),
            "server.write_file_patch": ToolDefinition("server.write_file_patch", True, True, "Versioned replace/append/overwrite under project/data; Python and JSON are validated before atomic write."),
            "usage.query": ToolDefinition("usage.query", True, False, "Read this user's model token, latency, failure, and cost usage. previous_turn aggregates every model call in the prior user turn; the current planning turn is excluded by default. Args: limit, exclude_current_call (default true)."),
            "web.request": ToolDefinition("web.request", True, False, "Request a public HTTP(S) URL with GET or POST. Private networks, metadata endpoints, cookies, and authorization forwarding are blocked."),
        }

    def get(self, name: str) -> ToolDefinition | None:
        return self._tools.get(name)

    def names(self) -> list[str]:
        return sorted(self._tools)

    def prompt_catalog(self) -> list[dict[str, object]]:
        """Return the registry as the model-facing runtime tool catalog."""

        catalog: list[dict[str, object]] = []
        for name in self.names():
            definition = self._tools[name]
            blocking_modes: list[str] = []
            if definition.supports_blocking:
                blocking_modes.append("blocking")
            if definition.supports_async:
                blocking_modes.append("async")
            catalog.append(
                {
                    "tool_name": definition.name,
                    "blocking_modes": blocking_modes,
                    "description": definition.description,
                }
            )
        return catalog
