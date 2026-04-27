# PR Code Review Agent Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a CLI tool that takes a GitHub PR link, runs multi-agent code review (security/logic/style) via DeepSeek API, and posts structured results as a PR Review.

**Architecture:** Single Python package with click CLI. Orchestrator fetches PR diff + file contexts, dispatches in parallel to 3 specialized agents (each with its own DeepSeek prompt), aggregates results, and posts via GitHub API. Async I/O throughout.

**Tech Stack:** Python 3.11+, `click` (CLI), `httpx` (async HTTP), `pydantic` (models), `python-dotenv` (config), `tomllib` (std lib, TOML config), `pytest` + `pytest-asyncio` + `respx` (testing).

---

### Task 1: Project Scaffold

**Files:**
- Create: `D:\Claude-Project\PR-Code-Review\pyproject.toml`
- Create: `D:\Claude-Project\PR-Code-Review\.env.example`
- Create: `D:\Claude-Project\PR-Code-Review\pr_review\__init__.py`
- Create: `D:\Claude-Project\PR-Code-Review\pr_review\agents\__init__.py`
- Create: `D:\Claude-Project\PR-Code-Review\tests\__init__.py`
- Create: `D:\Claude-Project\PR-Code-Review\tests\agents\__init__.py`

- [ ] **Step 1: Create pyproject.toml**

```toml
[project]
name = "pr-review"
version = "0.1.0"
description = "Multi-agent PR code review CLI tool"
requires-python = ">=3.11"
dependencies = [
    "click>=8.1",
    "httpx>=0.27",
    "pydantic>=2.5",
    "pydantic-settings>=2.1",
    "python-dotenv>=1.0",
]

[project.scripts]
pr-review = "pr_review.cli:main"

[project.optional-dependencies]
dev = [
    "pytest>=7.4",
    "pytest-asyncio>=0.23",
    "respx>=0.20",
    "pytest-cov>=4.1",
]

[build-system]
requires = ["setuptools>=68"]
build-backend = "setuptools.build_meta"
```

- [ ] **Step 2: Create .env.example**

```
DEEPSEEK_API_KEY=sk-your-deepseek-api-key
GITHUB_TOKEN=ghp_your-github-token
GITHUB_BASE_URL=https://api.github.com
DEEPSEEK_MODEL=deepseek-chat
```

- [ ] **Step 3: Create package init files**

`pr_review/__init__.py`:
```python
__version__ = "0.1.0"
```

`pr_review/agents/__init__.py`:
```python
from pr_review.agents.base import BaseAgent
from pr_review.agents.security import SecurityAgent
from pr_review.agents.logic import LogicAgent
from pr_review.agents.style import StyleAgent

__all__ = ["BaseAgent", "SecurityAgent", "LogicAgent", "StyleAgent"]
```

`tests/__init__.py` and `tests/agents/__init__.py`: empty files.

- [ ] **Step 4: Install dependencies and verify**

Run: `cd /d "D:\Claude-Project\PR-Code-Review" && pip install -e ".[dev]"`
Expected: success

Run: `python -c "import pr_review; print(pr_review.__version__)"`
Expected: `0.1.0`

- [ ] **Step 5: Commit**

```bash
git add pyproject.toml .env.example pr_review/ tests/
git commit -m "chore: scaffold project structure"
```

---

### Task 2: Data Models

**Files:**
- Create: `D:\Claude-Project\PR-Code-Review\pr_review\models.py`

- [ ] **Step 1: Write the models**

```python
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
```

- [ ] **Step 2: Write tests**

`tests/test_models.py`:
```python
from pr_review.models import ReviewComment, AgentResult, FileDiff, PRInfo


def test_review_comment_defaults():
    c = ReviewComment(
        severity="high",
        path="src/app.py",
        line=42,
        message="SQL injection risk",
    )
    assert c.severity == "high"
    assert c.suggestion is None
    assert c.related_files == []


def test_agent_result_round_trip():
    result = AgentResult(
        agent="security",
        summary="Found 2 issues",
        grade="needs-fix",
        comments=[
            ReviewComment(
                severity="critical",
                path="auth.py",
                line=10,
                message="Hardcoded secret",
                suggestion="Use env var",
            )
        ],
    )
    data = result.model_dump()
    restored = AgentResult.model_validate(data)
    assert restored.agent == "security"
    assert len(restored.comments) == 1
    assert restored.comments[0].line == 10


def test_file_diff_defaults():
    d = FileDiff(
        path="src/main.py",
        status="modified",
        additions=5,
        deletions=2,
        diff="@@ -1 +1,2 @@",
        contents_url="https://api.github.com/...",
    )
    assert d.status == "modified"
    assert d.additions == 5


def test_pr_info():
    info = PRInfo(
        owner="octocat",
        repo="hello-world",
        pull_number=1,
        title="Fix bug",
        description="Fixes the thing",
        author="octocat",
        base_branch="main",
        head_branch="fix-bug",
    )
    assert info.pull_number == 1
    assert info.full_name == "octocat/hello-world#1"
```

Note: the `full_name` property doesn't exist in the model above — fix the model to add it, or remove from test. Let's add the property:

Add to `PRInfo`:
```python
    @property
    def full_name(self) -> str:
        return f"{self.owner}/{self.repo}#{self.pull_number}"
```

- [ ] **Step 3: Run tests**

Run: `pytest tests/test_models.py -v`
Expected: all 4 tests PASS

- [ ] **Step 4: Commit**

```bash
git add pr_review/models.py tests/test_models.py
git commit -m "feat: add data models for review results and PR info"
```

---

