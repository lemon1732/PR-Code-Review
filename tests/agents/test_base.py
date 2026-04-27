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
    assert "80%" in prompt or "80％" in prompt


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
