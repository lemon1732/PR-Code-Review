from __future__ import annotations

import asyncio
import time
from typing import Any

import click

from pr_review.agents import SecurityAgent, LogicAgent, StyleAgent
from pr_review.agents.base import BaseAgent
from pr_review.config import ProjectContextConfig
from pr_review.context import build_review_prompt, fetch_file_contents
from pr_review.github_client import GitHubClient, parse_pr_url
from pr_review.models import AgentResult, ReviewComment, ReviewDraft

AGENT_NAMES = {"security": "安全审查", "logic": "逻辑审查", "style": "风格审查"}


def _deduplicate(comments: list[ReviewComment]) -> list[ReviewComment]:
    seen: set[tuple[str, int, str]] = set()
    unique: list[ReviewComment] = []
    for c in comments:
        key = (c.path, c.line, c.message.strip().lower())
        if key not in seen:
            seen.add(key)
            unique.append(c)
    return unique


def _sort_comments(comments: list[ReviewComment]) -> list[ReviewComment]:
    severity_order = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}
    return sorted(comments, key=lambda c: (severity_order.get(c.severity, 5), c.path, c.line))


def _filter_info_comments(comments: list[ReviewComment], verbose: bool) -> list[ReviewComment]:
    if verbose:
        return comments
    return [c for c in comments if c.severity != "info"]


def _build_review_body(results: list[AgentResult]) -> str:
    sections = ["## PR 代码审查报告\n"]
    worst_grade = "approved"
    grade_labels = {"approved": "通过", "needs-fix": "需修复", "needs-discussion": "需讨论"}

    for result in results:
        grade_icon = {"approved": "✅", "needs-fix": "⚠️", "needs-discussion": "💬"}
        icon = grade_icon.get(result.grade, "❓")
        name = AGENT_NAMES.get(result.agent, result.agent.title())
        sections.append(f"### {icon} {name}")
        sections.append(f"**评级：** {grade_labels.get(result.grade, result.grade)}")
        sections.append(f"**总结：** {result.summary}")
        sections.append("")

        if result.grade == "needs-fix":
            worst_grade = "needs-fix"
        elif result.grade == "needs-discussion" and worst_grade == "approved":
            worst_grade = "needs-discussion"

    sections.append("---")
    sections.append(f"**总体：{grade_labels.get(worst_grade, worst_grade)}**")
    return "\n".join(sections)


def _build_github_comments(comments: list[ReviewComment]) -> list[dict[str, Any]]:
    github_comments = []
    for c in comments:
        github_comments.append({
            "path": c.path,
            "line": c.line,
            "body": f"**[{c.severity.upper()}]** {c.message}"
            + (f"\n\n> 💡 {c.suggestion}" if c.suggestion else ""),
        })
    return github_comments


