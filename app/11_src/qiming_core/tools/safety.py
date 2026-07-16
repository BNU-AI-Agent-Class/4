"""MVP tool safety review.

This is intentionally permissive for the user's server-brain prototype, but it
still produces structured decisions and logs instead of letting model text run
commands directly.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class SafetyDecision:
    allowed: bool
    reason: str = ""


class ToolSafetyReview:
    def review(self, tool_name: str, args: dict[str, Any]) -> SafetyDecision:
        if not tool_name:
            return SafetyDecision(False, "missing_tool_name")
        if not isinstance(args, dict):
            return SafetyDecision(False, "args_must_be_object")
        if tool_name in {"server.read_file", "server.write_file_patch"}:
            path = str(args.get("path") or "")
            lowered = path.lower().replace("\\", "/")
            forbidden = [".env", "id_rsa", "id_ed25519", "authorized_keys", "/etc/shadow", "/root/.ssh", "appdata/roaming"]
            if any(item in lowered for item in forbidden):
                return SafetyDecision(False, "forbidden_path")
        if tool_name == "server.run_command":
            command = str(args.get("command") or "").lower()
            forbidden_commands = [
                "rm -rf /", "rm -fr /", "format ", "shutdown", "reboot", "mkfs", "dd if=",
                "scp ", "ssh ", "useradd ", "userdel ", "passwd ", "iptables ", "nft ",
                "systemctl stop ssh", "systemctl disable ssh", ":(){ :|:& };:", "/etc/shadow",
                "/proc/self/environ", "169.254.169.254", ".env", "authorized_keys", "id_rsa", "id_ed25519",
            ]
            if any(item in command for item in forbidden_commands):
                return SafetyDecision(False, "dangerous_command")
        return SafetyDecision(True, "allowed_by_mvp_policy")
