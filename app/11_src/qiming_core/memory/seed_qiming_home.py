"""Build a deidentified first-version Qiming meta memory from legacy experiment data."""

from __future__ import annotations

import argparse
import asyncio
import json
import re
from dataclasses import dataclass
from pathlib import Path

from qiming_core.config.paths import ProjectPaths, get_project_paths
from qiming_core.model.openrouter_client import OpenRouterClient


PHONE_RE = re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
LONG_DIGITS_RE = re.compile(r"(?<!\d)\d{6,}(?!\d)")


@dataclass(frozen=True)
class LegacyParticipant:
    source_dir: Path
    anon_id: str
    history_files: list[Path]
    chat_history_path: Path | None
    long_term_memory_path: Path | None
    information_path: Path | None


def redact_text(text: str) -> str:
    text = PHONE_RE.sub("[PHONE]", text)
    text = EMAIL_RE.sub("[EMAIL]", text)
    text = LONG_DIGITS_RE.sub("[LONG_NUMBER]", text)
    return text


def safe_read_text(path: Path, max_chars: int | None = None) -> str:
    text = path.read_text(encoding="utf-8", errors="ignore")
    text = redact_text(text)
    if max_chars is not None and len(text) > max_chars:
        return text[:max_chars] + "\n[TRUNCATED]\n"
    return text


def discover_participants(source_root: Path, limit_users: int | None = None) -> list[LegacyParticipant]:
    participants: list[LegacyParticipant] = []
    dirs = sorted([item for item in source_root.iterdir() if item.is_dir()], key=lambda p: p.name)
    if limit_users is not None:
        dirs = dirs[:limit_users]

    for index, directory in enumerate(dirs, start=1):
        history_root = directory / "history"
        history_files = sorted(history_root.glob("*.txt")) if history_root.exists() else []
        participants.append(
            LegacyParticipant(
                source_dir=directory,
                anon_id=f"P{index:04d}",
                history_files=history_files,
                chat_history_path=directory / "chat_history.json" if (directory / "chat_history.json").exists() else None,
                long_term_memory_path=directory / "long_term_memory.txt"
                if (directory / "long_term_memory.txt").exists()
                else None,
                information_path=directory / "information.json" if (directory / "information.json").exists() else None,
            )
        )
    return participants


