from __future__ import annotations

import asyncio

import click

from pr_review.orchestrator import run_review, AGENT_NAMES

SEVERITY_LABELS = {"critical": "严重", "high": "高", "medium": "中", "low": "低", "info": "信息"}


@click.command()
@click.argument("pr_url")
@click.option(
    "--agents",
    default="security,logic,style",
    show_default=True,
    help="逗号分隔的 Agent 列表",
)
@click.option(
    "--action",
    type=click.Choice(["COMMENT", "APPROVE", "REQUEST_CHANGES"]),
    default="COMMENT",
    show_default=True,
    help="审查动作",
)
@click.option(
    "--dry-run",
    is_flag=True,
    default=False,
    help="预览结果，不发布到 GitHub",
)
@click.option(
    "--verbose",
    is_flag=True,
    default=False,
    help="包含 'info' 级别的评论",
)
@click.option(
    "--project-context",
    default="",
    help="可选的项目上下文描述",
)
def main(
    pr_url: str,
    agents: str,
    action: str,
    dry_run: bool,
    verbose: bool,
    project_context: str,
) -> None:
    """对 GitHub PR 运行多 Agent 代码审查。

    PR_URL 必须是完整的 GitHub PR 链接，例如：
    https://github.com/owner/repo/pull/123
    """
    agent_list = [a.strip() for a in agents.split(",") if a.strip()]

    result = asyncio.run(
        run_review(
            pr_url,
            agents=agent_list,
            action=action,
            dry_run=dry_run,
            verbose=verbose,
        )
    )

    status = result.get("status", "unknown")

    if status == "skipped":
        click.echo(f"⏭️  跳过审查：{result['reason']}")
        return

    if status == "dry_run":
        click.echo("\n═══ DRY RUN 预览 ═══\n")
        click.echo(f"PR: {result['pr']}")
        click.echo(f"\n{result['review_body']}\n")

        agents_report = result.get("agent_results", [])
        for ar in agents_report:
            name = AGENT_NAMES.get(ar["agent"], ar["agent"])
            click.echo(f"\n─── {name} ───")
            click.echo(f"  评级: {ar['grade']}")
            click.echo(f"  总结: {ar['summary']}")

        comments = result.get("comments", [])
        if comments:
            click.echo(f"\n─── 问题列表（共 {len(comments)} 条）───")
            for c in comments:
                label = SEVERITY_LABELS.get(c["severity"], c["severity"])
                click.echo(f"  [{label}] {c['path']}:{c['line']}")
                click.echo(f"    {c['message']}")
                if c.get("suggestion"):
                    click.echo(f"    💡 {c['suggestion']}")

    elif status == "posted":
        click.echo(f"\n✅ 审查结果已发布！")
        click.echo(f"PR: {result['pr']}")
        click.echo(f"Review ID: {result['review_id']}")

    else:
        click.echo(f"未知状态: {status}")
        click.echo(str(result))


if __name__ == "__main__":
    main()
