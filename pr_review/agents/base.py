from __future__ import annotations

from typing import Any

from pr_review.deepseek_client import DeepSeekClient
from pr_review.models import AgentResult, ReviewComment


class BaseAgent:
    """Base class for review agents.

    Subclasses override system_prompt_template to define their review focus.
    """

    name: str = "base"
    system_prompt_template: str = ""

    def __init__(self) -> None:
        self.client = DeepSeekClient()

    def build_system_prompt(self, project_context: str = "") -> str:
        prompt = self.system_prompt_template
        if project_context:
            prompt += f"\n\n## 项目上下文\n{project_context}"
        return prompt

    def parse_result(self, raw: dict[str, Any]) -> AgentResult:
        comments_data = raw.get("comments", [])
        comments = [ReviewComment(**c) for c in comments_data]
        return AgentResult(
            agent=self.name,
            summary=raw.get("summary", ""),
            grade=raw.get("grade", "needs-discussion"),
            comments=comments,
        )

    async def review_with_prompt(
        self,
        prompt: str,
        project_context: str = "",
    ) -> AgentResult:
        """Run review using a pre-built context prompt."""
        messages = [
            {"role": "system", "content": self.build_system_prompt(project_context)},
            {"role": "user", "content": prompt},
        ]
        raw = await self.client.chat_completion(messages)
        return self.parse_result(raw)
