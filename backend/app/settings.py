from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    database_url: str = "postgresql+asyncpg://localhost/ve_intelligence"
    redis_url: str = "redis://127.0.0.1:6379/0"
    allowed_origins: str = (
        "http://127.0.0.1:5173,http://127.0.0.1:8081,"
        "https://aileadgen-three.vercel.app,https://ve-internal-ai-lead-gen.onrender.com"
    )
    crm_webhook_secret: SecretStr = SecretStr("")
    crm_sandbox_mode: bool = True
    crm_callback_url: str = ""
    crm_callback_allowed_hosts: str = "127.0.0.1,localhost"
    task_queue: str = Field(default="ve.research", pattern=r"^[\w.-]{1,100}$")
    free_only: bool = True

    @field_validator("database_url")
    @classmethod
    def async_postgres_driver(cls, value: str) -> str:
        if value.startswith("postgres://"):
            return "postgresql+asyncpg://" + value[len("postgres://") :]
        if value.startswith("postgresql://"):
            return "postgresql+asyncpg://" + value[len("postgresql://") :]
        return value

    @field_validator("free_only")
    @classmethod
    def require_free_mode(cls, value: bool) -> bool:
        if not value:
            raise ValueError("Only free provider mode is supported")
        return value

    allowed_origins: str = "http://127.0.0.1:5173"
    api_rate_limit_per_minute: int = Field(default=60, ge=1, le=10000)
    tavily_api_key: SecretStr = SecretStr("")
    firecrawl_api_key: SecretStr = SecretStr("")
    companies_house_api_key: SecretStr = SecretStr("")
    sec_user_agent: str = "VEIntelligence/0.1 (research@example.com)"
    llm_provider: str = "disabled"
    groq_api_key: SecretStr = SecretStr("")
    groq_base_url: str = "https://api.groq.com/openai/v1"
    groq_model: str = ""
    groq_fallback_model: str = ""
    ollama_base_url: str = "http://127.0.0.1:11434"
    ollama_model: str = ""
    gemini_api_key: SecretStr = SecretStr("")
    tavily_free_plan_confirmed: bool = False
    firecrawl_free_plan_confirmed: bool = False
    tavily_monthly_limit: int = Field(default=0, ge=0)
    firecrawl_monthly_limit: int = Field(default=0, ge=0)
    search_credits_per_job: int = Field(default=8, ge=0, le=10)
    firecrawl_pages_per_job: int = Field(default=5, ge=0, le=5)
    registry_cache_days: int = Field(default=7, ge=1, le=90)
    website_cache_days: int = Field(default=7, ge=1, le=90)
    domain_cache_days: int = Field(default=30, ge=1, le=180)
    reputation_cache_days: int = Field(default=3, ge=1, le=30)
    warning_cache_days: int = Field(default=1, ge=1, le=30)
    provider_timeout_seconds: int = Field(default=10, ge=1, le=60)
