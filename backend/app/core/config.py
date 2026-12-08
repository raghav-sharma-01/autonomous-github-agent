from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field, model_validator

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
    github_client_id: str | None = None
    github_client_secret: str | None = None
    session_secret: str | None = None
    github_webhook_secret: str | None = None
    app_base_url: str = "http://localhost:3000"
    secure_cookies: bool = False
    issue_poll_interval_seconds: int = Field(default=300, ge=30, le=86400)
    groq_api_key: str | None = None
    groq_model: str = "openai/gpt-oss-20b"
    groq_timeout_seconds: int = Field(default=90, ge=10, le=300)
    sandbox_python_image: str = "autonomusgithubagent-api"
    sandbox_node_image: str = "node:20-alpine"
    sandbox_go_image: str = "golang:1.23-alpine"
    sandbox_rust_image: str = "rust:1.82-slim"
    sandbox_memory_limit: str = "1g"
    sandbox_cpu_limit: float = Field(default=1.0, ge=0.25, le=4.0)
    sandbox_process_limit: int = Field(default=128, ge=16, le=512)

    @model_validator(mode="after")
    def validate_production_security(self):
        if self.environment.lower() == "production":
            if not self.app_base_url.startswith("https://") or not self.secure_cookies:
                raise ValueError("Production requires an HTTPS APP_BASE_URL and SECURE_COOKIES=true.")
            required = ("github_client_id", "github_client_secret", "session_secret", "github_state_secret",
                        "github_app_id", "github_app_slug", "groq_api_key")
            missing = [name.upper() for name in required if not getattr(self, name)]
            if missing:
                raise ValueError("Production configuration is missing: " + ", ".join(missing))
            if not (self.github_app_private_key or (self.github_app_private_key_path and Path(self.github_app_private_key_path).is_file())):
                raise ValueError("Production requires GITHUB_APP_PRIVATE_KEY or a readable GITHUB_APP_PRIVATE_KEY_PATH.")
            for name in ("session_secret", "github_state_secret"):
                if len(getattr(self, name) or "") < 32:
                    raise ValueError(f"{name.upper()} must contain at least 32 characters in production.")
        return self

    @property
    def sandbox_images(self) -> dict[str, str]:
        return {"python": self.sandbox_python_image, "node": self.sandbox_node_image,
                "go": self.sandbox_go_image, "rust": self.sandbox_rust_image}

    @property
    def github_app_configured(self) -> bool:
        has_key = bool(self.github_app_private_key) or bool(
            self.github_app_private_key_path and Path(self.github_app_private_key_path).is_file()
        )
        return all((self.github_app_id, self.github_app_slug, self.github_state_secret)) and has_key

settings = Settings()
