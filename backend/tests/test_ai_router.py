"""MaaS 多模型分层路由测试。"""
from app.ai.llm_client import resolve_route
from app.core.config import get_settings


def test_route_tier_fallback_and_override(monkeypatch):
    monkeypatch.setenv("LLM_BASE_URL", "https://api.base.example/v1")
    monkeypatch.setenv("LLM_API_KEY", "base-key")
    monkeypatch.setenv("LLM_MODEL", "base-model")
    monkeypatch.setenv("LLM_FAST_MODEL", "glm-4-flash")
    monkeypatch.setenv("LLM_REASONING_MODEL", "deepseek-r1")
    monkeypatch.setenv("LLM_REASONING_TIMEOUT_S", "18.0")
    get_settings.cache_clear()

    fast = resolve_route("fast")
    assert fast.model == "glm-4-flash"
    assert fast.base_url == "https://api.base.example/v1"
    assert fast.provider == "api.base.example"

    reasoning = resolve_route("reasoning")
    assert reasoning.model == "deepseek-r1"
    assert reasoning.timeout_s == 18.0

    # 未单独配置时回退基础配置
    monkeypatch.delenv("LLM_FAST_MODEL")
    get_settings.cache_clear()
    fast_fb = resolve_route("fast")
    assert fast_fb.model == "base-model"
    get_settings.cache_clear()
