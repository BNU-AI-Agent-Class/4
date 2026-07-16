"""Preview the active prompt package without calling a model."""

from __future__ import annotations

import argparse
import json

from qiming_core.prompt.builder import PromptPackageBuilder
from qiming_core.prompt.runtime_blocks import demo_runtime_context


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Preview Qiming active prompt package.")
    parser.add_argument("--user", default="demo", help="Demo user id.")
    parser.add_argument("--username", default=None, help="Demo username.")
    parser.add_argument("--message", required=True, help="Current user message.")
    parser.add_argument(
        "--summary-only",
        action="store_true",
        help="Print only summary metadata instead of the full prompt package.",
    )
    return parser


def main() -> None:
    args = build_arg_parser().parse_args()
    runtime_context = demo_runtime_context(user_id=args.user, username=args.username)
    builder = PromptPackageBuilder()
    result = builder.build_messages(args.message, runtime_context)

    summary = {
        "manifest": str(result.loaded_package.manifest.manifest_path),
        "manifest_name": result.loaded_package.manifest.name,
        "manifest_version": result.loaded_package.manifest.version,
        "static_modules": len(result.loaded_package.modules),
        "runtime_blocks": len(result.loaded_package.manifest.runtime_blocks),
        "system_chars": result.system_char_count,
        "message_count": len(result.messages),
        "contains_c0": "qiming.c0.v1" in result.system_content,
        "contains_agent_map": "上下文地图" in result.system_content,
    }

    print("# Prompt Preview Summary")
    print(json.dumps(summary, ensure_ascii=False, indent=2))

    if args.summary_only:
        return

    print("\n# Messages")
    for index, message in enumerate(result.messages, start=1):
        print(f"\n## Message {index}: {message.role}")
        print(message.content)


if __name__ == "__main__":
    main()
