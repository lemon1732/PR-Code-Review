from __future__ import annotations

from pathlib import Path

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    deepseek_api_key: str = ""
    github_token: str = ""
    github_base_url: str = "https://api.github.com"
    deepseek_model: str = "deepseek-v4-flash"

    model_config = {"env_file": ".env", "env_file_encoding": "utf-8"}


class ProjectContextConfig:
    """Optional project context loaded from .pr-review.toml."""

    def __init__(self, path: Path | None = None) -> None:
        self.name: str = ""
        self.description: str = ""
        self.framework: str = ""
        self.priorities: list[str] = []
        self.ignore_patterns: list[str] = []

        if path is None:
            path = Path.cwd() / ".pr-review.toml"

        if path.exists():
            self._load(path)

    def _load(self, path: Path) -> None:
        import tomllib

        with path.open("rb") as f:
            data = tomllib.load(f)

        proj = data.get("project", {})
        self.name = proj.get("name", "")
        self.description = proj.get("description", "")
        self.framework = proj.get("framework", "")

        review = data.get("review", {})
        self.priorities = review.get("priorities", [])
        self.ignore_patterns = review.get("ignore_patterns", [])

    @property
    def system_prompt_suffix(self) -> str:
        """Return project context snippet to inject into agent prompts."""
        parts = []
        if self.name:
            parts.append(f"Project: {self.name}")
        if self.description:
            parts.append(f"Description: {self.description}")
        if self.framework:
            parts.append(f"Framework: {self.framework}")
        if self.priorities:
            parts.append("Review priorities: " + ", ".join(self.priorities))
        return "\n".join(parts)

    @property
    def is_empty(self) -> bool:
        return not any([self.name, self.description, self.framework, self.priorities])


settings = Settings()
