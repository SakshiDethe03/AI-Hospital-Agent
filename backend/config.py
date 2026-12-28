from functools import lru_cache
from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: str

    openrouter_api_key: str = ""
    llm_model: str = ""
    
    # Comma-separated allowed frontend origins (no trailing slashes)
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # Optional Langflow email automation webhook / Run API URL
    langflow_webhook_url: str = ""
    langflow_api_key: str = ""

    # Preferred direct cloud email API (Render Free blocks SMTP port 587)
    brevo_api_key: str = ""

    # Optional SMTP email configuration (great for local dev with Gmail App Password)
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    email_from: str = ""

    @field_validator(
        "langflow_webhook_url",
        "langflow_api_key",
        "brevo_api_key",
        "smtp_host",
        "smtp_user",
        "smtp_password",
        "email_from",
        "openrouter_api_key",
        "llm_model",
        mode="before",
    )
    @classmethod
    def _strip_quotes_and_spaces(cls, value):
        """Render and cloud dashboards keep literal quotes if pasted from .env."""
        if isinstance(value, str):
            return value.strip().strip('"').strip("'")
        return value

    @field_validator("database_url", mode="before")
    @classmethod
    def _normalize_database_url(cls, value: str) -> str:
        """Auto-switch Neon/Render postgres:// or postgresql:// URLs to psycopg v3."""
        if isinstance(value, str):
            url = value.strip()
            if url.startswith("postgres://"):
                return "postgresql+psycopg://" + url[len("postgres://") :]
            if url.startswith("postgresql://"):
                return "postgresql+psycopg://" + url[len("postgresql://") :]
            return url
        return value

    @property
    def cors_origins_list(self) -> list[str]:
        return [
            origin.strip().rstrip("/")
            for origin in self.cors_origins.split(",")
            if origin.strip()
        ]


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()

