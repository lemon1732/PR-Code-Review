from __future__ import annotations

import asyncio
import json
from datetime import datetime

import click

from pr_review.orchestrator import run_review, post_saved_review, AGENT_NAMES

SEVERITY_LABELS = {"critical": "严重", "high": "高", "medium": "中", "low": "低", "info": "信息"}


def _generate_save_path(pr_url: str) -> str:
    """Generate a unique save path from PR URL and timestamp."""
    clean = pr_url.replace("https://", "").replace("/", "-").replace(":", "")
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    return f"pr_review_{clean}_{timestamp}.json"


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
@click.option(
    "--save",
    is_flag=True,
    default=False,
    help="将审查结果保存到 JSON 文件，可用于 --from-file 重新发布",
)
@click.option(
    "--from-file",
    type=click.Path(exists=True, dir_okay=False),
    default=None,
    help="从之前 --save 保存的 JSON 文件发布审查，不重新调用 AI",
)
@click.option(
    "--debug",
    is_flag=True,
    default=False,
    help="打印每个 Agent 的输入和输出",
)
def main(
    pr_url: str,
    agents: str,
    action: str,
    dry_run: bool,
    verbose: bool,
    project_context: str,
    save: bool,
    from_file: str | None,
    debug: bool,
) -> None:
    """对 GitHub PR 运行多 Agent 代码审查。

    PR_URL 必须是完整的 GitHub PR 链接，例如：
    https://github.com/owner/repo/pull/123

    使用 --save 保存结果后，可配合 --from-file 重新发布，
    确保 dry-run 预览的内容与正式发布完全一致。
    """
    if from_file:
        click.echo(f"📂 从文件加载审查结果: {from_file}")
        result = asyncio.run(post_saved_review(pr_url, from_file))
        click.echo(f"Review ID: {result.get('review_id')}")
        return

    agent_list = [a.strip() for a in agents.split(",") if a.strip()]

    result = asyncio.run(
        run_review(
            pr_url,
            agents=agent_list,
            action=action,
            dry_run=dry_run,
            verbose=verbose,
            debug=debug,
        )
    )

    # Save result to file if requested
    if save and result.get("status") in ("dry_run", "posted"):
        save_path = _generate_save_path(pr_url)
        save_data = {
            "pr": result.get("pr", pr_url),
            "review_body": result.get("review_body", ""),
            "comments": result.get("comments", []),
            "agent_results": result.get("agent_results", []),
        }
        with open(save_path, "w", encoding="utf-8") as f:
            json.dump(save_data, f, ensure_ascii=False, indent=2)
        click.echo(f"💾 已保存到: {save_path}")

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
