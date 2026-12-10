"""遥测查询的 from/to 过滤按 UTC+8 本地墙钟比较。"""
from datetime import datetime, timedelta

from app.core.timeutil import TZ_CN
from app.db.base import session_scope
from app.models.entities import TelemetryPoint
from tests.conftest import logged_in


async def _seed_points() -> datetime:
    base = datetime.now(TZ_CN).replace(microsecond=0)
    async with session_scope() as session:
        for offset in (10, 5, 0):
            ts = base - timedelta(minutes=offset)
            session.add(TelemetryPoint(
                device_id="bs-a1b2c3",
                ts=ts.replace(tzinfo=None),
                ts_iso=ts.isoformat(timespec="milliseconds"),
                acc_g=[0.0, 0.0, 1.0],
                acc_peak_g=1.0,
                gyro_peak_dps=0.0,
                csi_var=0,
                state=0,
            ))
        await session.commit()
    return base


async def test_telemetry_from_filter_uses_local_wall_time(client):
    base = await _seed_points()
    async with logged_in(client, "caregiver_demo") as headers:
        resp = await client.get(
            "/api/v1/elders/eld_demo_02/telemetry",
            params={"from": (base - timedelta(minutes=7)).isoformat()},
            headers=headers,
        )
    assert resp.status_code == 200, resp.text
    assert len(resp.json()["items"]) == 2


async def test_telemetry_to_filter_uses_local_wall_time(client):
    base = await _seed_points()
    async with logged_in(client, "caregiver_demo") as headers:
        resp = await client.get(
            "/api/v1/elders/eld_demo_02/telemetry",
            params={"to": (base - timedelta(minutes=7)).isoformat()},
            headers=headers,
        )
    assert resp.status_code == 200, resp.text
    assert len(resp.json()["items"]) == 1
