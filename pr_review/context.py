from __future__ import annotations

from pr_review.analysis.ast_utils import build_file_context, format_context_for_prompt
from pr_review.github_client import GitHubClient
from pr_review.models import FileDiff, PRInfo

CHARS_PER_TOKEN = 4
MODEL_LIMIT_TOKENS = 128_000
RESERVED_TOKENS = 20_000
CONTEXT_WINDOW_TOKENS = MODEL_LIMIT_TOKENS - RESERVED_TOKENS
MAX_FILE_CHARS = 200_000


def estimate_token_count(text: str) -> int:
    return len(text) // CHARS_PER_TOKEN


async def fetch_file_contents(
    client: GitHubClient,
    pr_info: PRInfo,
    files: list[FileDiff],
) -> dict[str, str]:
    """Fetch raw file content for each changed file."""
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
                content = content[:MAX_FILE_CHARS] + "\n# ... (truncated)"
            contexts[f.path] = content
        except Exception:
            contexts[f.path] = ""
    return contexts


def build_review_prompt(
    files: list[FileDiff],
    file_contents: dict[str, str],
    project_context: str = "",
) -> str:
    """Build a structured review prompt from changed files using AST analysis.

    For Python files, extracts changed functions, same-file callers, and
    import dependencies. For other files, includes the diff.
    """
    parts = ["## 变更概览\n"]
    parts.append(f"本次 PR 共变更 {len(files)} 个文件。\n")

    for f in files:
        raw_content = file_contents.get(f.path, "")
        ctx = build_file_context(f.path, f.status, f.diff, raw_content)
        parts.append(format_context_for_prompt(ctx))
        parts.append("")

    parts.append("## 审查要求")
    parts.append(
        "根据上面的规则审查代码变更。对每个发现的问题，按以下 JSON 格式输出：\n"
        "```json\n"
        '{"summary": "简要总结", "grade": "approved|needs-fix|needs-discussion", '
        '"comments": [{"severity": "critical|high|medium|low|info", '
        '"path": "file/path", "line": 42, '
        '"message": "问题描述（中文）", '
        '"suggestion": "修复建议（中文）"}]}\n'
        "```\n"
        "只在至少 80% 确信的情况下才报告问题。"
        "不确定的发现标记为 'info' 级别。"
    )

    prompt = "\n".join(parts)

    # Check if total tokens exceed context window
    total_tokens = estimate_token_count(prompt)
    if total_tokens > CONTEXT_WINDOW_TOKENS:
        return _strip_callers(prompt, files, file_contents)

    return prompt


def _strip_callers(
    prompt: str,
    files: list[FileDiff],
    file_contents: dict[str, str],
) -> str:
    """Fallback: rebuild prompt without caller source code to reduce size."""
    parts = ["## 变更概览\n"]
    parts.append(f"本次 PR 共变更 {len(files)} 个文件（上下文较大，已省略调用方代码）。\n")

    for f in files:
        raw_content = file_contents.get(f.path, "")
        ctx = build_file_context(f.path, f.status, f.diff, raw_content)
        # Build a minimal version: diff + changed functions only
        ctx_parts = [f"### {f.path} ({f.status})"]
        if ctx.diff:
            ctx_parts.append(f"```diff\n{ctx.diff[:3000]}\n```")
        if ctx.changed_functions:
            ctx_parts.append(f"\n**改动涉及的函数：**")
            for func in ctx.changed_functions:
                ctx_parts.append(f"- `{func.name}()` (L{func.start_line}-L{func.end_line}) — {len(func.code)} 字符")
        if ctx.callers:
            caller_names = [c.name for c in ctx.callers]
            ctx_parts.append(f"\n**同文件调用方：** {', '.join(f'`{n}()`' for n in caller_names)}")
        if ctx.imports:
            internal = [i for i in ctx.imports if i.is_internal]
            if internal:
                names = [f"`from {i.module} import {', '.join(i.names)}`" for i in internal]
                ctx_parts.append(f"**内部引用：** {'; '.join(names)}")
        parts.append("\n".join(ctx_parts))
        parts.append("")

    parts.append("## 审查要求")
    parts.append(
        "根据上面的规则审查代码变更。对每个发现的问题，按以下 JSON 格式输出：\n"
        "```json\n"
        '{"summary": "简要总结", "grade": "approved|needs-fix|needs-discussion", '
        '"comments": [{"severity": "critical|high|medium|low|info", '
        '"path": "file/path", "line": 42, '
        '"message": "问题描述（中文）", '
        '"suggestion": "修复建议（中文）"}]}\n'
        "```\n"
        "只在至少 80% 确信的情况下才报告问题。"
        "不确定的发现标记为 'info' 级别。"
    )
    return "\n".join(parts)
