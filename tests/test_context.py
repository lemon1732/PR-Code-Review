from pr_review.context import (
    estimate_token_count,
    decide_strategy,
    group_files_by_directory,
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
    assert len(result) < 200
    assert result.endswith("(truncated)")


def test_truncate_context_preserves_diff_lines():
    text = "\n".join(f"line {i}" for i in range(1, 101))
    diff = "@@ -1,3 +50,5 @@"
    result = truncate_context(text, 100, diff=diff)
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
    """Large total context should trigger TWO_PHASE."""
    f = FileDiff(
        path="big.py", status="modified",
        additions=1, deletions=0,
        diff="@@ -1 +1 @@\n-old\n+new",
        contents_url="",
    )
    huge_content = "x" * (500_000)  # 500K chars ≈ 125K tokens
    strategy = decide_strategy([f], {"big.py": huge_content})
    assert strategy == ReviewStrategy.TWO_PHASE


def test_group_files_by_directory():
    files = [
        FileDiff(path="auth/login.py", status="added", additions=10, deletions=0, diff="@@ +1 @@", contents_url=""),
        FileDiff(path="auth/signup.py", status="modified", additions=5, deletions=0, diff="@@ -1 +1 @@", contents_url=""),
        FileDiff(path="config/settings.py", status="modified", additions=3, deletions=0, diff="@@ -1 +1 @@", contents_url=""),
        FileDiff(path="README.md", status="added", additions=1, deletions=0, diff="@@ +1 @@", contents_url=""),
    ]
    groups = group_files_by_directory(files)
    assert len(groups) == 3  # auth/, config/, __root__
    auth_group = [g for g in groups if any("auth" in f.path for f in g)]
    assert len(auth_group[0]) == 2  # login.py + signup.py
