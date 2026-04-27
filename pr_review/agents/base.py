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
            "\n## Instructions\n"
            "Review the code changes above. For each issue found, respond in the following JSON format:\n"
            "```json\n"
            '{"summary": "brief summary", "grade": "approved|needs-fix|needs-discussion", '
            '"comments": [{"severity": "critical|high|medium|low|info", '
            '"path": "file/path", "line": 42, '
            '"message": "description of the issue", '
            '"suggestion": "how to fix it (optional)"}]}\n'
            "```\n"
            "Only report issues where you are at least 80% confident. "
            "Label uncertain findings as 'info' severity."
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
