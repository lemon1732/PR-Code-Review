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

    # Mock DeepSeek: same response for all concurrent calls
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
