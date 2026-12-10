"""设备帧计数可为空，且同一老人存在多条设备记录时查询不 panic。"""
from sqlalchemy import select, update

from app.core.security import device_token_hash
from app.db.base import session_scope
from app.models.entities import Device, Elder
from tests.conftest import logged_in


async def test_devices_accept_null_frame_counters(client):
    async with session_scope() as session:
        session.add(Elder(
            elder_id="eld_live_01",
            display_name="真机联调档案",
            age=78,
            living_mode="居家独居",
        ))
        await session.flush()
        session.add(Device(
            device_id="bs-27bd59",
            elder_id="eld_live_01",
            token_hash=device_token_hash("test-token-bs-27bd59"),
        ))
        await session.flush()
        await session.execute(
            update(Device)
            .where(Device.device_id == "bs-27bd59")
            .values(frames_ok=None, frames_bad=None)
        )
        await session.commit()

    async with logged_in(client, "caregiver_demo") as headers:
        resp = await client.get("/api/v1/devices", headers=headers)
        assert resp.status_code == 200, resp.text
        live = next(item for item in resp.json()["items"]
                    if item["device_id"] == "bs-27bd59")
        assert live["frames_ok"] is None
        assert live["frames_bad"] is None


async def test_elder_endpoints_survive_legacy_duplicate_device_binding(client):
    async with session_scope() as session:
        session.add(Device(
            device_id="bs-legacy01",
            elder_id="eld_demo_01",
            token_hash=device_token_hash("legacy-token"),
            frames_ok=0,
            frames_bad=0,
        ))
        await session.commit()
        devices = (await session.execute(
            select(Device).where(Device.elder_id == "eld_demo_01")
        )).scalars().all()
        assert len(devices) == 2

    async with logged_in(client, "caregiver_demo") as headers:
        assert (await client.get(
            "/api/v1/elders/eld_demo_01", headers=headers
        )).status_code == 200
        assert (await client.get(
            "/api/v1/elders/eld_demo_01/telemetry", headers=headers
        )).status_code == 200
