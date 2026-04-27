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
    ReviewStrategy,
)
from pr_review.github_client import GitHubClient, parse_pr_url
from pr_review.models import AgentResult, FileDiff, ReviewComment, ReviewDraft

AGENT_NAMES = {"security": "安全审查", "logic": "逻辑审查", "style": "风格审查"}
STRATEGY_LABELS = {ReviewStrategy.SINGLE_PASS: "单次全量", ReviewStrategy.TWO_PHASE: "两阶段（逐文件 + 跨文件）"}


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
        click.echo(f"📦 Phase 1: 逐文件审查 ({len(files)} 个文件)")
        phase1_tasks = []
        for agent in selected:
            for f in files:
                phase1_tasks.append(
                    agent.review_single_file(f, file_contexts.get(f.path, ""), project_context)
                )
        phase1_raw: list[Any] = await asyncio.gather(*phase1_tasks, return_exceptions=True)

        # Group phase 1 results by agent
        phase1_by_agent: dict[str, list[AgentResult]] = {a.name: [] for a in selected}
        idx = 0
        for agent in selected:
            for _ in files:
                r = phase1_raw[idx]
                if isinstance(r, Exception):
                    click.echo(f"   ⚠️ {AGENT_NAMES.get(agent.name, agent.name)} 文件审查失败: {r}")
                    phase1_by_agent[agent.name].append(
                        AgentResult(agent=agent.name, summary=f"文件审查失败: {r}", grade="needs-discussion", comments=[])
                    )
                elif isinstance(r, AgentResult):
                    phase1_by_agent[agent.name].append(r)
                idx += 1

        click.echo(f"🔗 Phase 2: 跨文件一致性检查")
        phase2_tasks = []
        for agent in selected:
            agent_phase1 = phase1_by_agent[agent.name]
            summaries = []
            for r in agent_phase1:
                summaries.append(f"  {r.summary} ({r.grade}, {len(r.comments)} 条评论)")
            phase1_summary = f"Agent: {AGENT_NAMES.get(agent.name, agent.name)}\n" + "\n".join(summaries)
            if any(r.comments for r in agent_phase1):
                for r in agent_phase1:
                    if r.comments:
                        phase1_summary += "\n\n逐文件问题详情：\n"
                        for c in r.comments:
                            phase1_summary += f"- [{c.severity}] {c.path}:{c.line} {c.message}\n"

            phase2_tasks.append(
                agent.review_cross_file(files, file_contexts, phase1_summary, project_context)
            )

        phase2_raw = await asyncio.gather(*phase2_tasks, return_exceptions=True)

        # Merge phase 1 + phase 2 per agent
        final_results = []
        for i, agent in enumerate(selected):
            all_comments: list[ReviewComment] = []
            for r in phase1_by_agent[agent.name]:
                all_comments.extend(r.comments)

            p2 = phase2_raw[i]
            if isinstance(p2, Exception):
                click.echo(f"   ⚠️ {AGENT_NAMES.get(agent.name, agent.name)} 跨文件检查失败: {p2}")
                p2_result = AgentResult(agent=agent.name, summary=f"跨文件检查失败: {p2}", grade="needs-discussion", comments=[])
            elif isinstance(p2, AgentResult):
                p2_result = p2
                all_comments.extend(p2.comments)

            # Determine overall grade for the agent
            p2_grade = p2_result.grade
            worst = p2_grade
            for r in phase1_by_agent[agent.name]:
                if r.grade == "needs-fix":
                    worst = "needs-fix"
                elif r.grade == "needs-discussion" and worst == "approved":
                    worst = "needs-discussion"

            total_summary = f"Phase1: {sum(len(r.comments) for r in phase1_by_agent[agent.name])} 个问题"
            if p2_result.comments:
                total_summary += f", Phase2: {len(p2_result.comments)} 个跨文件问题"

            final_results.append(AgentResult(
                agent=agent.name,
                summary=total_summary,
                grade=worst,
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
        "agent_results": [r.model_dump() for r in final_results],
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
