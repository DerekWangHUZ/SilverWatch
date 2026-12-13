"""AI 解读流水线测试：正常路径（mock LLM）与 Fallback 降级路径。"""
import json
import time
from pathlib import Path

import pytest

from tests.conftest import device_headers, logged_in, wait_for

FIXTURES = Path(__file__).resolve().parent.parent.parent / "docs" / "contracts" / "fixtures"
HDRS = device_headers("dev-token-bs-a1b2c3")

LLM_JSON = json.loads((FIXTURES / "interpretation_ready.json").read_text(encoding="utf-8"))


async def _create_incident(client) -> str:
    item = json.loads((FIXTURES / "event_fall_confirmed.json").read_text(encoding="utf-8"))
    resp = await client.post("/api/v1/ingest/events", json={"items": [item]}, headers=HDRS)
    assert resp.status_code == 200
    async with logged_in(client, "caregiver_demo") as headers:
        resp = await client.get("/api/v1/incidents", headers=headers)
        return resp.json()["items"][0]["incident_id"], headers


async def test_fallback_when_llm_not_configured(client):
    """未配置 LLM：解读自动走规则模板 Fallback（<=500ms），链路不卡死。"""
    incident_id, headers = await _create_incident(client)

    async def poll():
        resp = await client.get(
            f"/api/v1/incidents/{incident_id}/interpretation", headers=headers)
        if resp.status_code == 200:
            return resp.json()
        return None

    interp = await wait_for(poll, timeout=12)
    assert interp["status"] == "fallback"
    assert interp["model_meta"]["is_fallback"] is True
    assert interp["model_meta"]["latency_ms"] <= 500
    assert interp["severity"] in ("low", "medium", "high", "critical")
    assert interp["headline"]
    assert interp["family_notice"]

    # 家属通知已生成（eld_demo_02 绑定家属 family_demo2）
    async with logged_in(client, "family_demo2") as fheaders:
        resp = await client.get("/api/v1/me/notifications", headers=fheaders)
        items = resp.json()["items"]
        assert len(items) == 1
        assert items[0]["incident_id"] == incident_id
        assert items[0]["headline"] == interp["headline"]


async def test_llm_ready_path_with_mock(client, monkeypatch):
    """配置 LLM（mock chat_json 返回合法 JSON）：解读 status=ready。"""
    async def fake_chat_json(system_prompt: str, user_prompt: str, **kwargs) -> str:
        # status / model_meta 由后端生成，不属于模型输出契约（extra=forbid）
        payload = {k: v for k, v in LLM_JSON.items()
                   if k not in ("model_meta", "status")}
        return json.dumps(payload, ensure_ascii=False)

    monkeypatch.setattr("app.ai.llm_client.chat_json", fake_chat_json)
    incident_id, headers = await _create_incident(client)

    async def poll():
        resp = await client.get(
            f"/api/v1/incidents/{incident_id}/interpretation", headers=headers)
        if resp.status_code == 200:
            return resp.json()
        return None

    interp = await wait_for(poll, timeout=12)
    assert interp["status"] == "ready"
    assert interp["severity"] == "high"
    assert interp["model_meta"]["is_fallback"] is False
    assert interp["model_meta"]["prompt_version"] == "v2"
    assert interp["model_meta"]["route_tier"] == "fast"


async def test_llm_timeout_falls_back(client, monkeypatch):
    """LLM 超时/异常：自动降级 Fallback，工单详情依然可用。"""
    async def broken_chat_json(system_prompt: str, user_prompt: str, **kwargs) -> str:
        raise TimeoutError("LLM timeout")

    monkeypatch.setattr("app.ai.llm_client.chat_json", broken_chat_json)
    incident_id, headers = await _create_incident(client)

    async def poll():
        resp = await client.get(
            f"/api/v1/incidents/{incident_id}/interpretation", headers=headers)
        if resp.status_code == 200:
            return resp.json()
        return None

    started = time.perf_counter()
    interp = await wait_for(poll, timeout=12)
    elapsed = time.perf_counter() - started
    assert interp["status"] == "fallback"
    assert interp["model_meta"]["latency_ms"] <= 500
    assert elapsed < 11


async def test_llm_malformed_actions_falls_back(client, monkeypatch):
    """模型输出 recommended_actions 缺少 detail 时，校验拦截并安全降级，避免读接口 500。"""
    async def bad_actions_chat_json(system_prompt: str, user_prompt: str, **kwargs) -> str:
        payload = {k: v for k, v in LLM_JSON.items() if k not in ("model_meta", "status")}
        payload["recommended_actions"] = [{"priority": 1, "action": "缺少 detail 字段"}]
        return json.dumps(payload, ensure_ascii=False)

    monkeypatch.setattr("app.ai.llm_client.chat_json", bad_actions_chat_json)
    incident_id, headers = await _create_incident(client)

    async def poll():
        resp = await client.get(
            f"/api/v1/incidents/{incident_id}/interpretation", headers=headers)
        if resp.status_code == 200:
            return resp.json()
        return None

    interp = await wait_for(poll, timeout=12)
    assert interp["status"] == "fallback"
    assert interp["model_meta"]["is_fallback"] is True
