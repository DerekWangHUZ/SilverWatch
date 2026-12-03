# SilverWatch Backend（云后端）

端边云协同居家养老跌倒监护 AI 平台的云端中枢：**Ingest 接入管线 + 双轨工单引擎 + 大模型事件解读 + WebSocket 实时推送 + 演示重放控制**。

> 技术栈：Python 3.11+ / FastAPI / SQLAlchemy 2.0 (async) / Redis / OpenAI Compatible API。
> **平台无关设计**：数据库、缓存、大模型、部署目标全部由 `.env` 连接串决定，代码零改动。

## 快速开始（本地零外部依赖）

```powershell
# Windows PowerShell（在 backend/ 目录下）
.\scripts\dev.ps1
```

```bash
# Linux / macOS（在 backend/ 目录下）
./scripts/dev.sh
```

默认配置使用 **SQLite + fakeredis**，无需安装 MySQL/Redis 即可完整跑通演示剧本：

- API 服务：http://127.0.0.1:8000 （交互式文档 `/docs`）
- 种子账号：`caregiver_demo` / `family_demo` / `family_demo2` / `demo`，密码均为 `demo1234`
- 演示设备：`bs-replay01`（Device Token：`dev-token-bs-replay01`）

## 环境变量

复制 `.env.example` 为 `.env` 按需修改。关键项：

| 变量 | 说明 |
|---|---|
| `DATABASE_URL` | SQLAlchemy 连接串。默认 `sqlite+aiosqlite:///./silverwatch.db`；生产如 `mysql+aiomysql://user:pass@host:3306/silverwatch?charset=utf8mb4` |
| `REDIS_URL` | 默认 `fakeredis://`（进程内模拟）；生产如 `redis://host:6379/0` |
| `LLM_BASE_URL` / `LLM_API_KEY` / `LLM_MODEL` | 任意 **OpenAI Compatible API** 端点（华为云 MaaS / DeepSeek 官方 / 本地 vLLM 等）。留空时解读自动走规则模板 Fallback，链路不受影响 |
| `LLM_TIMEOUT_S` | 解读超时降级阈值（默认 4s，超时自动 Fallback ≤500ms） |
| `JWT_SECRET` | 生产环境必须修改 |
| `WS_TICKET_TTL_S` | WS 握手一次性票据有效期（秒），默认 60；`POST /ws/ticket` 以 JWT 换发，用后即焚 |
| `PUBLIC_BASE_URL` | 演示重放器回调本服务的地址（反代/容器部署时改为对外地址） |
| `DEMO_DEVICE_TOKEN` | 演示设备 Device Token（种子写入 devices 表） |

## 测试

```bash
python -m pip install -e ".[dev]"
python -m pytest tests
```

42 个测试覆盖：Ingest 幂等去重与隐私白名单、双轨工单状态机、`Idempotency-Key` 幂等流转、
family 数据隔离（REST 与 WS 双侧，含设备接口归属校验与 WS 主题强制授权）、
clip int16→物理量换算、访问日志凭据脱敏、AI 解读（mock 正常 / 超时 / 未配置三分支）、
WebSocket 票据鉴权与订阅扇出（真实 uvicorn 服务器）、演示重放端到端（含断网补传）。

## 数据库迁移

```bash
# 生产首次部署（或任何环境）
alembic upgrade head

# 修改模型后生成新迁移
alembic revision --autogenerate -m "your message"
```

dev/test 环境启动时自动建表（checkfirst），无需手动迁移。

## 契约导出

```bash
python scripts/export_contracts.py   # 生成 docs/contracts/openapi.yaml（前后端唯一真值）
```

`docs/contracts/` 下另有 `edge-cloud.schema.json`（L2 Ingest 四类消息）、
`ws-messages.schema.json`（WS 上下行消息）与 `fixtures/`（三方联调样例）。

## 目录结构

```text
app/
├── main.py          # FastAPI 入口 + lifespan（WS 扇出 / AI Worker 后台任务）
├── core/            # 配置(pydantic-settings)、JWT、problem+json、Redis 封装、时间工具
├── db/              # 异步引擎/会话（连接串即抽象）
├── models/          # SQLAlchemy 模型（11 张表，含 P1 周报留位）
├── schemas/         # Pydantic 契约模型（全部 extra="forbid" = 隐私白名单硬约束）
├── services/        # Ingest 管线、双轨状态机、clip 换算、timeline、WS 扇出、隐私扫描
├── ai/              # OpenAI Compatible 客户端、Prompt 版本管理、解读流水线、规则 Fallback
├── worker/          # sw:events 队列消费循环
└── api/             # REST / WS 路由（ingest/auth/elders/devices/incidents/notifications/demo/ws）
replay/              # 演示重放（device-bridge CSV 引擎薄封装：场景注册表 + 节流透传）
scripts/             # dev 一键脚本 / init_db / export_contracts
alembic/             # 迁移
tests/               # pytest 测试套件
```

## 核心设计要点

- **幂等去重**：`event_id` 全局唯一键，At-least-once + 服务端去重 = 等效 Exactly-once；
- **双轨工单**：`edge_status` 仅由边缘事件驱动、`care_status` 仅由人工动作驱动，`alarm.cleared` 不自动关单；
- **隐私最小化**：Pydantic `extra="forbid"` 全层级 + 值级黑名单扫描（图像/Base64/局域网地址/SSID）双保险；
- **AI 降级**：大模型超时/异常/未配置时确定性规则模板 Fallback（≤500ms），告警与详情页永不卡死；
- **厂商无关**：LLM 只依赖 OpenAI Compatible API 三要素（base_url/api_key/model），换厂商只改 env。
