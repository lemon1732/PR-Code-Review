from __future__ import annotations

import asyncio
import time
from typing import Any

import click

from pr_review.agents import SecurityAgent, LogicAgent, StyleAgent
from pr_review.agents.base import BaseAgent
from pr_review.config import ProjectContextConfig
from pr_review.context import (
    decide_strategy,
    fetch_file_contexts,
    group_files_by_directory,
    ReviewStrategy,
)
from pr_review.deepseek_client import DeepSeekClient
from pr_review.github_client import GitHubClient, parse_pr_url
from pr_review.models import AgentResult, FileDiff, ReviewComment, ReviewDraft

AGENT_NAMES = {"security": "安全审查", "logic": "逻辑审查", "style": "风格审查"}
STRATEGY_LABELS = {ReviewStrategy.SINGLE_PASS: "单次全量", ReviewStrategy.TWO_PHASE: "两阶段（分组扫描 + 专项审查）"}

PHASE1_SYSTEM_PROMPT = """你正在对一组代码变更进行初步扫描。你的任务是对每个文件做概要检查，不要深入分析。

对组内每个文件，输出：
1. summary: 变更内容概要
2. significance: high / medium / low — 该文件变更的影响范围和重要性
3. 明显的潜在问题（不需要深度分析，明显的才报）
4. is_critical: true/false — 该文件变更是否可能影响其他文件
   （如：函数签名变更、API 接口变更、公共工具函数修改、配置格式变更等）

输出 JSON 格式：
{
  "summary": "该组变更的整体概要",
  "comments": [
    {
      "severity": "high|medium|low|info",
      "path": "file/path",
      "line": 1,
      "message": "该文件变更概要",
      "suggestion": "需要注意的问题"
    }
  ]
}

如果你认为某个文件对全局有影响，请在 message 中以 [CRITICAL] 开头。
所有输出请用中文。"""


async def _phase1_review_group(
    group: list[FileDiff],
    file_contexts: dict[str, str],
    project_context: str,
) -> AgentResult:
    """Phase 1: generic review of a file group."""
    client = DeepSeekClient()
    parts = ["## 文件组审查\n"]
    for f in group:
        parts.append(f"### {f.path} ({f.status})\n")
        if f.diff:
            parts.append(f"```diff\n{f.diff}\n```\n")
        full = file_contexts.get(f.path, "")
        if full:
            parts.append(f"完整上下文（前 200 行）：\n```\n{full[:2000]}\n```\n")

    prompt = "\n".join(parts)
    sys_prompt = PHASE1_SYSTEM_PROMPT
    if project_context:
        sys_prompt += f"\n\n## Project Context\n{project_context}"

    messages = [
        {"role": "system", "content": sys_prompt},
        {"role": "user", "content": prompt},
    ]
    raw = await client.chat_completion(messages)
    return AgentResult(
        agent="pre-scan",
        summary=raw.get("summary", ""),
        grade=raw.get("grade", "needs-discussion"),
        comments=[ReviewComment(**c) for c in raw.get("comments", [])],
    )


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

    click.echo("📖 拉取文件完整上下文...")
    file_contexts = await fetch_file_contexts(gh, pr_info, files)

    strategy = decide_strategy(files, file_contexts)
    click.echo(f"📐 审查策略: {STRATEGY_LABELS.get(strategy, str(strategy))}")

    project_context = project_config.system_prompt_suffix if not project_config.is_empty else ""
    if project_context:
        click.echo("📁 已加载项目上下文配置")

    agent_map: dict[str, BaseAgent] = {
        "security": SecurityAgent(),
        "logic": LogicAgent(),
        "style": StyleAgent(),
    }
    selected: list[BaseAgent] = [agent_map[name] for name in agents if name in agent_map]
    agent_names_cn = [AGENT_NAMES.get(a.name, a.name) for a in selected]

    start = time.time()

    if strategy == ReviewStrategy.SINGLE_PASS:
        click.echo(f"🤖 启动 Agent: {' / '.join(agent_names_cn)}")
        tasks = [
            agent.review(files, file_contexts, strategy, project_context)
            for agent in selected
        ]
        results: list[AgentResult | BaseException] = await asyncio.gather(*tasks, return_exceptions=True)
        final_results = _handle_agent_results(results, selected)

    else:  # TWO_PHASE
        # Phase 1: group files by directory, generic review per group
        groups = group_files_by_directory(files)
        click.echo(f"📦 Phase 1: 分组扫描（共 {len(groups)} 个文件组）")
        for g in groups:
            paths = ", ".join(f.path for f in g)
            click.echo(f"   ├─ 组: {paths}")

        phase1_results = await asyncio.gather(*[
            _phase1_review_group(g, file_contexts, project_context)
            for g in groups
        ])

        # Collect critical files from Phase 1
        critical_paths: set[str] = set()
        phase1_flat_comments: list[ReviewComment] = []
        phase1_summary_lines: list[str] = []
        for pr in phase1_results:
            phase1_summary_lines.append(f"  {pr.summary} ({len(pr.comments)} 个标记)")
            for c in pr.comments:
                phase1_flat_comments.append(c)
                if c.severity in ("critical", "high") or c.message.startswith("[CRITICAL]"):
                    critical_paths.add(c.path)

        click.echo(f"   ├─ 发现 {len(phase1_flat_comments)} 个标记")
        if critical_paths:
            click.echo(f"   └─ 关键文件: {', '.join(critical_paths)}")
        else:
            click.echo("   └─ 无关键文件")

        # Prepare critical file contexts for Phase 2
        critical_contexts = {
            path: file_contexts.get(path, "")
            for path in critical_paths
            if file_contexts.get(path)
        }

        phase1_summary = "\n".join(phase1_summary_lines)

        # Phase 2: each agent does specialized review
        click.echo(f"🔗 Phase 2: 专项审查（{' / '.join(agent_names_cn)}）")
        phase2_tasks = [
            agent.review_cross_file(files, file_contexts, phase1_summary, critical_contexts, project_context)
            for agent in selected
        ]
        phase2_raw = await asyncio.gather(*phase2_tasks, return_exceptions=True)

        # Merge Phase 2 into final results
        final_results = []
        for i, agent in enumerate(selected):
            p2 = phase2_raw[i]
            if isinstance(p2, Exception):
                click.echo(f"   ⚠️ {AGENT_NAMES.get(agent.name, agent.name)} 审查失败: {p2}")
                final_results.append(
                    AgentResult(
                        agent=agent.name,
                        summary=f"审查失败: {p2}",
                        grade="needs-discussion",
                        comments=[c for c in phase1_flat_comments if c.path in critical_paths],
                    )
                )
            else:
                # Merge Phase 1 findings into agent results
                all_comments = p2.comments[:]
                for c in phase1_flat_comments:
                    if c not in all_comments:
                        all_comments.append(c)

                total = f"Phase1 标记 {len(phase1_flat_comments)} 个, Phase2 发现 {len(p2.comments)} 个"
                final_results.append(AgentResult(
                    agent=agent.name,
                    summary=total,
                    grade=p2.grade,
                    comments=all_comments,
                ))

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

    # Convert comments back to ReviewDraft format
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
