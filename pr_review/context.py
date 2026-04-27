from __future__ import annotations

from enum import auto, Enum
from pathlib import Path

from pr_review.github_client import GitHubClient
from pr_review.models import FileDiff, PRInfo

CHARS_PER_TOKEN = 4
MODEL_LIMIT_TOKENS = 128_000
RESERVED_TOKENS = 20_000
CONTEXT_WINDOW_TOKENS = MODEL_LIMIT_TOKENS - RESERVED_TOKENS
CONTEXT_SURROUND_LINES = 30
MAX_FILE_CHARS = 200_000


class ReviewStrategy(Enum):
    SINGLE_PASS = auto()
    TWO_PHASE = auto()


def estimate_token_count(text: str) -> int:
    return len(text) // CHARS_PER_TOKEN


def decide_strategy(files: list[FileDiff], file_contents: dict[str, str]) -> ReviewStrategy:
    total_chars = 0
    for f in files:
        total_chars += len(f.diff)
        total_chars += len(file_contents.get(f.path, ""))

    total_tokens = total_chars // CHARS_PER_TOKEN

    if total_tokens <= CONTEXT_WINDOW_TOKENS:
        return ReviewStrategy.SINGLE_PASS
    else:
        return ReviewStrategy.TWO_PHASE


def truncate_context(text: str, max_tokens: int, diff: str = "") -> str:
    """Truncate file context to fit within max_tokens, preserving diff-related areas."""
    max_chars = max_tokens * CHARS_PER_TOKEN
    if len(text) <= max_chars:
        return text

    if diff:
        diff_lines = set()
        for line in diff.split("\n"):
            if line.startswith("@@ "):
                parts = line.split(" ")
                new_line_info = parts[2]
                start_line = int(new_line_info.split(",")[0][1:])
                for i in range(
                    max(1, start_line - CONTEXT_SURROUND_LINES),
                    start_line + CONTEXT_SURROUND_LINES + 50,
                ):
                    diff_lines.add(i)

        lines = text.split("\n")
        kept: list[str] = []
        for i, line_text in enumerate(lines, 1):
            if i in diff_lines:
                kept.append(line_text)

        result = "\n".join(kept)
        if len(result) <= max_chars:
            return result
        if kept:
            return "\n".join(kept[: max_chars // 8]) + "\n# ... (truncated)"

    return text[:max_chars] + "\n# ... (truncated)"


async def fetch_file_contexts(
    client: GitHubClient,
    pr_info: PRInfo,
    files: list[FileDiff],
) -> dict[str, str]:
    """Fetch full file content for each changed file."""
    contexts: dict[str, str] = {}
    for f in files:
        if f.status == "deleted":
            contexts[f.path] = ""
            continue
        try:
            content = await client.get_file_content(
                pr_info.owner, pr_info.repo, f.path, pr_info.head_branch
            )
            if len(content) > MAX_FILE_CHARS:
                content = truncate_context(content, MAX_FILE_CHARS // CHARS_PER_TOKEN, f.diff)
            contexts[f.path] = content
        except Exception:
            contexts[f.path] = ""
    return contexts


def group_files_by_directory(files: list[FileDiff]) -> list[list[FileDiff]]:
    """Group files by their parent directory.

    Files in the same directory are likely related, so they should be
    reviewed together in Phase 1 to preserve cross-file context.
    """
    groups: dict[str, list[FileDiff]] = {}
    for f in files:
        dir_name = str(Path(f.path).parent) if Path(f.path).parent != Path(".") else "__root__"
        if dir_name not in groups:
            groups[dir_name] = []
        groups[dir_name].append(f)
    return list(groups.values())