def build_participant_material(
    participant: LegacyParticipant,
    *,
    max_history_files: int,
    max_chars_per_user: int,
) -> str:
    sections = [f"# 匿名参与者 {participant.anon_id}\n"]

    if participant.long_term_memory_path:
        sections.append("## 既有长期记忆摘要\n")
        sections.append(safe_read_text(participant.long_term_memory_path, max_chars=4000))

    if participant.information_path:
        try:
            info = json.loads(participant.information_path.read_text(encoding="utf-8-sig"))
        except Exception:
            info = {}
        metrics = info.get("metrics") if isinstance(info, dict) else None
        condition = (info.get("participant") or {}).get("condition") if isinstance(info, dict) else None
        sections.append("\n## 去标识化元信息\n")
        sections.append(
            json.dumps(
                {
                    "anon_id": participant.anon_id,
                    "condition": condition,
                    "metrics": metrics,
                },
                ensure_ascii=False,
                indent=2,
            )
        )

    selected_history = participant.history_files[:max_history_files]
    if selected_history:
        sections.append("\n## 代表性聊天片段\n")
        for file in selected_history:
            sections.append(f"\n### {file.name}\n")
            sections.append(safe_read_text(file, max_chars=max_chars_per_user // max(1, len(selected_history))))

    material = "\n".join(sections)
    if len(material) > max_chars_per_user:
        material = material[:max_chars_per_user] + "\n[TRUNCATED_USER_MATERIAL]\n"
    return material


def user_summary_prompt(material: str) -> list[dict[str, str]]:
    system = (
        "你是启明全局元记忆导入流水线中的匿名用户摘要子代理。"
        "你只提取启明作为陪伴者能学到的经验，不保留真实身份信息。"
        "输出 Markdown，禁止输出姓名、手机号、邮箱、学号、地址。"
    )
    user = (
        "请阅读下面这位匿名参与者与启明的材料，生成一份去标识化的“启明陪伴经验摘要”。\n\n"
        "请关注：有效的陪伴方式、容易机械的模式、主体性/自我表露边界、场景经验、失败经验。\n\n"
        f"{material}"
    )
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


def global_meta_prompt(summary_bundle: str, prompt_text: str, *, mode: str = "final") -> list[dict[str, str]]:
    if mode == "batch":
        task = (
            "下面是一批匿名参与者的启明陪伴经验摘要。请先综合成一份“批次元记忆草稿”。"
            "保留具体可迁移经验，不要写真实身份信息；允许内容详细一些。"
        )
    else:
        task = "下面是多位匿名参与者的启明陪伴经验摘要。请合成一版启明全局元记忆。"
    return [
        {"role": "system", "content": prompt_text},
        {
            "role": "user",
            "content": task + "\n\n" + summary_bundle,
        },
    ]


async def run_llm_user_summaries(
    participants: list[LegacyParticipant],
    out_dir: Path,
    *,
    max_history_files: int,
    max_chars_per_user: int,
    force: bool = False,
) -> list[Path]:
    client = OpenRouterClient(timeout_seconds=180, max_retries=3, retry_base_delay_seconds=2.5)
    summary_dir = out_dir / "anonymized_user_summaries"
    summary_dir.mkdir(parents=True, exist_ok=True)
    failure_log = out_dir / "llm_failures.jsonl"
    written: list[Path] = []

    for participant in participants:
        path = summary_dir / f"{participant.anon_id}.md"
        if path.exists() and path.read_text(encoding="utf-8", errors="ignore").strip() and not force:
            written.append(path)
            print(f"skip_existing {path}")
            continue

        material = build_participant_material(
            participant,
            max_history_files=max_history_files,
            max_chars_per_user=max_chars_per_user,
        )
        try:
            response = await client.chat(
                messages=user_summary_prompt(material),
                temperature=0.3,
                max_tokens=1800,
            )
        except Exception as exc:
            failure = {
                "stage": "user_summary",
                "anon_id": participant.anon_id,
                "source_dir_hash_hint": participant.source_dir.name[:4] + "***",
                "error_type": type(exc).__name__,
                "error": str(exc),
            }
            with failure_log.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(failure, ensure_ascii=False) + "\n")
            print(f"failed {participant.anon_id}: {type(exc).__name__}: {exc}")
            continue

        content = response.content.strip()
        if not content:
            failure = {
                "stage": "user_summary",
                "anon_id": participant.anon_id,
                "error_type": "EmptyModelResponse",
                "error": "model returned empty content",
            }
            with failure_log.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(failure, ensure_ascii=False) + "\n")
            print(f"failed {participant.anon_id}: empty model response")
            continue

        path.write_text(content + "\n", encoding="utf-8")
        written.append(path)
        print(f"wrote {path}")

    return written


async def run_llm_global_meta(
    out_dir: Path,
    prompt_file: Path,
    max_summary_chars: int,
    *,
    batch_size: int = 0,
    force: bool = False,
) -> Path:
    client = OpenRouterClient(timeout_seconds=240, max_retries=3, retry_base_delay_seconds=3.0)
    summary_dir = out_dir / "anonymized_user_summaries"
    summary_pairs = []
    for path in sorted(summary_dir.glob("P*.md")):
        content = path.read_text(encoding="utf-8", errors="ignore")
        summary_pairs.append((path.stem, content))
    if not summary_pairs:
        raise RuntimeError(f"No anonymized summaries found in {summary_dir}; cannot build global meta memory.")

    prompt_text = prompt_file.read_text(encoding="utf-8")

    if batch_size and batch_size > 0 and len(summary_pairs) > batch_size:
        batch_dir = out_dir / "global_batch_summaries"
        batch_dir.mkdir(parents=True, exist_ok=True)
        batch_pairs = []
        for start in range(0, len(summary_pairs), batch_size):
            batch_no = start // batch_size + 1
            batch_path = batch_dir / f"B{batch_no:04d}.md"
            if batch_path.exists() and batch_path.read_text(encoding="utf-8", errors="ignore").strip() and not force:
                print(f"skip_existing_batch {batch_path}")
                batch_pairs.append((batch_path.stem, batch_path.read_text(encoding="utf-8", errors="ignore")))
                continue

            current = summary_pairs[start : start + batch_size]
            batch_bundle = "\n".join(f"\n\n## {name}\n\n{content}" for name, content in current)
            response = await client.chat(
                messages=global_meta_prompt(batch_bundle, prompt_text, mode="batch"),
                temperature=0.35,
                max_tokens=5000,
            )
            batch_path.write_text(response.content.strip() + "\n", encoding="utf-8")
            print(f"wrote_batch {batch_path}")
            batch_pairs.append((batch_path.stem, response.content.strip()))
        summary_pairs = batch_pairs

    bundle = "\n".join(f"\n\n## {name}\n\n{content}" for name, content in summary_pairs)
    if not bundle.strip():
        raise RuntimeError(f"No anonymized summaries found in {summary_dir}; cannot build global meta memory.")
    if len(bundle) > max_summary_chars:
        bundle = bundle[:max_summary_chars] + "\n[TRUNCATED_SUMMARY_BUNDLE]\n"

    response = await client.chat(
        messages=global_meta_prompt(bundle, prompt_text, mode="final"),
        temperature=0.35,
        max_tokens=6000,
    )
    output_path = out_dir / "qiming_meta_memory_seed.md"
    output_path.write_text(response.content.strip() + "\n", encoding="utf-8")
    return output_path


