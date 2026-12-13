"""AI 照护副驾驶（Care Copilot）多轮问答、草稿生成与权限隔离测试。"""
import json

from tests.conftest import logged_in


async def test_copilot_chat_draft_and_isolation(client, monkeypatch):
    # 1. Fallback 路径：多轮问答 + 历史查询 + 草稿生成
    async with logged_in(client, "caregiver_demo") as headers:
        chat_resp = await client.post(
            "/api/v1/elders/eld_demo_01/copilot/chat",
            json={"question": "结合慢病史，如果发生跌倒现场搬动需要注意什么？"},
            headers=headers,
        )
        assert chat_resp.status_code == 200, chat_resp.text
        chat = chat_resp.json()
        assert "骨质疏松" in chat["answer"]
        assert chat["evidence_points"]
        assert chat["knowledge_citations"]

        hist_resp = await client.get(
            "/api/v1/elders/eld_demo_01/copilot/history",
            headers=headers,
        )
        assert hist_resp.status_code == 200
        items = hist_resp.json()["items"]
        assert len(items) == 2
        assert items[0]["role"] == "user"
        assert items[1]["role"] == "assistant"

        draft_resp = await client.post(
            "/api/v1/elders/eld_demo_01/copilot/draft",
            json={"draft_type": "shift_handover"},
            headers=headers,
        )
        assert draft_resp.status_code == 200
        assert "张奶奶" in draft_resp.json()["title"]
        assert draft_resp.json()["checklist"]

        # 隐私词拦截（局域网链接与手机号）
        for bad_q in (
            "请查看 http://192.168.4.2/pic 上的照片",
            "请拨打 13912345678 联系家属",
        ):
            bad_chat = await client.post(
                "/api/v1/elders/eld_demo_01/copilot/chat",
                json={"question": bad_q},
                headers=headers,
            )
            assert bad_chat.status_code == 422
            assert bad_chat.json()["code"] == "PRIVACY_VIOLATION"

        # 传入不存在/不属于该老人的 incident_id 查询历史返回 404
        bad_hist = await client.get(
            "/api/v1/elders/eld_demo_01/copilot/history?incident_id=inc_not_belong",
            headers=headers,
        )
        assert bad_hist.status_code == 404

    # 2. 家属端权限隔离与草稿限制
    async with logged_in(client, "family_demo") as fheaders:
        own_chat = await client.post(
            "/api/v1/elders/eld_demo_01/copilot/chat",
            json={"question": "近期夜间活动有变化吗？"},
            headers=fheaders,
        )
        assert own_chat.status_code == 200

        other_chat = await client.post(
            "/api/v1/elders/eld_demo_02/copilot/chat",
            json={"question": "李爷爷最近怎么样？"},
            headers=fheaders,
        )
        assert other_chat.status_code == 403

        forb_draft = await client.post(
            "/api/v1/elders/eld_demo_01/copilot/draft",
            json={"draft_type": "care_note"},
            headers=fheaders,
        )
        assert forb_draft.status_code == 403

        ok_checklist = await client.post(
            "/api/v1/elders/eld_demo_01/copilot/draft",
            json={"draft_type": "family_checklist"},
            headers=fheaders,
        )
        assert ok_checklist.status_code == 200

    # 3. Mock LLM 正常路径
    async def fake_chat_messages(messages, **kwargs):
        return json.dumps({
            "answer": "根据 10 Hz 基线与骨质疏松档案，建议优先电话核实意识后再决定是否安排上门。",
            "evidence_points": ["慢病：骨质疏松、高血压"],
            "suggested_followups": ["需要生成回访提纲吗？"],
            "cited_kb_ids": [],
        }, ensure_ascii=False)

    monkeypatch.setattr("app.ai.llm_client.chat_messages", fake_chat_messages)
    async with logged_in(client, "caregiver_demo") as headers:
        llm_resp = await client.post(
            "/api/v1/elders/eld_demo_01/copilot/chat",
            json={"question": "当前首要处理动作是什么？"},
            headers=headers,
        )
        assert llm_resp.status_code == 200
        assert llm_resp.json()["model_meta"]["is_fallback"] is False
        assert llm_resp.json()["model_meta"]["route_tier"] == "reasoning"