async def run_review(
    pr_url: str,
    *,
    agents: list[str] | None = None,
    action: str = "COMMENT",
    dry_run: bool = False,
    verbose: bool = False,
    debug: bool = False,
) -> dict[str, Any]:
    if agents is None:
        agents = ["security", "logic", "style"]

    click.echo("🔍 解析 PR 链接...")
    owner, repo, pull_number = parse_pr_url(pr_url)
    click.echo(f"   仓库: {owner}/{repo}  PR: #{pull_number}")

    click.echo("📡 连接 GitHub API...")
    gh = GitHubClient()
    project_config = ProjectContextConfig()

    click.echo("📥 拉取 PR 信息...")
    pr_info = await gh.get_pr_info(owner, repo, pull_number)
    click.echo(f"   标题: {pr_info.title}")
    click.echo(f"   作者: {pr_info.author}")

    click.echo("📄 拉取变更文件列表...")
    files = await gh.get_pr_files(owner, repo, pull_number)
    click.echo(f"   共 {len(files)} 个文件变更")
    if not files:
        return {"status": "skipped", "reason": "PR 没有文件变更"}

    click.echo("📖 拉取文件内容...")
    file_contents = await fetch_file_contents(gh, pr_info, files)

    click.echo("🔬 构建审查上下文...")
    project_ctx = project_config.system_prompt_suffix if not project_config.is_empty else ""
    if project_ctx:
        click.echo("📁 已加载项目上下文配置")

    review_prompt = build_review_prompt(files, file_contents, project_ctx)

    agent_map: dict[str, BaseAgent] = {
        "security": SecurityAgent(),
        "logic": LogicAgent(),
        "style": StyleAgent(),
    }
    selected: list[BaseAgent] = [agent_map[name] for name in agents if name in agent_map]
    agent_names_cn = [AGENT_NAMES.get(a.name, a.name) for a in selected]

    start = time.time()
    click.echo(f"🤖 启动 Agent: {' / '.join(agent_names_cn)}")

    tasks = [
        agent.review_with_prompt(review_prompt, project_ctx, debug=debug)
        for agent in selected
    ]
    raw_results: list[AgentResult | BaseException] = await asyncio.gather(*tasks, return_exceptions=True)
    final_results = _handle_agent_results(raw_results, selected)

    elapsed = time.time() - start

    all_comments = _deduplicate(
        [c for r in final_results for c in r.comments]
    )
    all_comments = _sort_comments(all_comments)
    all_comments = _filter_info_comments(all_comments, verbose)

    review_body = _build_review_body(final_results)
    github_comments = _build_github_comments(all_comments)

    draft = ReviewDraft(body=review_body, event=action, comments=github_comments)

    click.echo(f"⏱️  审查完成，耗时 {elapsed:.1f} 秒")
    click.echo(f"📊 共发现 {len(all_comments)} 个问题")

    if dry_run:
        return {
            "status": "dry_run",
            "pr": pr_info.full_name,
            "review_body": review_body,
            "comments": [c.model_dump() for c in all_comments],
            "agent_results": [r.model_dump() for r in final_results],
        }

    click.echo("📤 发布审查结果到 GitHub...")
    post_result = await gh.post_review(owner, repo, pull_number, draft)
    click.echo("✅ 已发布！")
    return {
        "status": "posted",
        "review_id": post_result.get("id"),
        "pr": pr_info.full_name,
        "review_body": review_body,
        "comments": [c.model_dump() for c in all_comments],
        "agent_results": [r.model_dump() for r in final_results],
    }


async def post_saved_review(pr_url: str, saved_path: str) -> dict[str, Any]:
    """Load a saved review result and post it to GitHub without re-running AI."""
    import json

    owner, repo, pull_number = parse_pr_url(pr_url)

    with open(saved_path, encoding="utf-8") as f:
        data = json.load(f)

    body = data.get("review_body", "")
    comments = data.get("comments", [])

    github_comments = _build_github_comments([
        ReviewComment(**c) if isinstance(c, dict) else c
        for c in comments
    ])

    draft = ReviewDraft(body=body, event="COMMENT", comments=github_comments)

    gh = GitHubClient()
    post_result = await gh.post_review(owner, repo, pull_number, draft)

    click.echo(f"\n✅ 已从 {saved_path} 发布审查结果！")
    click.echo(f"PR: {data.get('pr', pr_url)}")
    click.echo(f"Review ID: {post_result.get('id')}")

    return {
        "status": "posted",
        "review_id": post_result.get("id"),
        "pr": data.get("pr", f"{owner}/{repo}#{pull_number}"),
    }


def _handle_agent_results(
    raw_results: list[AgentResult | BaseException],
    selected: list[BaseAgent],
) -> list[AgentResult]:
    final: list[AgentResult] = []
    for i, r in enumerate(raw_results):
        if isinstance(r, Exception):
            name = AGENT_NAMES.get(selected[i].name, selected[i].name)
            click.echo(f"   ⚠️ {name} 执行失败: {r}")
            final.append(
                AgentResult(
                    agent=selected[i].name if i < len(selected) else "unknown",
                    summary=f"Agent 执行失败: {r}",
                    grade="needs-discussion",
                    comments=[],
                )
            )
        else:
            final.append(r)
    return final
