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
""", encoding="utf-8")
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
""", encoding="utf-8")
    config = ProjectContextConfig(path=toml_path)
    assert config.name == "cli-tool"
    assert config.description == ""
    assert not config.is_empty
