from __future__ import annotations

import json
from typing import Any

import click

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
        debug: bool = False,
    ) -> AgentResult:
        """Run review using a pre-built context prompt."""
        system_prompt = self.build_system_prompt(project_context)
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": prompt},
        ]

        if debug:
            click.secho(f"\n{'='*60}", fg="cyan")
            click.secho(f"🔧 [{self.name}] 系统提示词:", fg="cyan", bold=True)
            click.secho(f"{'='*60}", fg="cyan")
            click.echo(system_prompt[:3000])
            if len(system_prompt) > 3000:
                click.secho(f"\n... (共 {len(system_prompt)} 字符，已截断)")
            click.secho(f"\n{'='*60}", fg="yellow")
            click.secho(f"📥 [{self.name}] 用户输入:", fg="yellow", bold=True)
            click.secho(f"{'='*60}", fg="yellow")
            click.echo(prompt[:5000])
            if len(prompt) > 5000:
                click.secho(f"\n... (共 {len(prompt)} 字符，已截断)")

        raw = await self.client.chat_completion(messages)

        if debug:
            click.secho(f"\n{'='*60}", fg="green")
            click.secho(f"📤 [{self.name}] 模型输出:", fg="green", bold=True)
            click.secho(f"{'='*60}", fg="green")
            click.echo(json.dumps(raw, ensure_ascii=False, indent=2))
            click.secho(f"{'='*60}\n", fg="cyan")

        return self.parse_result(raw)
