"""大模型客户端与 MaaS 多模型分层路由：OpenAI Compatible API，厂商无关。

- 支持 fast（应急低延迟）/ reasoning（深度推理与多轮问答）/ embedding（知识库向量化）三档路由；
- 各档未单独配置时自动回退至基础 LLM_BASE_URL / LLM_API_KEY / LLM_MODEL；
- 未配置 API Key 时抛 LLMNotConfigured，由上层走规则模板 Fallback；
- embed_texts 未配置或超时返回 None，由 RAG 层无感降级本地检索。
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
from dataclasses import dataclass
from typing import Literal
from urllib.parse import urlparse

from openai import AsyncOpenAI, BadRequestError

from app.core.config import get_settings

logger = logging.getLogger(__name__)

RouteTier = Literal["fast", "reasoning"]


class LLMNotConfigured(Exception):
    pass


@dataclass(frozen=True)
class ResolvedRoute:
    tier: RouteTier
    base_url: str
    api_key: str
    model: str
    timeout_s: float
    provider: str


def resolve_route(tier: RouteTier = "fast") -> ResolvedRoute:
    s = get_settings()
    if tier == "reasoning":
        base_url = s.llm_reasoning_base_url or s.llm_base_url
        api_key = s.llm_reasoning_api_key or s.llm_api_key
        model = s.llm_reasoning_model or s.llm_model
        timeout_s = s.llm_reasoning_timeout_s if s.llm_reasoning_model else max(s.llm_timeout_s, 8.0)
    else:
        base_url = s.llm_fast_base_url or s.llm_base_url
        api_key = s.llm_fast_api_key or s.llm_api_key
        model = s.llm_fast_model or s.llm_model
        timeout_s = s.llm_fast_timeout_s if s.llm_fast_model else s.llm_timeout_s

    provider = urlparse(base_url).hostname or base_url or "unknown"
    return ResolvedRoute(
        tier=tier,
        base_url=base_url,
        api_key=api_key,
        model=model,
        timeout_s=timeout_s,
        provider=provider,
    )


def get_client(tier: RouteTier = "fast") -> tuple[AsyncOpenAI, ResolvedRoute]:
    route = resolve_route(tier)
    if not route.api_key or not route.base_url:
        raise LLMNotConfigured("LLM_BASE_URL / LLM_API_KEY 未配置")
    return AsyncOpenAI(api_key=route.api_key, base_url=route.base_url), route


_THINK_RE = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)
_FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)\s*```", re.DOTALL | re.IGNORECASE)


def parse_json_object(raw: str) -> dict:
    """从模型文本中提取并解析单个 JSON 对象，兼容思考标签与 Markdown 围栏。"""
    cleaned = _THINK_RE.sub("", raw or "").strip()
    if not cleaned:
        raise ValueError("模型返回为空")
    candidates = [cleaned]
    fence_match = _FENCE_RE.search(cleaned)
    if fence_match:
        candidates.append(fence_match.group(1).strip())
    first_brace = cleaned.find("{")
    last_brace = cleaned.rfind("}")
    if first_brace != -1 and last_brace > first_brace:
        candidates.append(cleaned[first_brace : last_brace + 1].strip())

    last_err: Exception | None = None
    for candidate in candidates:
        try:
            parsed = json.loads(candidate)
        except json.JSONDecodeError as exc:
            last_err = exc
            continue
        if not isinstance(parsed, dict):
            raise ValueError("模型输出不是 JSON 对象")
        return parsed
    raise ValueError(f"模型输出无法解析为 JSON 对象: {last_err}")


async def _create_completion(
    client: AsyncOpenAI,
    route: ResolvedRoute,
    messages: list[dict[str, str]],
    *,
    json_mode: bool,
    temperature: float,
) -> str:
    kwargs: dict = {
        "model": route.model,
        "messages": messages,
        "temperature": temperature,
    }
    if json_mode:
        kwargs["response_format"] = {"type": "json_object"}
    try:
        resp = await asyncio.wait_for(
            client.chat.completions.create(**kwargs),
            timeout=route.timeout_s,
        )
    except BadRequestError:
        if not json_mode:
            raise
        kwargs.pop("response_format", None)
        resp = await asyncio.wait_for(
            client.chat.completions.create(**kwargs),
            timeout=route.timeout_s,
        )
    return resp.choices[0].message.content or ""


async def chat_json(
    system_prompt: str,
    user_prompt: str,
    *,
    tier: RouteTier = "fast",
    temperature: float = 0.3,
) -> str:
    """请求模型输出 JSON 文本；超时/异常由调用方捕获并降级。"""
    client, route = get_client(tier)
    return await _create_completion(
        client,
        route,
        [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        json_mode=True,
        temperature=temperature,
    )


async def chat_messages(
    messages: list[dict[str, str]],
    *,
    tier: RouteTier = "reasoning",
    json_mode: bool = True,
    temperature: float = 0.3,
) -> str:
    """多轮消息对话接口，供 AI 照护副驾驶使用。"""
    client, route = get_client(tier)
    return await _create_completion(
        client,
        route,
        messages,
        json_mode=json_mode,
        temperature=temperature,
    )


async def embed_texts(texts: list[str]) -> list[list[float]] | None:
    """调用 MaaS Embedding 模型生成向量；未配置或超时返回 None。"""
    s = get_settings()
    model = s.llm_embedding_model.strip()
    base_url = (s.llm_embedding_base_url or s.llm_base_url).strip()
    api_key = (s.llm_embedding_api_key or s.llm_api_key).strip()
    if not model or not base_url or not api_key or not texts:
        return None
    try:
        client = AsyncOpenAI(api_key=api_key, base_url=base_url)
        resp = await asyncio.wait_for(
            client.embeddings.create(model=model, input=texts),
            timeout=s.llm_embedding_timeout_s,
        )
        ordered = sorted(resp.data, key=lambda item: item.index)
        return [list(item.embedding) for item in ordered]
    except Exception as exc:  # noqa: BLE001
        logger.warning("MaaS Embedding 调用失败，降级本地检索: %s", exc)
        return None
