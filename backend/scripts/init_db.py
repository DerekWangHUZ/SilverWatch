"""初始化数据库：建表 + 种子数据（演示老人/设备/三角色账号）。

用法：python scripts/init_db.py
- dev 环境（默认）启动时也会自动建表；本脚本额外写入种子数据；
- 生产首次部署：先 alembic upgrade head（或本脚本建表），再执行种子。
"""
import asyncio
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import select

from app.core.config import get_settings
from app.core.security import device_token_hash, hash_password
from app.db.base import get_engine, init_engine, session_scope
from app.models.entities import Base, Device, Elder, User

_LIVE_DEVICE_ID_PATTERN = r"^bs-[0-9a-f]{6}$"


async def main() -> None:
    s = get_settings()
    seed_demo = s.seed_demo if s.seed_demo is not None else (s.env.lower() != "prod")
    init_engine(s.database_url)
    async with get_engine().begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async with session_scope() as session:
        # 老人档案（先 flush：devices.elder_id 外键依赖）
        default_profiles = {
            "eld_demo_01": {
                "chronic_conditions": ["骨质疏松", "高血压"],
                "mobility_aid": "单手拐杖",
                "fall_history_90d": 1,
                "home_hazards": ["夜间走廊无感应灯", "卫生间无扶手"],
                "care_notes": "服用降压药，晨起及夜间起夜易头晕",
                "emergency_contact_hint": "子女同城约 20 分钟可达",
            },
            "eld_demo_02": {
                "chronic_conditions": ["体位性低血压", "轻度步态迟缓"],
                "mobility_aid": "无",
                "fall_history_90d": 0,
                "home_hazards": ["卧室门槛偏高", "浴室地面易湿滑"],
                "care_notes": "起身过快易眼前发黑",
                "emergency_contact_hint": "社区网格员 10 分钟内可上门",
            },
        }
        elders = {}
        if seed_demo:
            elders.update({
                "eld_demo_01": ("张奶奶（演示档案）", 78, "居家独居"),
                "eld_demo_02": ("李爷爷（演示档案）", 75, "居家独居"),
            })
        if s.live_device_id and s.live_device_token:
            elders["eld_live_01"] = ("真机联调档案", 78, "居家独居")
        for elder_id, (name, age, mode) in elders.items():
            exists = (await session.execute(
                select(Elder).where(Elder.elder_id == elder_id)
            )).scalar_one_or_none()
            if exists is None:
                session.add(Elder(
                    elder_id=elder_id,
                    display_name=name,
                    age=age,
                    living_mode=mode,
                    health_profile=default_profiles.get(elder_id, {}),
                ))
            elif not exists.health_profile and elder_id in default_profiles:
                exists.health_profile = default_profiles[elder_id]
        await session.flush()

        # 边缘设备（Device Token 只存哈希）
        devices = {}
        if seed_demo:
            devices.update({
                "bs-replay01": ("eld_demo_01", s.demo_device_token),
                "bs-a1b2c3": ("eld_demo_02", "dev-token-bs-a1b2c3"),
            })
        for device_id, (elder_id, token) in devices.items():
            exists = (await session.execute(
                select(Device).where(Device.device_id == device_id)
            )).scalar_one_or_none()
            if exists is None:
                session.add(Device(
                    device_id=device_id,
                    elder_id=elder_id,
                    token_hash=device_token_hash(token),
                    fw_version="sw-bs-1.0.0",
                ))

        # 真机基站（可选）：LIVE_DEVICE_ID / LIVE_DEVICE_TOKEN 环境变量非空时签发
        if s.live_device_id and s.live_device_token:
            if not re.match(_LIVE_DEVICE_ID_PATTERN, s.live_device_id):
                raise ValueError(
                    f"LIVE_DEVICE_ID 必须形如 bs-<MAC 后六位小写十六进制>: {s.live_device_id}"
                )
            live_device = (await session.execute(
                select(Device).where(Device.device_id == s.live_device_id)
            )).scalar_one_or_none()
            if live_device is None:
                session.add(Device(
                    device_id=s.live_device_id,
                    elder_id="eld_live_01",
                    token_hash=device_token_hash(s.live_device_token),
                    fw_version="sw-bs-1.0.0",
                ))
            else:
                live_device.elder_id = "eld_live_01"
                live_device.token_hash = device_token_hash(s.live_device_token)

        # 基础账号；演示角色仅在非生产环境播种
        users = [
            ("caregiver_demo", "caregiver", "值班照护员-李", []),
        ]
        if "eld_live_01" in elders:
            users.append(("family_live", "family", "家属-真机", ["eld_live_01"]))
        if seed_demo:
            users += [
                ("family_demo", "family", "家属-王", ["eld_demo_01"]),
                ("family_demo2", "family", "家属-赵", ["eld_demo_02"]),
                ("demo", "demo", "评委演示", []),
            ]
        for username, role, display, bound in users:
            exists = (await session.execute(
                select(User).where(User.username == username)
            )).scalar_one_or_none()
            if exists is None:
                session.add(User(
                    user_id=f"usr_{username}",
                    username=username,
                    password_hash=hash_password(s.seed_password),
                    role=role,
                    display_name=display,
                    bound_elder_ids=bound,
                ))

        await session.commit()
    print("数据库初始化完成：表结构 + 种子数据（"
          + " / ".join(username for username, *_ in users)
          + f"；密码均为 {s.seed_password}）")


if __name__ == "__main__":
    asyncio.run(main())