### Task 3: Config Module

**Files:**
- Create: `D:\Claude-Project\PR-Code-Review\pr_review\config.py`

- [ ] **Step 1: Write the config module**

```python
from __future__ import annotations

from pathlib import Path
from typing import Optional

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    deepseek_api_key: str = ""
    github_token: str = ""
    github_base_url: str = "https://api.github.com"
    deepseek_model: str = "deepseek-chat"

    model_config = {"env_file": ".env", "env_file_encoding": "utf-8"}


class ProjectContextConfig:
    """Optional project context loaded from .pr-review.toml."""

    def __init__(self, path: Path | None = None) -> None:
        self.name: str = ""
        self.description: str = ""
        self.framework: str = ""
        self.priorities: list[str] = []
        self.ignore_patterns: list[str] = []

        if path is None:
            path = Path.cwd() / ".pr-review.toml"

        if path.exists():
            self._load(path)

    def _load(self, path: Path) -> None:
        import tomllib

        with path.open("rb") as f:
            data = tomllib.load(f)

        proj = data.get("project", {})
        self.name = proj.get("name", "")
        self.description = proj.get("description", "")
        self.framework = proj.get("framework", "")

        review = data.get("review", {})
        self.priorities = review.get("priorities", [])
        ignore = review.get("ignore", {})
        self.ignore_patterns = ignore.get("patterns", [])

    @property
    def system_prompt_suffix(self) -> str:
        """Return project context snippet to inject into agent prompts."""
        parts = []
        if self.name:
            parts.append(f"Project: {self.name}")
        if self.description:
            parts.append(f"Description: {self.description}")
        if self.framework:
            parts.append(f"Framework: {self.framework}")
        if self.priorities:
            parts.append("Review priorities: " + ", ".join(self.priorities))
        return "\n".join(parts)

    @property
    def is_empty(self) -> bool:
        return not any([self.name, self.description, self.framework, self.priorities])


settings = Settings()
```

- [ ] **Step 2: Write tests**

`tests/test_config.py`:
```python
import tomllib
from pathlib import Path

import pytest

from pr_review.config import ProjectContextConfig


def test_empty_config_when_no_file(tmp_path):
    config = ProjectContextConfig(path=tmp_path / ".pr-review.toml")
    assert config.is_empty
    assert config.system_prompt_suffix == ""


def test_load_full_config(tmp_path):
    toml_path = tmp_path / ".pr-review.toml"
    toml_path.write_text("""
[project]
name = "order-service"
description = "电商订单系统"
framework = "FastAPI"

[review]
priorities = ["事务一致性", "敏感信息日志"]
ignore_patterns = ["*.generated.py", "migrations/*"]
""")
    config = ProjectContextConfig(path=toml_path)
    assert config.name == "order-service"
    assert config.framework == "FastAPI"
    assert "事务一致性" in str(config.system_prompt_suffix)
    assert not config.is_empty
    assert "*.generated.py" in config.ignore_patterns


def test_partial_config(tmp_path):
    toml_path = tmp_path / ".pr-review.toml"
    toml_path.write_text("""
[project]
name = "cli-tool"
""")
    config = ProjectContextConfig(path=toml_path)
    assert config.name == "cli-tool"
    assert config.description == ""
    assert not config.is_empty
```

- [ ] **Step 3: Run tests**

Run: `pytest tests/test_config.py -v`
Expected: all tests PASS

- [ ] **Step 4: Commit**

```bash
git add pr_review/config.py tests/test_config.py
git commit -m "feat: add config module with env vars and project context"
```

---

### Task 4: GitHub Client

**Files:**
- Create: `D:\Claude-Project\PR-Code-Review\pr_review\github_client.py`

- [ ] **Step 1: Write the GitHub client**

```python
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
```

- [ ] **Step 2: Write tests**

`tests/test_github_client.py`:
```python
import httpx
import pytest
import respx

from pr_review.github_client import GitHubClient, parse_pr_url
from pr_review.models import ReviewDraft


class TestParsePRUrl:
    def test_standard_url(self):
        owner, repo, num = parse_pr_url("https://github.com/octocat/hello-world/pull/42")
        assert (owner, repo, num) == ("octocat", "hello-world", 42)

    def test_invalid_url(self):
        with pytest.raises(ValueError, match="Invalid GitHub PR URL"):
            parse_pr_url("https://example.com/foo")


class TestGitHubClient:
    @respx.mock
    async def test_get_pr_info(self):
        client = GitHubClient()
        route = respx.get("https://api.github.com/repos/octocat/hello/pulls/1")
        route.return_value = httpx.Response(200, json={
            "title": "Fix",
            "body": "Fixes the bug",
            "user": {"login": "octocat"},
            "base": {"ref": "main"},
            "head": {"ref": "fix-branch"},
        })

        info = await client.get_pr_info("octocat", "hello", 1)
        assert info.title == "Fix"
        assert info.author == "octocat"
        assert info.base_branch == "main"

    @respx.mock
    async def test_get_pr_files(self):
        client = GitHubClient()
        route = respx.get("https://api.github.com/repos/octocat/hello/pulls/1/files")
        route.return_value = httpx.Response(200, json=[
            {
                "filename": "src/main.py",
                "status": "modified",
                "additions": 5,
                "deletions": 2,
                "patch": "@@ -1 +1,2 @@\n-old code\n+new code",
                "contents_url": "https://api.github.com/repos/octocat/hello/contents/src/main.py",
            }
        ])

        files = await client.get_pr_files("octocat", "hello", 1)
        assert len(files) == 1
        assert files[0].path == "src/main.py"
        assert "new code" in files[0].diff

    @respx.mock
    async def test_get_file_content(self):
        client = GitHubClient()
        route = respx.get("https://raw.githubusercontent.com/octocat/hello/main/src/main.py")
        route.return_value = httpx.Response(200, text="# file content")

        content = await client.get_file_content("octocat", "hello", "src/main.py", "main")
        assert content == "# file content"

    @respx.mock
    async def test_post_review(self):
        client = GitHubClient()
        route = respx.post("https://api.github.com/repos/octocat/hello/pulls/1/reviews")
        route.return_value = httpx.Response(200, json={"id": 123})

        draft = ReviewDraft(
            body="## Review Summary\nLooks good",
            event="COMMENT",
            comments=[{"path": "src/main.py", "position": 1, "body": "Fix this"}],
        )
        result = await client.post_review("octocat", "hello", 1, draft)
        assert result["id"] == 123
```

