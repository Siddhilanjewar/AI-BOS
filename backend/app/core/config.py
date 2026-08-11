from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    APP_NAME: str = "RACI Multi-Agent System"
    ENV: str = "development"

    DATABASE_URL: str = "mysql+pymysql://raci_user:raci_pass@localhost:3306/raci_db"

    JWT_SECRET: str = "change-me-in-env"
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRE_MINUTES: int = 480

    LLM_PROVIDER: str = "anthropic"  # anthropic | openai | nvidia | ollama
    ANTHROPIC_API_KEY: str = ""
    LLM_MODEL: str = "claude-sonnet-5"
    OPENAI_API_KEY: str = ""
    OPENAI_MODEL: str = "gpt-4o-mini"
    NVIDIA_API_KEY: str = ""
    NVIDIA_MODEL: str = "nvidia/nvidia-nemotron-nano-9b-v2"
    NVIDIA_BASE_URL: str = "https://integrate.api.nvidia.com/v1"
    OLLAMA_BASE_URL: str = "http://localhost:11434"
    OLLAMA_MODEL: str = "llama3.1"
    LLM_REQUEST_TIMEOUT_SECONDS: float = 120.0

    EMBEDDING_MODEL: str = "sentence-transformers/all-MiniLM-L6-v2"
    CHROMA_PERSIST_DIR: str = "./chroma_data"

    WORKLOAD_MAX_UTILIZATION: float = 90.0
    SEMANTIC_MATCH_THRESHOLD: float = 0.55
    CONSULTED_SKILL_THRESHOLD: float = 60.0
    MANDATORY_SKILL_MIN_PCT: float = 15.0
    MAX_RESPONSIBLE_ACTIVITIES_PER_EMPLOYEE: int = 2

    STORAGE_DIR: str = "./storage/proposals"

    CORS_ORIGINS: str = "http://localhost:5173,http://localhost:3000"


@lru_cache
def get_settings() -> Settings:
    return Settings()
