from __future__ import annotations

import asyncio

import click

from pr_review.orchestrator import run_review


@click.command()
@click.argument("pr_url")
@click.option(
    "--agents",
    default="security,logic,style",
    show_default=True,
    help="Comma-separated list of agents to run",
)
@click.option(
    "--action",
    type=click.Choice(["COMMENT", "APPROVE", "REQUEST_CHANGES"]),
    default="COMMENT",
    show_default=True,
    help="Review action for GitHub",
)
@click.option(
    "--dry-run",
    is_flag=True,
    default=False,
    help="Preview results without posting to GitHub",
)
@click.option(
    "--verbose",
    is_flag=True,
    default=False,
    help="Include 'info' level comments in output",
)
@click.option(
    "--project-context",
    default="",
    help="Optional inline project context description",
)
def main(
    pr_url: str,
    agents: str,
    action: str,
    dry_run: bool,
    verbose: bool,
    project_context: str,
) -> None:
    """Run a multi-agent code review on a GitHub PR.

    PR_URL should be a full GitHub pull request URL, e.g.:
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
        click.echo(f"⏭️  Review skipped: {result['reason']}")
        return

    if status == "dry_run":
        click.echo("\n─── DRY RUN ───\n")
        click.echo(f"PR: {result['pr']}")
        click.echo(f"\n{result['review_body']}\n")

        agents_report = result.get("agent_results", [])
        for ar in agents_report:
            click.echo(f"\n─── {ar['agent'].upper()} ───")
            click.echo(f"  Grade: {ar['grade']}")
            click.echo(f"  Summary: {ar['summary']}")

        comments = result.get("comments", [])
        if comments:
            click.echo(f"\n─── COMMENTS ({len(comments)} total) ───")
            for c in comments:
                click.echo(f"  [{c['severity'].upper()}] {c['path']}:{c['line']}")
                click.echo(f"    {c['message']}")
                if c.get("suggestion"):
                    click.echo(f"    \U0001f4a1 {c['suggestion']}")

    elif status == "posted":
        click.echo(f"\n✅ Review posted successfully!")
        click.echo(f"PR: {result['pr']}")
        click.echo(f"Review ID: {result['review_id']}")

    else:
        click.echo(f"Unexpected status: {status}")
        click.echo(str(result))


if __name__ == "__main__":
    main()
