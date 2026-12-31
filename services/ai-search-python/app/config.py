from functools import lru_cache
from urllib.parse import quote

from pydantic import AliasChoices, Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class TelemetrySettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    otel_service_name: str = "ai-search-python"
    otel_exporter_otlp_traces_endpoint: str | None = None


class Settings(TelemetrySettings):
    database_url: str | None = None
    db_host: str | None = None
    db_port: int = 5432
    db_name: str | None = None
    db_username: str | None = None
    db_password: str | None = None
    aws_region: str = "ap-south-1"
    aws_sqs_endpoint: str | None = Field(
        default=None,
        validation_alias=AliasChoices(
            "aws_sqs_endpoint",
            "AWS_ENDPOINT_URL",
            "SQS_ENDPOINT_URL",
        ),
    )
    sqs_catalog_events_queue_url: str | None = Field(
        default=None,
        validation_alias=AliasChoices(
            "sqs_catalog_events_queue_url",
            "SQS_QUEUE_URL",
            "SQS_CATALOG_EVENTS_QUEUE_URL",
        ),
    )
    aws_access_key_id: str | None = None
    aws_secret_access_key: str | None = None
    embedding_model_name: str = "BAAI/bge-small-en-v1.5"
    reranker_model_name: str = "cross-encoder/ms-marco-MiniLM-L-6-v2"
    rerank_candidates: int = 12
    rerank_max_length: int = 160
    rerank_ce_weight: float = Field(default=0.45, ge=0.0, le=1.0)
    rerank_blend_k: int = Field(default=10, ge=1)
    enable_embedding_worker: bool = True
    llm_provider: str = "gemini"
    gemini_api_key: str | None = None
    gemini_api_keys: str | None = None
    gemini_model: str = "gemini-3.5-flash-lite"
    openai_compat_name: str = "openai-compat"
    openai_compat_base_url: str | None = None
    openai_compat_api_key: str | None = None
    openai_compat_model: str | None = None
    llm_fallback_order: str = "gemini,openai_compat"
    llm_quota_cooldown_seconds: int = 60
    llm_daily_quota_cooldown_seconds: int = 900
    rag_top_k: int = 5
    rag_timeout_seconds: float = 15.0

    @model_validator(mode="after")
    def configure_database_url(self) -> "Settings":
        if self.database_url and self.database_url.strip():
            return self

        required = (
            self.db_host,
            self.db_name,
            self.db_username,
            self.db_password,
        )
        if not all(required):
            raise ValueError(
                "DATABASE_URL or DB_HOST, DB_NAME, DB_USERNAME, and DB_PASSWORD are required"
            )

        self.database_url = (
            f"postgresql://{quote(self.db_username, safe='')}:"
            f"{quote(self.db_password, safe='')}@{self.db_host}:"
            f"{self.db_port}/{quote(self.db_name, safe='')}"
        )
        return self

    @field_validator("aws_sqs_endpoint", mode="before")
    @classmethod
    def normalize_sqs_endpoint(cls, value: str | None) -> str | None:
        if isinstance(value, str) and not value.strip():
            return None
        return value


@lru_cache
def get_settings() -> Settings:
    return Settings()


@lru_cache
def get_telemetry_settings() -> TelemetrySettings:
    return TelemetrySettings()
