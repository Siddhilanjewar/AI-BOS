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

    # Skill recency scoring (Phase 8): how much a skill's quality score is
    # discounted based on how long ago the employee last used it.
    SKILL_RECENCY_SCORE_WITHIN_1_YEAR: float = 100.0
    SKILL_RECENCY_SCORE_1_TO_2_YEARS: float = 75.0
    SKILL_RECENCY_SCORE_2_TO_3_YEARS: float = 50.0
    SKILL_RECENCY_SCORE_BEYOND_3_YEARS: float = 25.0
    SKILL_RECENCY_UNKNOWN_SCORE: float = 50.0  # last_used_date not recorded -- neutral, not penalized or rewarded
    SKILL_PROJECT_COUNT_FULL_SCORE_THRESHOLD: int = 3

    # Execution tracking (Phase 10): a task whose actual progress trails its
    # schedule-derived expected progress by at least this many percentage
    # points (variance = actual - expected, so this is negative) is flagged
    # AT_RISK rather than left as plain IN_PROGRESS.
    PROGRESS_AT_RISK_VARIANCE_THRESHOLD: float = -15.0

    # Risk detection (Phase 11): how many working days ahead to look when
    # flagging a task as an imminent skill-gap/unassigned-resource risk.
    RISK_LOOKAHEAD_DAYS: int = 7

    # Dynamic replanning (Phase 12): minimum final_score advantage an
    # alternative candidate must have over a still-eligible CONFIRMED primary
    # before a reallocation is worth proposing to a manager at all (an
    # already-ineligible primary is always proposed regardless of this gap).
    REALLOCATION_MIN_SCORE_GAIN: float = 10.0

    # RAG evaluation (Phase 16): default cutoffs for Precision@K/Recall@K
    # when the API caller doesn't specify their own.
    RAG_EVAL_DEFAULT_K_VALUES: str = "1,3,5"

    WORK_HOURS_PER_DAY: float = 8.0
    WORKING_DAYS_PER_WEEK: int = 5
    RESOURCE_CALENDAR_DEFAULT_HORIZON_DAYS: int = 90
    RESOURCE_CALENDAR_MAX_RANGE_DAYS: int = 366

    STORAGE_DIR: str = "./storage/proposals"

    CORS_ORIGINS: str = "http://localhost:5173,http://localhost:3000"


@lru_cache
def get_settings() -> Settings:
    return Settings()
