from pr_review.agents.base import BaseAgent


class MinimalAgent(BaseAgent):
    name = "minimal"
    system_prompt_template = "You are a minimal test agent."


def test_build_system_prompt_with_context():
    agent = MinimalAgent()
    prompt = agent.build_system_prompt(project_context="Project: test")
    assert "Project: test" in prompt
    assert "minimal test agent" in prompt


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
