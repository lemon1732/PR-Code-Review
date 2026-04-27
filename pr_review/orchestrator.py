from __future__ import annotations

import asyncio
from typing import Any

from pr_review.agents import SecurityAgent, LogicAgent, StyleAgent
from pr_review.agents.base import BaseAgent
from pr_review.config import ProjectContextConfig
from pr_review.context import (
    decide_strategy,
    fetch_file_contexts,
    ReviewStrategy,
)
from pr_review.github_client import GitHubClient, parse_pr_url
from pr_review.models import AgentResult, FileDiff, PRInfo, ReviewComment, ReviewDraft


def _deduplicate(comments: list[ReviewComment]) -> list[ReviewComment]:
    """Remove duplicate comments that refer to the same path+line+message."""
    seen: set[tuple[str, int, str]] = set()
    unique: list[ReviewComment] = []
    for c in comments:
        key = (c.path, c.line, c.message.strip().lower())
        if key not in seen:
            seen.add(key)
            unique.append(c)
    return unique


def _sort_comments(comments: list[ReviewComment]) -> list[ReviewComment]:
    """Sort comments by severity (critical first), then by file path."""
    severity_order = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}
    return sorted(comments, key=lambda c: (severity_order.get(c.severity, 5), c.path, c.line))


def _filter_info_comments(comments: list[ReviewComment], verbose: bool) -> list[ReviewComment]:
    """Filter out 'info' level comments unless verbose mode is on."""
    if verbose:
        return comments
    return [c for c in comments if c.severity != "info"]


def _build_review_body(results: list[AgentResult]) -> str:
    """Build a markdown summary body from all agent results."""
    sections = ["## PR Code Review\n"]
    all_comments: list[ReviewComment] = []
    worst_grade = "approved"

    for result in results:
        grade_icon = {"approved": "✅", "needs-fix": "⚠️", "needs-discussion": "💬"}
        icon = grade_icon.get(result.grade, "❓")
        sections.append(f"### {icon} {result.agent.title()} Review")
        sections.append(f"**Grade:** {result.grade}")
        sections.append(f"**Summary:** {result.summary}")
        sections.append("")
        all_comments.extend(result.comments)

        if result.grade == "needs-fix":
            worst_grade = "needs-fix"
        elif result.grade == "needs-discussion" and worst_grade == "approved":
            worst_grade = "needs-discussion"

    sections.append("---")
    sections.append(f"**Overall: {worst_grade}**")
    return "\n".join(sections)


def _build_github_comments(comments: list[ReviewComment]) -> list[dict[str, Any]]:
    """Convert ReviewComments to GitHub API comment format."""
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
    """Main entry point: run full PR review pipeline."""
    if agents is None:
        agents = ["security", "logic", "style"]

    # Parse PR URL
    owner, repo, pull_number = parse_pr_url(pr_url)

    # Init clients
    gh = GitHubClient()
    project_config = ProjectContextConfig()

    # Fetch PR data
    pr_info = await gh.get_pr_info(owner, repo, pull_number)
    files = await gh.get_pr_files(owner, repo, pull_number)
    if not files:
        return {"status": "skipped", "reason": "PR has no file changes"}

    # Fetch file contexts
    file_contexts = await fetch_file_contexts(gh, pr_info, files)

    # Decide strategy
    strategy = decide_strategy(files, file_contexts)

    # Build project context string
    project_context = project_config.system_prompt_suffix if not project_config.is_empty else ""

    # Select agents
    agent_map: dict[str, BaseAgent] = {
        "security": SecurityAgent(),
        "logic": LogicAgent(),
        "style": StyleAgent(),
    }
    selected: list[BaseAgent] = [agent_map[name] for name in agents if name in agent_map]

    # Run agents in parallel
    tasks = [
        agent.review(files, file_contexts, strategy, project_context)
        for agent in selected
    ]
    results: list[AgentResult] = await asyncio.gather(*tasks, return_exceptions=True)

    # Handle agent failures
    final_results: list[AgentResult] = []
    for i, r in enumerate(results):
        if isinstance(r, Exception):
            final_results.append(
                AgentResult(
                    agent=selected[i].name if i < len(selected) else "unknown",
                    summary=f"Agent failed: {r}",
                    grade="needs-discussion",
                    comments=[],
                )
            )
        else:
            final_results.append(r)

    # Deduplicate, sort, filter
    all_comments: list[ReviewComment] = []
    for result in final_results:
        all_comments.extend(result.comments)

    all_comments = _deduplicate(all_comments)
    all_comments = _sort_comments(all_comments)
    all_comments = _filter_info_comments(all_comments, verbose)

    # Build review draft
    review_body = _build_review_body(final_results)
    github_comments = _build_github_comments(all_comments)

    draft = ReviewDraft(
        body=review_body,
        event=action,
        comments=github_comments,
    )

    if dry_run:
        return {
            "status": "dry_run",
            "pr": pr_info.full_name,
            "review_body": review_body,
            "comments": [c.model_dump() for c in all_comments],
            "agent_results": [r.model_dump() for r in final_results],
        }

    # Post review
    post_result = await gh.post_review(owner, repo, pull_number, draft)
    return {
        "status": "posted",
        "review_id": post_result.get("id"),
        "pr": pr_info.full_name,
        "agent_results": [r.model_dump() for r in final_results],
    }
