# 成员 A · 云后端开发实践留痕

> 模块：`backend/`（云后端 API + AI 服务 + 部署脚本）
> 本文档为码道 CodeArts 全流程留痕的成员 A 部分，记录关键决策、排障轮次与**实测**指标（红线 3：所有数字源自真实测试记录）。

## 一、需求输入与方案确认

- 输入原文：《团队分工与协作方案》§二·成员 A（5 项核心任务 + DoD）、《接口协议规范》v0.1-draft 全文。
- 方案要点（经负责人两轮修订确认）：
  1. **厂商无关**：大模型只依赖 OpenAI Compatible API（`LLM_BASE_URL`/`LLM_API_KEY`/`LLM_MODEL` 全 env 注入），华为云 MaaS 仅作为推荐配置示例；
  2. **部署不定死**：本地 / 自有服务器 / 任意云 VM 同一流程；**不使用 Docker**；
  3. 参考项目调研：[fastapi/full-stack-fastapi-template](https://github.com/fastapi/full-stack-fastapi-template)（工程骨架/JWT/测试体系）、[华为云 MaaS GLM-5.3 调用文档](https://support.huaweicloud.com/bestpractice-maas/bestpractice_maas_0013_03.html)（确认 OpenAI 兼容端点形态）。

## 二、实现摘要

- 技术栈：Python 3.11+ / FastAPI / SQLAlchemy 2.0 async / redis-py asyncio / PyJWT / openai SDK / Alembic；
- 11 张表（含 P1 周报留位）；四类 Ingest 端点 + Device Token；双轨工单状态机；
- AI 解读 Worker（Redis List `sw:events`）+ 4s 超时规则模板 Fallback；
- WS 网关（Redis Pub/Sub `sw:push` 按主题扇出，family 强制隔离）；
- 演示重放器（内置 4 个合成剧本，经标准 Ingest API 推流，成员 B 交付 CSV 引擎后替换为薄封装）；
- 契约产物：`docs/contracts/openapi.yaml`（自动导出）、`edge-cloud.schema.json`、`ws-messages.schema.json`、`fixtures/` 5 个样例。

## 三、排障与修复轮次（关键记录）

| # | 问题 | 根因 | 修复 |
|---|---|---|---|
| 1 | Python 3.15 无 pyyaml/watchfiles wheel，本机无 MSVC | `uvicorn[standard]` 捆绑 pyyaml | 改为 `uvicorn` + `websockets` 显式依赖；契约导出改用内置轻量 YAML 序列化器 |
| 2 | 测试偶发超时/通知丢失/整套挂死 | 内存 SQLite StaticPool 单连接上 Worker 与请求事务交错 | 测试改用临时文件 SQLite + WAL + busy_timeout（生产 MySQL 不受影响） |
| 3 | seed 阶段 FOREIGN KEY 约束失败 | 无 relationship 声明时 SQLAlchemy 按表名序插入（devices 先于 elders），此前 SQLite 默认不启用 FK 掩盖了问题 | seed 先 flush 老人再插设备；文件 SQLite 显式 `PRAGMA foreign_keys=ON` |
| 4 | WS 订阅报 "SubscribeMessage is not fully defined" | `schemas/ws.py` 漏 `Literal` 导入 | 补导入 |
| 5 | 演示重放 `UnsupportedProtocol` | `"asgi://".rstrip("/")` 削掉协议头 | 判断改在 rstrip 之前 |
| 6 | AI 任务偶发"指向不存在的工单" | `fall.confirmed` 的 AI 任务在事务 commit 前 rpush，Worker 抢先消费 | 所有 Redis 副作用（任务投递+WS 推送）延迟到 commit 之后统一执行 |
| 7 | 时延指标为负/虚高 | ① occurred_at 未按倍速折算；② 事件在遥测全部发完后才发；③ 遥测批粒度错（每 100ms 一批而非 500ms），重放比真实慢 5 倍 | ① `occ_ms` 按速度折算；② 事件按剧本时间与遥测交错发送；③ 修正为 5 帧→1 点、5 点→1 批 |

## 四、验证结果（实测记录）

### 自动化测试

- `pytest tests`：**28 passed, 0 failed**（43.9s，Windows 本机，Python 3.15.2）
- 覆盖：Ingest 幂等/白名单/隐私值扫描、双轨状态机、Idempotency-Key、family 隔离、clip 换算、AI 三分支（mock 正常/超时/未配置）、WS（真实 uvicorn + websockets 客户端）、演示端到端（含断网补传）。

### 端到端冒烟（真实 uvicorn 服务器，本地 SQLite + fakeredis，speed=1.0）

- 场景：`fall_lying`（真实跌倒后躺平未起）；
- 工单：`care_status=open, edge_status=alarming, peak_acc_g=3.42g, has_clip=true`；
- AI 解读：`status=fallback, severity=critical`（未配置 LLM，走规则模板）；
- **全链路实测耗时**（timeline 接口返回，2026-11-19 本机实测）：
  - `edge_confirm_latency_ms = 1517`（边缘确认窗，与校内赛实测口径一致）
  - `edge_to_cloud_ingest_ms = 34`
  - `ingest_to_ai_ready_ms = 28`（DoD：Fallback ≤ 500ms ✓）
  - `confirm_to_family_notified_ms = 65`（DoD：≤ 10s ✓）
- clip：826 样本 @ 50Hz（冲击前 5s ~ 确认后 10s），int16→物理量换算经单测验证（2048 LSB/g、16.384 LSB/(°/s)）。

### 迁移验证

- `alembic upgrade head` 对全新库建表 12 张（11 业务表 + alembic_version）。

## 五、待办与移交

- [ ] 成员 B 交付 `replay_injector` 后：`replay/` 替换为对其薄封装，`fixtures/` 替换为真实脱敏样例；
- [ ] 配置真实 OpenAI Compatible 端点后复测 `ingest_to_ai_ready_ms`（目标 ≤ 5s）；
- [ ] P1：健康周报生成逻辑（`reports` 表已留位）；
- [ ] 部署期：按 `deploy/README.md` 在选定目标环境复现并记录云端实测数字。
