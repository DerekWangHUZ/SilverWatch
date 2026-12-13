"""10 Hz 跌倒前兆预警引擎与闭环处置测试。"""
from datetime import datetime, timedelta

from app.core.timeutil import TZ_CN
from app.db.base import session_scope
from app.models.entities import TelemetryPoint
from tests.conftest import logged_in


async def test_precursor_seed_evaluate_ack_and_isolation(client):
    # 1. 默认无前兆数据时，返回 low
    async with logged_in(client, "caregiver_demo") as headers:
        empty_risk = await client.get("/api/v1/elders/eld_demo_02/risk", headers=headers)
        assert empty_risk.status_code == 200
        assert empty_risk.json()["risk_level"] == "low"
        assert empty_risk.json()["risk_score"] == 0

        # 2. 注入演示前兆数据（夜间异常 + 活动骤降 + 险情上升 + 步态晃动）
        seeded = await client.post("/api/v1/demo/precursor-seed?elder_id=eld_demo_01", headers=headers)
        assert seeded.status_code == 200, seeded.text
        body = seeded.json()
        assert body["telemetry_points_added"] > 50
        assert body["near_miss_events_added"] == 2
        alert = body["alert"]
        assert alert["risk_score"] >= 60
        assert alert["risk_level"] == "high"
        codes = {s["code"] for s in alert["signals"]}
        assert "nocturnal_activity_anomaly" in codes
        assert "activity_drop" in codes
        assert "near_miss_surge" in codes

        # 3. 列表查询与确认闭环
        alerts_resp = await client.get("/api/v1/risk-alerts?status=active", headers=headers)
        assert alerts_resp.status_code == 200
        assert any(a["alert_id"] == alert["alert_id"] for a in alerts_resp.json()["items"])

        ack_resp = await client.post(
            f"/api/v1/risk-alerts/{alert['alert_id']}/ack",
            json={"action": "acknowledge", "note": "已致电提醒安装走廊感应灯"},
            headers=headers,
        )
        assert ack_resp.status_code == 200
        assert ack_resp.json()["status"] == "acknowledged"
        assert ack_resp.json()["ack_note"] == "已致电提醒安装走廊感应灯"

    # 4. 跨家庭权限隔离：family_demo 只能看 eld_demo_01，看 eld_demo_02 应 403，且不可 ack
    async with logged_in(client, "family_demo") as fheaders:
        own_risk = await client.get("/api/v1/elders/eld_demo_01/risk", headers=fheaders)
        assert own_risk.status_code == 200
        assert own_risk.json()["ack_note"] == ""  # 隐藏照护内部备注

        other_risk = await client.get("/api/v1/elders/eld_demo_02/risk", headers=fheaders)
        assert other_risk.status_code == 403

        forb_ack = await client.post(
            f"/api/v1/risk-alerts/{alert['alert_id']}/ack",
            json={"action": "acknowledge", "note": "越权测试"},
            headers=fheaders,
        )
        assert forb_ack.status_code == 403


async def test_normal_baseline_no_false_positive(client):
    """正常平稳的 7 天 10 Hz 遥测不应误报前兆预警。"""
    now_cn = datetime.now(tz=TZ_CN).replace(tzinfo=None)
    async with session_scope() as session:
        for day in range(6, -1, -1):
            base = (now_cn - timedelta(days=day)).replace(hour=10, minute=0, second=0, microsecond=0)
            for i in range(24):
                ts = base + timedelta(seconds=i * 30)
                session.add(TelemetryPoint(
                    device_id="bs-a1b2c3",
                    ts=ts,
                    ts_iso=ts.replace(tzinfo=TZ_CN).isoformat(timespec="milliseconds"),
                    acc_g=[0.05, 0.1, 1.0],
                    acc_peak_g=1.15,
                    gyro_peak_dps=30.0,
                    csi_var=20,
                    state=1 if i < 12 else 0,
                ))
        await session.commit()

    async with logged_in(client, "caregiver_demo") as headers:
        resp = await client.post("/api/v1/elders/eld_demo_02/risk/evaluate", headers=headers)
        assert resp.status_code == 200
        data = resp.json()
        assert data["risk_level"] == "low"
        assert data["signals"] == []
