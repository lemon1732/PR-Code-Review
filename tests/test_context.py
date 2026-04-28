from pr_review.context import estimate_token_count, build_review_prompt
from pr_review.models import FileDiff


def test_estimate_token_count():
    text = "hello world " * 100  # 1200 chars
    tokens = estimate_token_count(text)
    assert tokens == 300  # 1200 / 4


def test_build_review_prompt_basic():
    files = [
        FileDiff(
            path="app.py", status="modified",
            additions=2, deletions=1,
            diff="@@ -1,3 +1,4 @@\n-old\n+new\n+extra",
            contents_url="",
        ),
    ]
    contents = {"app.py": "def main():\n    pass\n"}
    prompt = build_review_prompt(files, contents)
    assert "app.py" in prompt
    assert "new" in prompt


def test_build_review_prompt_deleted_file():
    files = [
        FileDiff(
            path="removed.py", status="deleted",
            additions=0, deletions=10,
            diff="@@ -1,10 +0,0 @@\n-old code",
            contents_url="",
        ),
    ]
    contents = {"removed.py": ""}
    prompt = build_review_prompt(files, contents)
    assert "removed.py" in prompt
    assert "删除" in prompt


def test_build_review_prompt_python_with_changed_function():
    source = (
        "import os\n\ndef greet(name):\n    return f'Hello {name}'\n\n"
        "def main():\n    print(greet('World'))\n"
    )
    files = [
        FileDiff(
            path="greet.py", status="modified",
            additions=1, deletions=1,
            diff="@@ -2,3 +2,3 @@\n def greet(name):\n-    return f'Hi {name}'\n+    return f'Hello {name}'",
            contents_url="",
        ),
    ]
    contents = {"greet.py": source}
    prompt = build_review_prompt(files, contents)
    assert "greet" in prompt
    assert "main" in prompt  # caller should be found


def test_build_review_prompt_non_python():
    files = [
        FileDiff(
            path="README.md", status="modified",
            additions=1, deletions=0,
            diff="@@ -1 +1 @@\n-# Old\n+# New",
            contents_url="",
        ),
    ]
    contents = {"README.md": "# New Title\n\nContent"}
    prompt = build_review_prompt(files, contents)
    assert "README.md" in prompt
    assert "New" in prompt
