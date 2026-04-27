from __future__ import annotations

from typing import Any

from pr_review.context import ReviewStrategy
from pr_review.deepseek_client import DeepSeekClient
from pr_review.models import AgentResult, FileDiff, ReviewComment


class BaseAgent:
    """Base class for review agents.

    Subclasses override SYSTEM_PROMPT_TEMPLATE to define their review focus.
    """

    name: str = "base"
    system_prompt_template: str = ""

    def __init__(self) -> None:
        self.client = DeepSeekClient()

    def build_system_prompt(self, project_context: str = "") -> str:
        prompt = self.system_prompt_template
        if project_context:
            prompt += f"\n\n## Project Context\n{project_context}"
        return prompt

    def build_user_prompt(self, files: list[FileDiff], file_contexts: dict[str, str], strategy: ReviewStrategy) -> str:
        parts = ["## Changed Files\n"]
        for f in files:
            parts.append(f"### {f.path} ({f.status})\n")
            if f.diff:
                parts.append(f"```diff\n{f.diff}\n```\n")
            full = file_contexts.get(f.path, "")
            if full:
                parts.append(f"Full file context:\n```\n{full}\n```\n")

        parts.append(
            "\n## 审查要求\n"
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

    def parse_result(self, raw: dict[str, Any]) -> AgentResult:
        comments_data = raw.get("comments", [])
        comments = [ReviewComment(**c) for c in comments_data]
        return AgentResult(
            agent=self.name,
            summary=raw.get("summary", ""),
            grade=raw.get("grade", "needs-discussion"),
            comments=comments,
        )

    async def review(
        self,
        files: list[FileDiff],
        file_contexts: dict[str, str],
        strategy: ReviewStrategy,
        project_context: str = "",
    ) -> AgentResult:
        messages = [
            {"role": "system", "content": self.build_system_prompt(project_context)},
            {"role": "user", "content": self.build_user_prompt(files, file_contexts, strategy)},
        ]
        raw = await self.client.chat_completion(messages)
        return self.parse_result(raw)

    async def review_single_file(
        self,
        file: FileDiff,
        file_content: str,
        project_context: str = "",
    ) -> AgentResult:
        """Phase 1: review a single file independently."""
        file_contexts = {file.path: file_content}
        messages = [
            {"role": "system", "content": self.build_system_prompt(project_context)},
            {"role": "user", "content": self.build_user_prompt([file], file_contexts, ReviewStrategy.SINGLE_PASS)},
        ]
        raw = await self.client.chat_completion(messages)
        return self.parse_result(raw)

    async def review_cross_file(
        self,
        files: list[FileDiff],
        file_contexts: dict[str, str],
        phase1_summary: str,
        project_context: str = "",
    ) -> AgentResult:
        """Phase 2: cross-file consistency check based on diffs and phase 1 results."""
        parts = ["## Diffs Overview (all files, full context omitted)\n"]
        for f in files:
            parts.append(f"### {f.path} ({f.status})\n")
            if f.diff:
                parts.append(f"```diff\n{f.diff}\n```\n")

        parts.append(f"\n## Phase 1 Findings\n{phase1_summary}")

        parts.append(
            "\n## 跨文件审查要求\n"
            "以上是所有文件的 diff 摘要以及 Phase 1 的逐文件审查结果。\n"
            "请重点检查跨文件的关联问题：\n"
            "- 函数调用链中参数类型或数量是否匹配\n"
            "- 接口变更是否所有调用方都已更新\n"
            "- 不同文件之间是否存在重复或冲突的逻辑\n"
            "- 数据流跨文件时是否存在一致性问题\n"
            "只报告你至少 80% 确信的跨文件问题。\n"
            "输出 JSON 格式与单文件审查相同。"
        )

        messages = [
            {"role": "system", "content": self.build_system_prompt(project_context)},
            {"role": "user", "content": "\n".join(parts)},
        ]
        raw = await self.client.chat_completion(messages)
        return self.parse_result(raw)
