from __future__ import annotations

import re
from typing import Any

import httpx

from pr_review.config import settings
from pr_review.models import FileDiff, PRInfo, ReviewDraft


def parse_pr_url(url: str) -> tuple[str, str, int]:
    """Parse a GitHub PR URL into owner, repo, pull_number."""
    m = re.match(r"https?://github\.com/([^/]+)/([^/]+)/pull/(\d+)", url)
    if not m:
        raise ValueError(f"Invalid GitHub PR URL: {url}")
    return m.group(1), m.group(2), int(m.group(3))


class GitHubClient:
    """Async GitHub API client for PR review operations."""

    def __init__(self) -> None:
        self.base_url = settings.github_base_url.rstrip("/")
        self.headers = {
            "Authorization": f"Bearer {settings.github_token}",
            "Accept": "application/vnd.github.v3.diff",
            "User-Agent": "pr-review-agent/0.1.0",
        }

    async def get_pr_info(self, owner: str, repo: str, pull_number: int) -> PRInfo:
        headers = self.headers.copy()
        headers["Accept"] = "application/vnd.github.v3+json"

        async with httpx.AsyncClient() as client:
            resp = await client.get(
                f"{self.base_url}/repos/{owner}/{repo}/pulls/{pull_number}",
                headers=headers,
            )
            resp.raise_for_status()
            data = resp.json()

        return PRInfo(
            owner=owner,
            repo=repo,
            pull_number=pull_number,
            title=data.get("title", ""),
            description=data.get("body", ""),
            author=data["user"]["login"],
            base_branch=data["base"]["ref"],
            head_branch=data["head"]["ref"],
        )

    async def get_pr_files(self, owner: str, repo: str, pull_number: int) -> list[FileDiff]:
        async with httpx.AsyncClient() as client:
            url = f"{self.base_url}/repos/{owner}/{repo}/pulls/{pull_number}/files"
            resp = await client.get(url, headers=self.headers)
            resp.raise_for_status()
            data = resp.json()

        results: list[FileDiff] = []
        for f in data:
            results.append(
                FileDiff(
                    path=f["filename"],
                    status=f["status"],
                    additions=f.get("additions", 0),
                    deletions=f.get("deletions", 0),
                    diff=f.get("patch", ""),
                    contents_url=f["contents_url"],
                )
            )
        return results

    async def get_file_content(self, owner: str, repo: str, path: str, ref: str) -> str:
        """Fetch the full content of a file at a given ref."""
        url = f"https://raw.githubusercontent.com/{owner}/{repo}/{ref}/{path}"
        async with httpx.AsyncClient() as client:
            resp = await client.get(url, headers={"User-Agent": "pr-review-agent/0.1.0"})
            resp.raise_for_status()
            return resp.text

    async def post_review(
        self,
        owner: str,
        repo: str,
        pull_number: int,
        draft: ReviewDraft,
    ) -> dict[str, Any]:
        headers = self.headers.copy()
        headers["Accept"] = "application/vnd.github.v3+json"
        headers["Content-Type"] = "application/json"

        body = {
            "body": draft.body,
            "event": draft.event,
            "comments": draft.comments,
        }

        async with httpx.AsyncClient() as client:
            url = f"{self.base_url}/repos/{owner}/{repo}/pulls/{pull_number}/reviews"
            resp = await client.post(url, headers=headers, json=body)
            resp.raise_for_status()
            return resp.json()
