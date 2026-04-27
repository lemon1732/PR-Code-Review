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
            AgentResult(agent="security", summary="无问题", grade="approved", comments=[]),
            AgentResult(agent="logic", summary="一个bug", grade="needs-fix", comments=[]),
        ]
        body = _build_review_body(results)
        assert "安全审查" in body or "Security" in body
        assert "逻辑审查" in body or "logic" in body
        assert "需修复" in body or "needs-fix" in body
