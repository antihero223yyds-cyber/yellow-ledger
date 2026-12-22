"""应用配置：所有环境相关参数均来自环境变量或本地 .env 文件。"""
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore", case_sensitive=False
    )

    APP_NAME: str = "小黄账 Yellow Ledger"
    ENV: str = "development"
    DATABASE_URL: str = (
        "mysql+pymysql://root@127.0.0.1:3306/yellow_ledger?charset=utf8mb4"
    )

    JWT_SECRET: str = "change-me-in-production"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_MINUTES: int = 30
    REFRESH_TOKEN_DAYS: int = 14

    DRAFT_TTL_MINUTES: int = 30
    AI_LOG_RETENTION_DAYS: int = 30

    CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173"
    # 可选：正则形式允许的来源，适配 Vercel 预览域名（例如 https://.*\.vercel\.app）
    CORS_ORIGIN_REGEX: str = ""
    RATE_LIMIT_ENABLED: bool = True
    LOGIN_RATE_LIMIT: int = 15
    AI_RATE_LIMIT_PER_MINUTE: int = 20
    INVITE_RATE_LIMIT: int = 30

    ALLOW_REGISTRATION_WITHOUT_INVITE: bool = False

    LLM_API_KEY: str = ""
    LLM_BASE_URL: str = "https://api.openai.com/v1"
    LLM_MODEL: str = "gpt-4o-mini"
    LLM_TIMEOUT_SECONDS: float = 20.0

    SUPPORTED_CURRENCIES: str = "CNY,USD,HKD,EUR,JPY,GBP,SGD,AUD,CAD,KRW,THB,MYR"

    @property
    def cors_origin_list(self) -> list[str]:
        # 浏览器 Origin 不带末尾斜杠，这里统一去掉避免配置了却匹配不上
        return [x.strip().rstrip("/") for x in self.CORS_ORIGINS.split(",") if x.strip()]

    @property
    def supported_currencies(self) -> tuple[str, ...]:
        return tuple(x.strip().upper() for x in self.SUPPORTED_CURRENCIES.split(",") if x.strip())

    @property
    def llm_configured(self) -> bool:
        return bool(self.LLM_API_KEY.strip())


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
