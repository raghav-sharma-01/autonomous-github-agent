from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")
    app_name: str = "Autonomous GitHub Developer Agent"
    environment: str = "development"
    database_url: str = "postgresql+psycopg://agent:agent@localhost:5432/agent"
    github_app_id: str | None = None
    github_app_slug: str | None = None
    github_app_private_key: str | None = None
    github_app_private_key_path: str | None = None
    github_state_secret: str | None = None
    app_base_url: str = "http://localhost:8000"
    issue_poll_interval_seconds: int = Field(default=300, ge=30, le=86400)
    groq_api_key: str | None = None
    groq_model: str = "openai/gpt-oss-20b"
    groq_timeout_seconds: int = Field(default=90, ge=10, le=300)

    @property
    def github_app_configured(self) -> bool:
        has_key = bool(self.github_app_private_key) or bool(
            self.github_app_private_key_path and Path(self.github_app_private_key_path).is_file()
        )
        return all((self.github_app_id, self.github_app_slug, self.github_state_secret)) and has_key

settings = Settings()
