"""大模型客户端：OpenAI Compatible API，厂商无关。

- LLM_BASE_URL / LLM_API_KEY / LLM_MODEL 全部环境变量注入；
- 任何兼容端点（华为云 MaaS / DeepSeek 官方 / 本地 vLLM / Ollama 等）改 env 即切换；
- 未配置 API Key 时抛 LLMNotConfigured，由上层直接走规则模板 Fallback。
"""
import asyncio

from openai import AsyncOpenAI

from app.core.config import get_settings


class LLMNotConfigured(Exception):
    pass


def get_client() -> AsyncOpenAI:
    s = get_settings()
    if not s.llm_api_key or not s.llm_base_url:
        raise LLMNotConfigured("LLM_BASE_URL / LLM_API_KEY 未配置")
    return AsyncOpenAI(api_key=s.llm_api_key, base_url=s.llm_base_url)


async def chat_json(system_prompt: str, user_prompt: str) -> str:
    """请求模型输出 JSON 文本；超时/异常由调用方捕获并降级。"""
    s = get_settings()
    client = get_client()
    resp = await asyncio.wait_for(
        client.chat.completions.create(
            model=s.llm_model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            response_format={"type": "json_object"},
            temperature=0.3,
        ),
        timeout=s.llm_timeout_s,
    )
    return resp.choices[0].message.content or ""
