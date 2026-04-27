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
