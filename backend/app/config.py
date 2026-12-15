from functools import lru_cache
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import EmailStr, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", hide_input_in_errors=True)
    app_env: str = "local"
    database_url: str = "sqlite:///./bizmind.db"
    frontend_url: str = "http://localhost:3000"
    local_storage: Path = Path(".private")
    redis_url: str = ""
    s3_bucket: str = ""
    s3_endpoint_url: str = ""
    s3_path_style: bool = False
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = ""
    brevo_api_key: SecretStr = SecretStr("")
    brevo_sender_email: EmailStr | Literal[""] = ""
    inline_jobs: bool = False
    bootstrap_admin_email: EmailStr | Literal[""] = ""
    bootstrap_admin_password: SecretStr = SecretStr("")
    llm_base_url: str = ""
    llm_api_key: str = ""
    llm_model: str = ""
    max_upload_bytes: int = 10 * 1024 * 1024
    max_rows: int = 100_000
    max_columns: int = 150

    @property
    def production(self):
        return self.app_env != "local"

    @property
    def email_provider(self):
        if self.brevo_sender_email:
            return "brevo"
        return "smtp" if self.smtp_host else "outbox"

    @model_validator(mode="after")
    def validate_services(self):
        self.frontend_url = self.frontend_url.rstrip("/")
        origin = urlsplit(self.frontend_url)
        if origin.scheme not in {"http", "https"} or not origin.hostname or origin.path or origin.query or origin.fragment:
            raise ValueError("FRONTEND_URL must be a single origin")
        if self.database_url.startswith(("postgres://", "postgresql://")):
            self.database_url = "postgresql+psycopg://" + self.database_url.split("://", 1)[1]
        if bool(self.smtp_host) != bool(self.smtp_from):
            raise ValueError("Set both SMTP_HOST and SMTP_FROM to enable email delivery.")
        if bool(self.brevo_api_key.get_secret_value()) != bool(self.brevo_sender_email):
            raise ValueError("Set both BREVO_API_KEY and BREVO_SENDER_EMAIL to enable Brevo.")
        admin_password = self.bootstrap_admin_password.get_secret_value()
        if (self.bootstrap_admin_email or admin_password) and (
            not self.bootstrap_admin_email or not 12 <= len(admin_password) <= 128
        ):
            raise ValueError("Admin bootstrap requires an email and a password of 12 to 128 characters.")
        if self.production and not (
            self.database_url.startswith("postgresql+psycopg://")
            and self.s3_bucket and self.redis_url and self.email_provider != "outbox"
            and origin.scheme == "https"
        ):
            raise ValueError("Production requires PostgreSQL, private S3, Redis, email delivery and an HTTPS frontend")
        if self.llm_model and not (self.llm_base_url.startswith("https://") and self.llm_api_key):
            raise ValueError("An LLM model requires an HTTPS API base URL and API key")
        return self


@lru_cache
def get_settings():
    return Settings()
