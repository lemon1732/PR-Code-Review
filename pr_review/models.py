from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field


class ReviewComment(BaseModel):
    """A single review comment on a specific line of code."""

    severity: str  # critical / high / medium / low / info
    path: str
    line: int
    message: str
    suggestion: Optional[str] = None
    related_files: list[str] = Field(default_factory=list)


class AgentResult(BaseModel):
    """Result from a single review agent."""

    agent: str
    summary: str
    grade: str  # approved / needs-fix / needs-discussion
    comments: list[ReviewComment]


class PRInfo(BaseModel):
    """PR metadata from GitHub API."""

    owner: str
    repo: str
    pull_number: int
    title: str
    description: str
    author: str
    base_branch: str
    head_branch: str

    @property
    def full_name(self) -> str:
        return f"{self.owner}/{self.repo}#{self.pull_number}"


class FileDiff(BaseModel):
    """A single changed file in the PR."""

    path: str
    status: str  # added / modified / deleted / renamed
    additions: int
    deletions: int
    diff: str
    contents_url: str


class ReviewDraft(BaseModel):
    """The final review to be posted to GitHub."""

    body: str
    event: str = "COMMENT"  # APPROVE / COMMENT / REQUEST_CHANGES
    comments: list[dict] = Field(default_factory=list)
