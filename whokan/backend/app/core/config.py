from typing import List

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Read from the environment; .env.example describes them."""
    model_config = SettingsConfigDict(case_sensitive=True)

    API_V1_STR: str = "/api/v1"
    PROJECT_NAME: str = "WhoKan"
    ENVIRONMENT: str = "development"
    LOG_LEVEL: str = "info"
    DEBUG: bool = False

    SECRET_KEY: str = Field(min_length=1)
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 11520  # 8 days

    # The whole URL, or its parts
    DATABASE_URL: str = ""
    POSTGRES_USER: str = "postgres"
    POSTGRES_PASSWORD: str = "postgres"
    POSTGRES_HOST: str = "postgres"
    POSTGRES_PORT: str = "5432"
    POSTGRES_DB: str = "app_db"

    # A JSON list. Pages from the API's own origin always work.
    BACKEND_CORS_ORIGINS: List[str] = []

    # Rate limits. Name the header holding the visitor's address when a proxy
    # that always sets it is in front (Cloudflare: CF-Connecting-IP).
    RATE_LIMITS: bool = True
    CLIENT_IP_HEADER: str = ""

    # Email, for confirming addresses and new passwords. Off without a name and password.
    SITE_URL: str = "http://localhost:8080"  # where links in emails go
    MAIL_HOST: str = "smtp.gmail.com"
    MAIL_PORT: int = 465
    MAIL_TLS: bool = True
    MAIL_USERNAME: str = ""
    MAIL_PASSWORD: str = ""
    MAIL_A_DAY: int = 100
    MAIL_TO_EXAMPLES: bool = False  # example.com and the like, for tests: real mail there bounces

    @model_validator(mode="after")
    def fill_in(self) -> "Settings":
        if not self.BACKEND_CORS_ORIGINS and self.ENVIRONMENT == "development":
            self.BACKEND_CORS_ORIGINS = ["http://localhost:3000", "http://localhost:8080"]
        if not self.DATABASE_URL:
            self.DATABASE_URL = (
                f"postgresql://{self.POSTGRES_USER}:{self.POSTGRES_PASSWORD}"
                f"@{self.POSTGRES_HOST}:{self.POSTGRES_PORT}/{self.POSTGRES_DB}")
        return self


settings = Settings()