- [ ] **Step 3: Run tests**

Run: `pytest tests/test_github_client.py -v`
Expected: all tests PASS

- [ ] **Step 4: Commit**

```bash
git add pr_review/github_client.py tests/test_github_client.py
git commit -m "feat: add GitHub client for PR data fetching and review posting"
```

---

### Task 5: DeepSeek Client

**Files:**
- Create: `D:\Claude-Project\PR-Code-Review\pr_review\deepseek_client.py`

- [ ] **Step 1: Write the DeepSeek client**

```python
from __future__ import annotations

import asyncio
import json
from typing import Any

import httpx

from pr_review.config import settings


DEEPSEEK_API_URL = "https://api.deepseek.com/chat/completions"
MAX_RETRIES = 2
RETRY_DELAY = 2.0  # seconds


class DeepSeekClient:
    """Async DeepSeek API client with retry logic."""

    def __init__(self) -> None:
        self.api_key = settings.deepseek_api_key
        self.model = settings.deepseek_model
        self.headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

    async def chat_completion(
        self,
        messages: list[dict[str, str]],
        *,
        json_mode: bool = True,
        temperature: float = 0.1,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
        }
        if json_mode:
            body["response_format"] = {"type": "json_object"}

        last_exc: Exception | None = None
        for attempt in range(MAX_RETRIES + 1):
            try:
                async with httpx.AsyncClient(timeout=120.0) as client:
                    resp = await client.post(
                        DEEPSEEK_API_URL,
                        headers=self.headers,
                        json=body,
                    )
                    resp.raise_for_status()
                    data = resp.json()
                    content = data["choices"][0]["message"]["content"]
                    return json.loads(content) if json_mode else {"content": content}
            except (httpx.HTTPStatusError, httpx.TimeoutException, json.JSONDecodeError) as e:
                last_exc = e
                if attempt < MAX_RETRIES:
                    await asyncio.sleep(RETRY_DELAY * (2**attempt))
        raise RuntimeError(f"DeepSeek API failed after {MAX_RETRIES} retries") from last_exc
```

- [ ] **Step 2: Write tests**

`tests/test_deepseek_client.py`:
```python
import json

import httpx
import pytest
import respx

from pr_review.deepseek_client import DeepSeekClient, DEEPSEEK_API_URL


@respx.mock
async def test_chat_completion_json_mode():
    client = DeepSeekClient()
    route = respx.post(DEEPSEEK_API_URL)
    expected = {"summary": "test", "grade": "approved", "comments": []}
    route.return_value = httpx.Response(200, json={
        "choices": [{"message": {"content": json.dumps(expected)}}]
    })

    result = await client.chat_completion(
        [{"role": "user", "content": "review this code"}]
    )
    assert result == expected


@respx.mock
async def test_chat_completion_retry_then_succeed():
    client = DeepSeekClient()
    route = respx.post(DEEPSEEK_API_URL)
    route.side_effect = [
        httpx.Response(429),  # rate limited
        httpx.Response(200, json={
            "choices": [{"message": {"content": json.dumps({"ok": True})}}]
        }),
    ]

    result = await client.chat_completion(
        [{"role": "user", "content": "hi"}]
    )
    assert result == {"ok": True}


@respx.mock
async def test_chat_completion_all_retries_fail():
    client = DeepSeekClient()
    route = respx.post(DEEPSEEK_API_URL)
    route.side_effect = [
        httpx.Response(500),
        httpx.Response(500),
        httpx.Response(500),
    ]

    with pytest.raises(RuntimeError, match="DeepSeek API failed"):
        await client.chat_completion(
            [{"role": "user", "content": "hi"}]
        )
```

- [ ] **Step 3: Run tests**

Run: `pytest tests/test_deepseek_client.py -v`
Expected: all tests PASS

- [ ] **Step 4: Commit**

```bash
git add pr_review/deepseek_client.py tests/test_deepseek_client.py
git commit -m "feat: add DeepSeek API client with retry logic"
```

---

### Task 6: Context Manager

**Files:**
- Create: `D:\Claude-Project\PR-Code-Review\pr_review\context.py`

- [ ] **Step 1: Write the context manager**

