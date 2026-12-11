from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str = "sqlite:///./placementpilot.db"
    llm_provider: str = "rules"  # rules | groq | openai | openai_compatible
    llm_base_url: str = "https://api.groq.com/openai/v1"
    llm_api_key: str = ""
    llm_model: str = ""
    groq_api_key: str = ""
    groq_model: str = "llama-3.3-70b-versatile"
    frontend_origin: str = "http://localhost:5173"
    reminder_check_seconds: int = 3600
    reminder_days: str = "7,3,1"
    inbox_watch_seconds: int = 10
    data_dir: str = "./data"
    require_auth: bool = True
    session_ttl_hours: int = 24
    api_auth_token: str = ""
    rate_limit_per_minute: int = 120
    manual_baseline_minutes: float = 8.0
    notify_webhook_url: str = ""
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = ""
    imap_host: str = ""
    imap_port: int = 993
    imap_user: str = ""
    imap_password: str = ""
    imap_folder: str = "INBOX"
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", case_sensitive=False)

    @property
    def active_api_key(self) -> str:
        return self.llm_api_key or self.groq_api_key

    @property
    def active_model(self) -> str:
        return self.llm_model or self.groq_model

    @property
    def resolved_data_dir(self) -> Path:
        return Path(self.data_dir).resolve()


settings = Settings()