def write_dry_run_report(
    participants: list[LegacyParticipant],
    out_dir: Path,
    *,
    max_history_files: int,
    max_chars_per_user: int,
) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    report = {
        "participant_count": len(participants),
        "history_file_count": sum(len(item.history_files) for item in participants),
        "has_long_term_memory_count": sum(1 for item in participants if item.long_term_memory_path),
        "max_history_files": max_history_files,
        "max_chars_per_user": max_chars_per_user,
        "participants": [
            {
                "anon_id": item.anon_id,
                "source_dir_hash_hint": f"dir_index_{idx:04d}",
                "history_files": len(item.history_files),
                "has_chat_history_json": bool(item.chat_history_path),
                "has_long_term_memory": bool(item.long_term_memory_path),
                "has_information": bool(item.information_path),
            }
            for idx, item in enumerate(participants, start=1)
        ],
    }
    path = out_dir / "import_report.json"
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    sample_dir = out_dir / "dry_run_samples"
    sample_dir.mkdir(parents=True, exist_ok=True)
    for item in participants[:3]:
        material = build_participant_material(
            item,
            max_history_files=max_history_files,
            max_chars_per_user=max_chars_per_user,
        )
        (sample_dir / f"{item.anon_id}_material_sample.md").write_text(material, encoding="utf-8")

    return path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Seed Qiming global home memory from legacy experiment data.")
    parser.add_argument("--source-root", required=True, help="Legacy cleaned data root.")
    parser.add_argument("--out-dir", help="Output directory. Defaults to 15_data_runtime/ai_global/home_seed.")
    parser.add_argument("--limit-users", type=int, default=None)
    parser.add_argument("--max-history-files", type=int, default=3)
    parser.add_argument("--max-chars-per-user", type=int, default=18000)
    parser.add_argument("--max-summary-chars", type=int, default=60000)
    parser.add_argument("--global-batch-size", type=int, default=0, help="If >0, synthesize global memory in batches first.")
    parser.add_argument("--run-llm", action="store_true", help="Actually call OpenRouter/Gemini.")
    parser.add_argument("--global-only", action="store_true", help="Only build global meta memory from existing summaries.")
    parser.add_argument("--force", action="store_true", help="Regenerate existing per-user summaries instead of resuming.")
    return parser.parse_args()


async def async_main() -> None:
    args = parse_args()
    paths: ProjectPaths = get_project_paths()
    source_root = Path(args.source_root).expanduser().resolve()
    out_dir = Path(args.out_dir).expanduser().resolve() if args.out_dir else paths.ai_global_root / "home_seed"
    prompt_file = paths.root / "7_memory" / "2_global_qiming_meta_memory" / "2_启明元记忆生成Prompt.md"

    participants = discover_participants(source_root, limit_users=args.limit_users)
    report_path = write_dry_run_report(
        participants,
        out_dir,
        max_history_files=args.max_history_files,
        max_chars_per_user=args.max_chars_per_user,
    )
    print(f"participants={len(participants)}")
    print(f"report={report_path}")

    if not args.run_llm:
        print("dry_run=true; add --run-llm to call the model")
        return

    if not args.global_only:
        await run_llm_user_summaries(
            participants,
            out_dir,
            max_history_files=args.max_history_files,
            max_chars_per_user=args.max_chars_per_user,
            force=args.force,
        )

    output_path = await run_llm_global_meta(
        out_dir,
        prompt_file,
        args.max_summary_chars,
        batch_size=args.global_batch_size,
        force=args.force,
    )
    print(f"global_meta_memory_seed={output_path}")


def main() -> None:
    asyncio.run(async_main())


if __name__ == "__main__":
    main()