```python
from __future__ import annotations

from enum import auto, Enum

from pr_review.github_client import GitHubClient
from pr_review.models import FileDiff, PRInfo

# Rough estimate: 1 token ≈ 4 chars
CHARS_PER_TOKEN = 4
MODEL_LIMIT_TOKENS = 128_000
RESERVED_TOKENS = 20_000  # reserved for prompt structure, system messages, output
CONTEXT_WINDOW_TOKENS = MODEL_LIMIT_TOKENS - RESERVED_TOKENS
CONTEXT_SURROUND_LINES = 30  # lines around diff chunks for truncated files
MAX_FILE_CHARS = 200_000  # skip files larger than this


class ReviewStrategy(Enum):
    SINGLE_PASS = auto()
    PER_FILE = auto()
    TWO_PHASE = auto()


def estimate_token_count(text: str) -> int:
    return len(text) // CHARS_PER_TOKEN


def decide_strategy(files: list[FileDiff], file_contents: dict[str, str]) -> ReviewStrategy:
    total_chars = 0
    for f in files:
        total_chars += len(f.diff)
        total_chars += len(file_contents.get(f.path, ""))

    total_tokens = total_chars // CHARS_PER_TOKEN

    if total_tokens <= CONTEXT_WINDOW_TOKENS:
        return ReviewStrategy.SINGLE_PASS
    elif len(files) <= 20:
        return ReviewStrategy.PER_FILE
    else:
        return ReviewStrategy.TWO_PHASE


def truncate_context(text: str, max_tokens: int, diff: str = "") -> str:
    """Truncate file context to fit within max_tokens, preserving diff-related areas."""
    max_chars = max_tokens * CHARS_PER_TOKEN
    if len(text) <= max_chars:
        return text

    # Try to preserve lines around diff chunks
    if diff:
        diff_lines = set()
        for line in diff.split("\n"):
            if line.startswith("@@ "):
                # Parse unified diff hunk header: @@ -old,count +new,count @@
                parts = line.split(" ")
                new_line_info = parts[2]
                start_line = int(new_line_info.split(",")[0][1:])  # strip '+'
                for i in range(
                    max(1, start_line - CONTEXT_SURROUND_LINES),
                    start_line + CONTEXT_SURROUND_LINES + 50,
                ):
                    diff_lines.add(i)

        lines = text.split("\n")
        kept: list[str] = []
        for i, line_text in enumerate(lines, 1):
            if i in diff_lines or len(kept) < max_chars // 40:  # priority for diff lines
                kept.append(line_text)

        result = "\n".join(kept)
        if len(result) <= max_chars:
            return result

    return text[:max_chars] + "\n# ... (truncated)"


async def fetch_file_contexts(
    client: GitHubClient,
    pr_info: PRInfo,
    files: list[FileDiff],
) -> dict[str, str]:
    """Fetch full file content for each changed file."""
    contexts: dict[str, str] = {}
    for f in files:
        if f.status == "deleted":
            contexts[f.path] = ""
            continue
        try:
            content = await client.get_file_content(
                pr_info.owner, pr_info.repo, f.path, pr_info.head_branch
            )
            if len(content) > MAX_FILE_CHARS:
                content = truncate_context(content, MAX_FILE_CHARS // CHARS_PER_TOKEN, f.diff)
            contexts[f.path] = content
        except Exception:
            contexts[f.path] = ""  # skip files that can't be fetched
    return contexts
```

- [ ] **Step 2: Write tests**

`tests/test_context.py`:
```python
from pr_review.context import (
    estimate_token_count,
    decide_strategy,
    ReviewStrategy,
    truncate_context,
)
from pr_review.models import FileDiff


def test_estimate_token_count():
    text = "hello world " * 100  # 1200 chars
    tokens = estimate_token_count(text)
    assert tokens == 300  # 1200 / 4


def test_truncate_context_within_limit():
    text = "a" * 100
    result = truncate_context(text, 100)
    assert result == text


def test_truncate_context_exceeds_limit_no_diff():
    text = "hello world\n" * 1000  # 12000 chars
    result = truncate_context(text, 10)  # only 40 chars allowed
    assert len(result) < 200  # truncated
    assert result.endswith("(truncated)")


def test_truncate_context_preserves_diff_lines():
    text = "\n".join(f"line {i}" for i in range(1, 101))
    diff = "@@ -1,3 +50,5 @@"
    result = truncate_context(text, 10, diff=diff)
    # Should include lines around 50
    assert "line 50" in result


def test_decide_strategy_single_pass():
    file_content = ("a" * 1000)
    f = FileDiff(
        path="a.py", status="modified",
        additions=1, deletions=0,
        diff="@@ -1 +1 @@\n-old\n+new",
        contents_url="",
    )
    strategy = decide_strategy([f], {"a.py": file_content})
    assert strategy == ReviewStrategy.SINGLE_PASS


def test_decide_strategy_per_file():
    """Large total context should trigger PER_FILE."""
    f = FileDiff(
        path="big.py", status="modified",
        additions=1, deletions=0,
        diff="@@ -1 +1 @@\n-old\n+new",
        contents_url="",
    )
    huge_content = "x" * (500_000)  # 500K chars ≈ 125K tokens
    strategy = decide_strategy([f], {"big.py": huge_content})
    assert strategy == ReviewStrategy.PER_FILE
```

- [ ] **Step 3: Run tests**

Run: `pytest tests/test_context.py -v`
Expected: all tests PASS

- [ ] **Step 4: Commit**

```bash
git add pr_review/context.py tests/test_context.py
git commit -m "feat: add context manager for file fetching and PR size handling"
```

---

### Task 7: Agent Base Class

**Files:**
- Create: `D:\Claude-Project\PR-Code-Review\pr_review\agents\base.py`

- [ ] **Step 1: Write the base agent**

