from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ReviewComment(BaseModel):
    """A single review comment on a specific line of code."""

    model_config = ConfigDict(extra="forbid")

    severity: Literal["critical", "high", "medium", "low", "info"]
    path: str
    line: int = Field(ge=1)
    message: str
    suggestion: str | None = None
    related_files: list[str] = Field(default_factory=list)


class AgentResult(BaseModel):
    """Result from a single review agent."""

    model_config = ConfigDict(extra="forbid")

    agent: str
    summary: str
    grade: Literal["approved", "needs-fix", "needs-discussion"]
    comments: list[ReviewComment]


class PRInfo(BaseModel):
    """PR metadata from GitHub API."""

    model_config = ConfigDict(extra="forbid")

    owner: str
    repo: str
    pull_number: int = Field(ge=1)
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

    model_config = ConfigDict(extra="forbid")

    path: str
    status: Literal["added", "modified", "deleted", "renamed"]
    additions: int = Field(ge=0)
    deletions: int = Field(ge=0)
    diff: str
    contents_url: str


class ReviewDraft(BaseModel):
    """The final review to be posted to GitHub."""

    model_config = ConfigDict(extra="forbid")

    body: str
    event: Literal["APPROVE", "COMMENT", "REQUEST_CHANGES"] = "COMMENT"
    comments: list[dict[str, object]] = Field(default_factory=list)
