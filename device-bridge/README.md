# SilverWatch device-bridge（成员 B · 端边桥）

独立 Python 包：P0 CSV 重放器（`source="replay"`）+ P1 真机上云桥（`source="live"`）共用同一套 L2 Ingest 报文引擎；断网补传由 SQLite Outbox 承载，与《接口协议规范》§1.6/§1.7 一致。

## 目录

```text
device-bridge/
├── device_bridge/          # 引擎与模块（详见 pyproject.toml [project.scripts]）
├── tests/                  # pytest 用例（29 项，含 backend 契约模型校验）
└── pyproject.toml
```

## 快速开始

```powershell
# 使用仓库内 backend venv（已含 httpx/jsonschema/pytest）
..\backend\.venv\Scripts\python.exe -m pytest tests -q

# 本地场景清单（默认指向固件离线测试数据）
..\backend\.venv\Scripts\python.exe -m device_bridge.cli scenarios

# 重放并直推云端 Ingest
..\backend\.venv\Scripts\python.exe -m device_bridge.cli replay ..\datasets\synthetic\fall_lying.csv `
  --url http://localhost:8000 --token <DEVICE_TOKEN> --device-id bs-replay01 --boot-id 42

# 断网补传演练（事件/clip 落盘，telemetry 永不入队）
..\backend\.venv\Scripts\python.exe -m device_bridge.cli replay ..\datasets\synthetic\fall_lying.csv `
  --url http://localhost:8000 --token <DEVICE_TOKEN> --simulate-outage --outbox-db outbox.db
```

## 模块速览

| 模块 | 职责 |
|---|---|
| `csv_loader` | SD 卡 10 列 CSV / 合成 `_g` CSV → `Frame` 归一化（容错坏行/回绕） |
| `fall_engine` | 三段式判定状态机（对齐 `fall_core.c`，仅 CSV 无 `State` 列时启用） |
| `events` | 状态沿扫描 → 七类事件 payload（与固件 EVT 字段一一对应） |
| `telemetry` | 10 Hz 保峰降采样（5 帧/桶，`acc_peak_g` / `gyro_peak_dps`） |
| `clip` | 冲击前 5 s ~ 确认后 10 s 的 15 s 片段（10 列 int16） |
| `envelope` / `time_anchor` | 统一信封与 `occurred_at` 北京时间锚定（+08:00） |
| `outbox` | SQLite Outbox：event(0) > clip(1) > status(2)；死信表；telemetry 永不入队 |
| `ingest_client` | `HttpSink`（Bearer + gzip）/ `RecordingSink`（测试） |
| `replay_engine` | 引擎主循环（支持 `simulate_outage`、`source` 枚举、`wall_start` 锚定） |
| `fixture_builder` | 由 CSV 生成 `docs/contracts/fixtures/` 契约样例 |

## 成员 A 接入清单（backend 薄封装指引）

`backend/replay/runner.py` 当前用 `replay/scenarios.py` 合成剧本；对接本引擎时：

1. 保留 `/api/v1/replay/start`、`/status`、`/scenarios` 的对外行为不变（`Scenario` 字典仍是唯一场景注册表）。
2. `replay/scenarios.py` 的 `generate_frames()` 产出改为调用 `device_bridge.replay_engine.ReplayEngine`。场景到 CSV 的映射（两边命名不完全一致，须按下表显式对应）：

   | backend `scenario_id` | `datasets/synthetic/` CSV | 说明 |
   |---|---|---|
   | `fall_lying` | `fall_lying.csv` | 同名 |
   | `fall_getup` | `fall_getup.csv` | 同名 |
   | `quick_sitdown` | `bump_walk_sit.csv` | 碰撞后继续走动再坐下，非跌倒退出 |
   | `outage_replay` | `fall_lying.csv` | 同一数据 + `simulate_outage=True` |
3. runner 侧不再自行拼装信封：直接消费 `ReplayEngine.run(sink, ...)` 的输出流（`HttpSink` 或自定义 sink 转 `POST /api/v1/ingest/*`）；`source` 固定 `"replay"`，`boot_id` 由 runner 分配并透传。
4. 断网补传语义由 Outbox 承担：`simulate_outage=True` 时 runner 只需把 `outbox_pending` 计数透出到 `/status`；补传批次的 `replayed_after_outage=true` 由引擎统一标注。
5. `backend/tests/test_replay_flow.py` 等既有断言不受影响：事件 `event_id`、`evt_seq`、`occurred_at`、telemetry `dt_ms`/points、clip 列名与行数均与当前契约一致。

### 字段对齐要点

- `peak_acc_g` 取 PENDING 窗口峰值（固件 `cloud_uplink.c` 与本引擎同口径）。
- `confirm_latency_ms = confirm_ts_ms - impact_ts_ms`；`still_duration_ms` 同值。
- 事件序号：`evt_seq` 从 1 连续编号；`event_id = "{device_id}:{boot_id}:{evt_seq}"`。
- 时间锚定：`occurred_at = 桥心跳墙钟 - (hb_uptime_ms - device_ts_ms)`，时区固定 `+08:00`；`time_quality` 重放为 `estimated`、SD 补录为 `unknown`。
