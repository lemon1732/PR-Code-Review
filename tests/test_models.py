from pr_review.models import ReviewComment, AgentResult, FileDiff, PRInfo, ReviewDraft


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


def test_review_draft_defaults():
    draft = ReviewDraft(
        body="LGTM",
        event="APPROVE",
        comments=[{"path": "src/app.py", "line": 42, "body": "Nice"}],
    )
    assert draft.body == "LGTM"
    assert draft.event == "APPROVE"
    assert draft.comments == [{"path": "src/app.py", "line": 42, "body": "Nice"}]

    # Default event should be COMMENT
    draft2 = ReviewDraft(body="Needs work")
    assert draft2.event == "COMMENT"
    assert draft2.comments == []
