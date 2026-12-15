"""应用配置：全部环境变量驱动，平台无关。"""
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "SilverWatch Backend"
    env: str = "dev"

    # 数据层（连接串即抽象：SQLite/MySQL/任何托管实例）
    database_url: str = "sqlite+aiosqlite:///./silverwatch.db"
    redis_url: str = "fakeredis://"

    # JWT
    jwt_secret: str = "dev-secret-change-me"
    jwt_algorithm: str = "HS256"
    jwt_expires_s: int = 86400

    # 跨域白名单（逗号分隔，例如 "https://live.silverwatch.us.ci"；留空不启用）
    cors_origins: str = ""

    # WS 一次性连接票据（用后即焚，Redis 只存哈希）
    ws_ticket_ttl_s: int = 60

    # 大模型（OpenAI Compatible API，厂商无关）
    llm_base_url: str = ""
    llm_api_key: str = ""
    llm_model: str = ""
    llm_timeout_s: float = 4.0

    # MaaS 多模型分层路由（未单独配置时自动回退至基础 llm_*）
    llm_fast_base_url: str = ""
    llm_fast_api_key: str = ""
    llm_fast_model: str = ""
    llm_fast_timeout_s: float = 4.5

    llm_reasoning_base_url: str = ""
    llm_reasoning_api_key: str = ""
    llm_reasoning_model: str = ""
    llm_reasoning_timeout_s: float = 15.0

    llm_embedding_base_url: str = ""
    llm_embedding_api_key: str = ""
    llm_embedding_model: str = ""
    llm_embedding_timeout_s: float = 2.5

    # 演示控制
    demo_max_concurrent: int = 3
    public_base_url: str = "http://127.0.0.1:8000"
    demo_device_token: str = "dev-token-bs-replay01"
    # 真机基站设备（bs-<MAC 后六位小写十六进制>），留空则不签发
    live_device_id: str = ""
    live_device_token: str = ""

    # 种子
    seed_password: str = "demo1234"
    seed_demo: bool | None = None

    # 心跳在线 TTL（秒）
    heartbeat_ttl_s: int = 30
    # 单批事件上限
    ingest_max_batch: int = 100


@lru_cache
def get_settings() -> Settings:
    return Settings()
