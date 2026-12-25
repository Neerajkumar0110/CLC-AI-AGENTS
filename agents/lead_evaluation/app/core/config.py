from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):

    APP_NAME: str = "CLC Lead Interest Scoring Engine"
    APP_ENV: str = "development"
    DEBUG: bool = False

    LLM_PROVIDER: str = "none"
    LLM_MODEL: str = ""
    GEMINI_API_KEY: str = ""

    LLM_TIMEOUT_SECONDS: int = Field(
        default=30,
        ge=5,
        le=120,
    )

    MAX_REQUEST_BODY_BYTES: int = Field(default=65536, ge=1024, le=1048576)

    DATABASE_URL: str = "sqlite:///./clc_leads.db"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()