```python
from __future__ import annotations

from typing import Any

from pr_review.context import ReviewStrategy
from pr_review.deepseek_client import DeepSeekClient
from pr_review.models import AgentResult, FileDiff, ReviewComment


class BaseAgent:
    """Base class for review agents.

    Subclasses override SYSTEM_PROMPT_TEMPLATE to define their review focus.
    """

    name: str = "base"
    system_prompt_template: str = ""

    def __init__(self) -> None:
        self.client = DeepSeekClient()

    def build_system_prompt(self, project_context: str = "") -> str:
        prompt = self.system_prompt_template
        if project_context:
            prompt += f"\n\n## Project Context\n{project_context}"
        return prompt

    def build_user_prompt(self, files: list[FileDiff], file_contexts: dict[str, str], strategy: ReviewStrategy) -> str:
        parts = ["## Changed Files\n"]
        for f in files:
            parts.append(f"### {f.path} ({f.status})\n")
            if f.diff:
                parts.append(f"```diff\n{f.diff}\n```\n")
            full = file_contexts.get(f.path, "")
            if full:
                parts.append(f"Full file context:\n```\n{full}\n```\n")

        parts.append(
            "\n## Instructions\n"
            "Review the code changes above. For each issue found, respond in the following JSON format:\n"
            "```json\n"
            '{"summary": "brief summary", "grade": "approved|needs-fix|needs-discussion", '
            '"comments": [{"severity": "critical|high|medium|low|info", '
            '"path": "file/path", "line": 42, '
            '"message": "description of the issue", '
            '"suggestion": "how to fix it (optional)"}]}\n'
            "```\n"
            "Only report issues where you are at least 80% confident. "
            "Label uncertain findings as 'info' severity."
        )
        return "\n".join(parts)

    def parse_result(self, raw: dict[str, Any]) -> AgentResult:
        comments_data = raw.get("comments", [])
        comments = [ReviewComment(**c) for c in comments_data]
        return AgentResult(
            agent=self.name,
            summary=raw.get("summary", ""),
            grade=raw.get("grade", "needs-discussion"),
            comments=comments,
        )

    async def review(
        self,
        files: list[FileDiff],
        file_contexts: dict[str, str],
        strategy: ReviewStrategy,
        project_context: str = "",
    ) -> AgentResult:
        messages = [
            {"role": "system", "content": self.build_system_prompt(project_context)},
            {"role": "user", "content": self.build_user_prompt(files, file_contexts, strategy)},
        ]
        raw = await self.client.chat_completion(messages)
        return self.parse_result(raw)
```

- [ ] **Step 2: Write tests**

`tests/agents/test_base.py`:
```python
from pr_review.agents.base import BaseAgent
from pr_review.context import ReviewStrategy
from pr_review.models import FileDiff


class MinimalAgent(BaseAgent):
    name = "minimal"
    system_prompt_template = "You are a minimal test agent."


def test_build_system_prompt_with_context():
    agent = MinimalAgent()
    prompt = agent.build_system_prompt(project_context="Project: test")
    assert "Project: test" in prompt
    assert "minimal test agent" in prompt


def test_build_user_prompt():
    agent = MinimalAgent()
    files = [
        FileDiff(
            path="test.py", status="modified",
            additions=1, deletions=0,
            diff="@@ -0,0 +1 @@\n+new line",
            contents_url="",
        )
    ]
    prompt = agent.build_user_prompt(files, {"test.py": "# full file"}, ReviewStrategy.SINGLE_PASS)
    assert "test.py" in prompt
    assert "new line" in prompt
    assert "# full file" in prompt
    assert "80% confident" in prompt


def test_parse_result():
    agent = MinimalAgent()
    raw = {
        "summary": "One issue found",
        "grade": "needs-fix",
        "comments": [
            {"severity": "high", "path": "app.py", "line": 10, "message": "Bug", "suggestion": "Fix it"}
        ],
    }
    result = agent.parse_result(raw)
    assert result.agent == "minimal"
    assert result.grade == "needs-fix"
    assert len(result.comments) == 1
    assert result.comments[0].severity == "high"


def test_parse_result_empty_comments():
    agent = MinimalAgent()
    raw = {"summary": "No issues", "grade": "approved", "comments": []}
    result = agent.parse_result(raw)
    assert result.grade == "approved"
    assert result.comments == []
```

- [ ] **Step 3: Run tests**

Run: `pytest tests/agents/test_base.py -v`
Expected: all tests PASS

- [ ] **Step 4: Commit**

```bash
git add pr_review/agents/base.py tests/agents/test_base.py
git commit -m "feat: add base agent class with prompt building and result parsing"
```

---

### Task 8: Security Agent

**Files:**
- Create: `D:\Claude-Project\PR-Code-Review\pr_review\agents\security.py`

- [ ] **Step 1: Write the security agent**

```python
from pr_review.agents.base import BaseAgent


SECURITY_SYSTEM_PROMPT = """You are a senior security code reviewer. Your expertise includes:

- SQL/NoSQL injection and parameterized query patterns
- Cross-site scripting (XSS) and content security policy
- Command injection and shell injection vectors
- Path traversal and insecure file operations
- Hardcoded secrets, API keys, tokens, passwords
- Authentication and authorization flaws
- Insecure deserialization
- Dependencies with known vulnerabilities
- Insufficient logging/monitoring for security events
- Race conditions in security-critical code
- Insecure direct object references (IDOR)
- Server-Side Request Forgery (SSRF)

Analyze the code changes and flag security issues. Be precise: cite exact file paths, line numbers, and provide specific fix suggestions. If you are not confident about a finding (>20% uncertainty), label it as 'info'.

Output JSON format:
{
  "summary": "2 issues found: 1 critical, 1 medium",
  "grade": "needs-fix",
  "comments": [
    {
      "severity": "critical|high|medium|low|info",
      "path": "file/path.py",
      "line": 42,
      "message": "description of the vulnerability",
      "suggestion": "how to fix it",
      "related_files": []
    }
  ]
}
"""


