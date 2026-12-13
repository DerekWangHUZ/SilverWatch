"""老人健康画像、隐私拦截与双模混合 RAG 检索测试。"""
import pytest

from app.ai import rag
from tests.conftest import logged_in


async def test_elder_profile_update_and_family_isolation(client):
    async with logged_in(client, "caregiver_demo") as headers:
        resp = await client.patch(
            "/api/v1/elders/eld_demo_01/profile",
            json={
                "chronic_conditions": ["骨质疏松", "房颤"],
                "mobility_aid": "四脚拐杖",
                "fall_history_90d": 2,
                "home_hazards": ["浴室地面湿滑"],
                "care_notes": "服用抗凝药物，跌倒后警惕颅内出血",
                "emergency_contact_hint": "女儿 15 分钟可达",
            },
            headers=headers,
        )
        assert resp.status_code == 200, resp.text
        assert resp.json()["mobility_aid"] == "四脚拐杖"

        # 隐私词拦截（局域网图像 URL / 手机号 / 身份证号）
        for note_text in (
            "照片见 http://192.168.4.2/pic",
            "紧急联系电话 13800138000",
            "身份证号 510104194801011234",
        ):
            bad = await client.patch(
                "/api/v1/elders/eld_demo_01/profile",
                json={"chronic_conditions": [], "care_notes": note_text},
                headers=headers,
            )
            assert bad.status_code == 422, note_text
            assert bad.json()["code"] == "PRIVACY_VIOLATION"

    # 家属端可读绑定老人画像，但隐藏照护内部备注且禁止修改
    async with logged_in(client, "family_demo") as fheaders:
        detail = await client.get("/api/v1/elders/eld_demo_01", headers=fheaders)
        assert detail.status_code == 200
        profile = detail.json()["health_profile"]
        assert "骨质疏松" in profile["chronic_conditions"]
        assert profile["care_notes"] == ""

        forbidden = await client.patch(
            "/api/v1/elders/eld_demo_01/profile",
            json={"chronic_conditions": ["高血压"]},
            headers=fheaders,
        )
        assert forbidden.status_code == 403


async def test_rag_local_bm25_and_hybrid_embedding_rrf(client, monkeypatch, tmp_path):
    monkeypatch.setattr(rag, "_CACHE_DIR", tmp_path)
    # 默认未配置 Embedding：走 local_bm25
    cards, mode = await rag.retrieve_knowledge(
        "骨质疏松独居老人跌倒持续静止且出现二次磕碰",
        tags=["骨质疏松", "二次磕碰", "no_getup"],
        top_k=4,
    )
    assert mode == "local_bm25"
    assert len(cards) == 4
    kb_ids = {c["kb_id"] for c in cards}
    assert "kb_emg_01" in kb_ids or "kb_emg_02" in kb_ids

    # 配置 Embedding：走 hybrid_embedding 融合检索
    all_cards = rag.list_all_cards()
    monkeypatch.setenv("LLM_EMBEDDING_MODEL", "text-embedding-v3")
    from app.core.config import get_settings
    get_settings.cache_clear()
    rag._EMBED_CACHE.clear()

    async def fake_embed(texts: list[str]) -> list[list[float]]:
        if len(texts) == len(all_cards):
            # 给 kb_emg_02 最高向量相似度权重，其余正交
            return [
                [1.0, 0.0] if c["kb_id"] == "kb_emg_02" else [0.0, 1.0]
                for c in all_cards
            ]
        return [[1.0, 0.0]]

    monkeypatch.setattr("app.ai.llm_client.embed_texts", fake_embed)
    cards_hybrid, mode_hybrid = await rag.retrieve_knowledge("头部回弹抗凝", top_k=3)
    assert mode_hybrid == "hybrid_embedding"
    assert cards_hybrid[0]["kb_id"] == "kb_emg_02"

    # 知识条目详情接口
    async with logged_in(client, "caregiver_demo") as headers:
        kb_resp = await client.get("/api/v1/knowledge/kb_emg_01", headers=headers)
        assert kb_resp.status_code == 200
        assert "骨质疏松" in kb_resp.json()["title"]
        missing = await client.get("/api/v1/knowledge/kb_not_exist", headers=headers)
        assert missing.status_code == 404

    get_settings.cache_clear()
