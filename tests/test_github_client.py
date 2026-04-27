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
    @pytest.mark.asyncio
    async def test_get_pr_info(self):
        client = GitHubClient()
        respx.get("https://api.github.com/repos/octocat/hello/pulls/1").return_value = (
            httpx.Response(200, json={
                "title": "Fix",
                "body": "Fixes the bug",
                "user": {"login": "octocat"},
                "base": {"ref": "main"},
                "head": {"ref": "fix-branch"},
            })
        )

        info = await client.get_pr_info("octocat", "hello", 1)
        assert info.title == "Fix"
        assert info.author == "octocat"
        assert info.base_branch == "main"

    @respx.mock
    @pytest.mark.asyncio
    async def test_get_pr_files(self):
        client = GitHubClient()
        respx.get("https://api.github.com/repos/octocat/hello/pulls/1/files").return_value = (
            httpx.Response(200, json=[
                {
                    "filename": "src/main.py",
                    "status": "modified",
                    "additions": 5,
                    "deletions": 2,
                    "patch": "@@ -1 +1,2 @@\n-old code\n+new code",
                    "contents_url": "https://api.github.com/repos/octocat/hello/contents/src/main.py",
                }
            ])
        )

        files = await client.get_pr_files("octocat", "hello", 1)
        assert len(files) == 1
        assert files[0].path == "src/main.py"
        assert "new code" in files[0].diff

    @respx.mock
    @pytest.mark.asyncio
    async def test_get_file_content(self):
        client = GitHubClient()
        respx.get("https://raw.githubusercontent.com/octocat/hello/main/src/main.py").return_value = (
            httpx.Response(200, text="# file content")
        )

        content = await client.get_file_content("octocat", "hello", "src/main.py", "main")
        assert content == "# file content"

    @respx.mock
    @pytest.mark.asyncio
    async def test_post_review(self):
        client = GitHubClient()
        respx.post("https://api.github.com/repos/octocat/hello/pulls/1/reviews").return_value = (
            httpx.Response(200, json={"id": 123})
        )

        draft = ReviewDraft(
            body="## Review Summary\nLooks good",
            event="COMMENT",
            comments=[{"path": "src/main.py", "position": 1, "body": "Fix this"}],
        )
        result = await client.post_review("octocat", "hello", 1, draft)
        assert result["id"] == 123