class SecurityAgent(BaseAgent):
    name = "security"
    system_prompt_template = SECURITY_SYSTEM_PROMPT
```

- [ ] **Step 2: Write tests**

`tests/agents/test_security.py`:
```python
from pr_review.agents.security import SecurityAgent


def test_security_agent_prompt():
    agent = SecurityAgent()
    assert "SQL" in agent.system_prompt_template
    assert "XSS" in agent.system_prompt_template
    assert "injection" in agent.system_prompt_template
    assert agent.name == "security"
```

- [ ] **Step 3: Run tests**

Run: `pytest tests/agents/test_security.py -v`
Expected: PASS

- [ ] **Step 4: Commit**

```bash
git add pr_review/agents/security.py tests/agents/test_security.py
git commit -m "feat: add security review agent"
```

---

### Task 9: Logic Agent

**Files:**
- Create: `D:\Claude-Project\PR-Code-Review\pr_review\agents\logic.py`

- [ ] **Step 1: Write the logic agent**

```python
from pr_review.agents.base import BaseAgent


LOGIC_SYSTEM_PROMPT = """You are a senior software engineer reviewing code logic. Your expertise includes:

- Algorithm correctness and edge cases (off-by-one, empty collections, null values)
- Data flow and state management errors
- Error handling gaps (unhandled exceptions, silent failures)
- Concurrency issues (race conditions, deadlocks, thread safety)
- Incorrect conditionals or boolean logic
- Missing input validation
- Type errors or type mismatches
- Resource leaks (file handles, connections, memory)
- API contract violations (wrong arguments, incorrect return types)
- Async/await misuse
- Off-by-one errors in loops and array access
- Incorrect pagination handling

Analyze the code changes and flag logic issues. Be precise: cite exact file paths, line numbers, and provide specific fix suggestions. Only flag issues you are at least 80% confident about.

Output JSON format:
{
  "summary": "3 logic issues found",
  "grade": "needs-fix",
  "comments": [
    {
      "severity": "critical|high|medium|low|info",
      "path": "file/path.py",
      "line": 42,
      "message": "description of the logic issue",
      "suggestion": "how to fix it",
      "related_files": []
    }
  ]
}
"""


class LogicAgent(BaseAgent):
    name = "logic"
    system_prompt_template = LOGIC_SYSTEM_PROMPT
```

- [ ] **Step 2: Write tests**

`tests/agents/test_logic.py`:
```python
from pr_review.agents.logic import LogicAgent


def test_logic_agent_prompt():
    agent = LogicAgent()
    assert "edge cases" in agent.system_prompt_template
    assert "race conditions" in agent.system_prompt_template
    assert agent.name == "logic"
```

- [ ] **Step 3: Run tests**

Run: `pytest tests/agents/test_logic.py -v`
Expected: PASS

- [ ] **Step 4: Commit**

```bash
git add pr_review/agents/logic.py tests/agents/test_logic.py
git commit -m "feat: add logic review agent"
```

---

### Task 10: Style Agent

**Files:**
- Create: `D:\Claude-Project\PR-Code-Review\pr_review\agents\style.py`

- [ ] **Step 1: Write the style agent**

```python
from pr_review.agents.base import BaseAgent


STYLE_SYSTEM_PROMPT = """You are a senior engineer reviewing code style and maintainability. Your expertise includes:

- Code readability: overly complex expressions, unclear variable/function names
- Naming conventions: consistency with project style (snake_case, camelCase, etc.)
- Code duplication: repeated patterns that should be extracted
- Function/class length: functions doing too much, violating single-responsibility
- Dead code: unused imports, variables, functions, unreachable code
- Comment quality: misleading comments, missing docstrings for public APIs, commented-out code
- Magic numbers/strings: hardcoded values that should be constants
- Error message quality: vague or unhelpful error messages
- Inconsistent formatting that reduces readability
- Framework idiomatic usage: not following framework conventions

Do NOT flag trivial style issues (whitespace, minor formatting) unless they significantly impact readability.
Only report issues you are at least 80% confident about.

Output JSON format:
{
  "summary": "2 style improvements suggested",
  "grade": "needs-discussion",
  "comments": [
    {
      "severity": "medium|low|info",
      "path": "file/path.py",
      "line": 42,
      "message": "description of the style concern",
      "suggestion": "suggested improvement",
      "related_files": []
    }
  ]
}
"""


class StyleAgent(BaseAgent):
    name = "style"
    system_prompt_template = STYLE_SYSTEM_PROMPT
```

- [ ] **Step 2: Write tests**

`tests/agents/test_style.py`:
```python
from pr_review.agents.style import StyleAgent


def test_style_agent_prompt():
    agent = StyleAgent()
    assert "readability" in agent.system_prompt_template
    assert "duplication" in agent.system_prompt_template
    assert agent.name == "style"
```

- [ ] **Step 3: Run tests**

Run: `pytest tests/agents/test_style.py -v`
Expected: PASS

- [ ] **Step 4: Commit**

```bash
git add pr_review/agents/style.py tests/agents/test_style.py
git commit -m "feat: add style review agent"
```

---

### Task 11: Orchestrator

**Files:**
- Create: `D:\Claude-Project\PR-Code-Review\pr_review\orchestrator.py`

- [ ] **Step 1: Write the orchestrator**

```python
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
```

- [ ] **Step 2: Write tests**

`tests/test_orchestrator.py`:
```python
from pr_review.orchestrator import _deduplicate, _sort_comments, _filter_info_comments, _build_review_body
from pr_review.models import ReviewComment, AgentResult


class TestDeduplicate:
    def test_removes_duplicates(self):
        comments = [
            ReviewComment(severity="high", path="a.py", line=1, message="Bug"),
            ReviewComment(severity="high", path="a.py", line=1, message="Bug"),
        ]
        result = _deduplicate(comments)
        assert len(result) == 1

    def test_keeps_different(self):
        comments = [
            ReviewComment(severity="high", path="a.py", line=1, message="Bug"),
            ReviewComment(severity="low", path="b.py", line=5, message="Style"),
        ]
        result = _deduplicate(comments)
        assert len(result) == 2


class TestSortComments:
    def test_critical_first(self):
        comments = [
            ReviewComment(severity="low", path="z.py", line=1, message="Low"),
            ReviewComment(severity="critical", path="a.py", line=1, message="Critical"),
        ]
        sorted_c = _sort_comments(comments)
        assert sorted_c[0].severity == "critical"

    def test_same_severity_by_path(self):
        comments = [
            ReviewComment(severity="high", path="b.py", line=1, message="B"),
            ReviewComment(severity="high", path="a.py", line=1, message="A"),
        ]
        sorted_c = _sort_comments(comments)
        assert sorted_c[0].path == "a.py"


class TestFilterInfoComments:
    def test_filters_info_by_default(self):
        comments = [
            ReviewComment(severity="high", path="a.py", line=1, message="Bug"),
            ReviewComment(severity="info", path="a.py", line=2, message="Nit"),
        ]
        filtered = _filter_info_comments(comments, verbose=False)
        assert len(filtered) == 1
        assert filtered[0].severity == "high"

    def test_keeps_info_when_verbose(self):
        comments = [
            ReviewComment(severity="info", path="a.py", line=1, message="Nit"),
        ]
        filtered = _filter_info_comments(comments, verbose=True)
        assert len(filtered) == 1


class TestBuildReviewBody:
    def test_builds_valid_markdown(self):
        results = [
            AgentResult(agent="security", summary="No issues", grade="approved", comments=[]),
            AgentResult(agent="logic", summary="One bug", grade="needs-fix", comments=[]),
        ]
        body = _build_review_body(results)
        assert "Security" in body
        assert "Logic" in body
        assert "needs-fix" in body
```

- [ ] **Step 3: Run tests**

Run: `pytest tests/test_orchestrator.py -v`
Expected: all tests PASS

- [ ] **Step 4: Commit**

```bash
git add pr_review/orchestrator.py tests/test_orchestrator.py
git commit -m "feat: add orchestrator for multi-agent dispatch and result aggregation"
```

---

### Task 12: CLI Entry Point

**Files:**
- Create: `D:\Claude-Project\PR-Code-Review\pr_review\cli.py`

- [ ] **Step 1: Write the CLI**

```python
from __future__ import annotations

import asyncio
from typing import Optional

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
                    click.echo(f"    💡 {c['suggestion']}")

    elif status == "posted":
        click.echo(f"\n✅ Review posted successfully!")
        click.echo(f"PR: {result['pr']}")
        click.echo(f"Review ID: {result['review_id']}")

    else:
        click.echo(f"Unexpected status: {status}")
        click.echo(str(result))


if __name__ == "__main__":
    main()
```

- [ ] **Step 2: Write tests**

`tests/test_cli.py`:
```python
from click.testing import CliRunner

from pr_review.cli import main


def test_cli_help():
    runner = CliRunner()
    result = runner.invoke(main, ["--help"])
    assert result.exit_code == 0
    assert "PR_URL" in result.output


def test_cli_invalid_url():
    runner = CliRunner()
    result = runner.invoke(main, ["not-a-url"])
    assert result.exit_code != 0
    assert "Invalid" in str(result.exception) or "Invalid" in result.output
```

- [ ] **Step 3: Run tests**

Run: `pytest tests/test_cli.py -v`
Expected: all tests PASS

- [ ] **Step 4: Manual smoke test**

```bash
pr-review --help
```

Expected: shows help text with all options.

- [ ] **Step 5: Commit**

```bash
git add pr_review/cli.py tests/test_cli.py
git commit -m "feat: add CLI entry point with click"
```

---

### Task 13: Integration Test

**Files:**
- Create: `D:\Claude-Project\PR-Code-Review\tests\test_integration.py`

- [ ] **Step 1: Write integration test (simulated end-to-end)**

```python
"""Integration test: runs the full pipeline with mocked APIs."""

import json

import httpx
import pytest
import respx

from pr_review.orchestrator import run_review
from pr_review.deepseek_client import DEEPSEEK_API_URL


@pytest.mark.asyncio
@respx.mock
async def test_full_review_pipeline():
    """Simulate a complete review: fetch PR, analyze, dry-run output."""
    owner, repo, pr_num = "test-owner", "test-repo", 1

    # Mock PR info
    respx.get(f"https://api.github.com/repos/{owner}/{repo}/pulls/{pr_num}").respond(
        200, json={
            "title": "Add user authentication",
            "body": "Adds login/signup functionality",
            "user": {"login": "dev-user"},
            "base": {"ref": "main"},
            "head": {"ref": "feat-auth"},
        }
    )

    # Mock PR files
    respx.get(f"https://api.github.com/repos/{owner}/{repo}/pulls/{pr_num}/files").respond(
        200, json=[
            {
                "filename": "auth.py",
                "status": "added",
                "additions": 30,
                "deletions": 0,
                "patch": "@@ -0,0 +1,30 @@\\n+import os\\n+\\n+def login(username, password):\\n+    query = f\\\"SELECT * FROM users WHERE username='{username}'\\\"\\n+    print(f\\\"User {username} logged in\\\")\\n+",
                "contents_url": f"https://api.github.com/repos/{owner}/{repo}/contents/auth.py",
            }
        ]
    )

    # Mock file content
    respx.get(f"https://raw.githubusercontent.com/{owner}/{repo}/feat-auth/auth.py").respond(
        200,
        text="""import os\n\ndef login(username, password):\n    query = f"SELECT * FROM users WHERE username='{username}'"\n    print(f"User {username} logged in")\n""",
    )

    # Mock DeepSeek responses for all 3 agents
    security_result = {
        "summary": "1 critical issue: SQL injection",
        "grade": "needs-fix",
        "comments": [
            {
                "severity": "critical",
                "path": "auth.py",
                "line": 4,
                "message": "SQL injection: user input directly concatenated into query",
                "suggestion": "Use parameterized query: cursor.execute('SELECT * FROM users WHERE username = %s', (username,))",
                "related_files": [],
            }
        ],
    }
    logic_result = {
        "summary": "No logic issues found",
        "grade": "approved",
        "comments": [],
    }
    style_result = {
        "summary": "Minor style concern",
        "grade": "needs-discussion",
        "comments": [
            {
                "severity": "low",
                "path": "auth.py",
                "line": 5,
                "message": "print() used instead of proper logging",
                "suggestion": "Replace with logging module",
                "related_files": [],
            }
        ],
    }

    respx.post(DEEPSEEK_API_URL).respond(
        200, json={"choices": [{"message": {"content": json.dumps(security_result)}}]}
    )

    # Need 3 separate calls since gather sends 3 requests
    # respx matches by URL, not by body — we can use multiple handlers with call counting

    # Run the review (dry-run mode)
    result = await run_review(
        f"https://github.com/{owner}/{repo}/pull/{pr_num}",
        agents=["security", "logic", "style"],
        action="COMMENT",
        dry_run=True,
        verbose=False,
    )

    assert result["status"] == "dry_run"
    assert result["pr"] == f"{owner}/{repo}#{pr_num}"
    assert "review_body" in result
```

Note: The DeepSeek mock above only registers one response but `gather` sends 3 concurrent requests. To fix, register the route with a side_effect that returns the same response 3 times:

Replace the single `respx.post(DEEPSEEK_API_URL).respond(...)` with:
```python
security_resp = httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(security_result)}}]})
route = respx.post(DEEPSEEK_API_URL)
route.return_value = security_resp  # returns same response for all concurrent calls
```

- [ ] **Step 2: Fix the test with proper mock setup**

```python
"""Integration test: runs the full pipeline with mocked APIs."""

import json
import httpx
import pytest
import respx

from pr_review.orchestrator import run_review
from pr_review.deepseek_client import DEEPSEEK_API_URL


@pytest.mark.asyncio
@respx.mock
async def test_full_review_pipeline_dry_run():
    owner, repo, pr_num = "test-owner", "test-repo", 1

    # Mock PR info
    respx.get(f"https://api.github.com/repos/{owner}/{repo}/pulls/{pr_num}").respond(
        200, json={
            "title": "Add user authentication",
            "body": "Adds login/signup functionality",
            "user": {"login": "dev-user"},
            "base": {"ref": "main"},
            "head": {"ref": "feat-auth"},
        }
    )

    # Mock PR files
    respx.get(f"https://api.github.com/repos/{owner}/{repo}/pulls/{pr_num}/files").respond(
        200, json=[
            {
                "filename": "auth.py",
                "status": "added",
                "additions": 30,
                "deletions": 0,
                "patch": "@@ -0,0 +1,30 @@\n+import os\n+\n+def login(username, password):\n+    query = f\"SELECT * FROM users WHERE username='{username}'\"\n+    print(f\"User {username} logged in\")",
                "contents_url": f"https://api.github.com/repos/{owner}/{repo}/contents/auth.py",
            }
        ]
    )

    # Mock file content
    respx.get(f"https://raw.githubusercontent.com/{owner}/{repo}/feat-auth/auth.py").respond(
        200,
        text="""import os\n\ndef login(username, password):\n    query = f"SELECT * FROM users WHERE username='{username}'"\n    print(f"User {username} logged in")""",
    )

    # Mock DeepSeek: same response format for all concurrent calls
    result_payload = {
        "summary": "1 issue found",
        "grade": "needs-fix",
        "comments": [
            {
                "severity": "critical",
                "path": "auth.py",
                "line": 4,
                "message": "SQL injection vulnerability",
                "suggestion": "Use parameterized query",
                "related_files": [],
            }
        ],
    }
    route = respx.post(DEEPSEEK_API_URL)
    route.return_value = httpx.Response(
        200, json={"choices": [{"message": {"content": json.dumps(result_payload)}}]}
    )

    result = await run_review(
        f"https://github.com/{owner}/{repo}/pull/{pr_num}",
        agents=["security"],
        action="COMMENT",
        dry_run=True,
    )

    assert result["status"] == "dry_run"
    assert "review_body" in result
    assert result["agent_results"][0]["agent"] == "security"
```

- [ ] **Step 3: Run tests**

Run: `pytest tests/test_integration.py -v`
Expected: PASS

- [ ] **Step 4: Run all tests**

Run: `pytest -v`
Expected: all tests PASS

- [ ] **Step 5: Commit**

```bash
git add tests/test_integration.py
git commit -m "test: add integration test for full review pipeline"
```
