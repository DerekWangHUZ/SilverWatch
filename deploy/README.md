# SilverWatch 部署指南（平台无关）

> **原则**：部署产物与流程完全平台无关——任何能运行 Python 3.11+ 并可访问 MySQL 与 Redis 的环境
> （本地 Windows / 自有 Linux 服务器 / 任意云 VM / 华为云 ECS 等）均按同一流程复现。
> 换数据库、缓存、大模型厂商只改 `.env` 连接串，代码零改动。**不使用 Docker。**

## 一、环境要求

| 组件 | 要求 |
|---|---|
| Python | 3.11+（开发验证环境：3.15.2） |
| MySQL | 8.0+（生产推荐；本地开发可用内置 SQLite 免安装） |
| Redis | 5.0+（生产推荐；本地开发可用内置 fakeredis 免安装） |
| 大模型 | 任意 OpenAI Compatible API 端点（可选；未配置时自动走规则模板 Fallback） |

## 二、通用部署流程（任何目标平台）

```bash
cd backend

# 1. 虚拟环境与依赖
python3 -m venv .venv
./.venv/bin/python -m pip install -e .
./.venv/bin/python -m pip install -e ../device-bridge

# 2. 配置
cp .env.example .env
#    编辑 .env：DATABASE_URL / REDIS_URL / JWT_SECRET / LLM_* / PUBLIC_BASE_URL

# 3. 数据库迁移 + 种子数据
./.venv/bin/python -m alembic upgrade head
./.venv/bin/python scripts/init_db.py

# 4. 启动（生产建议 systemd 托管，见下）
./.venv/bin/python -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 1
```

> 注意：`--workers` 建议保持 1。WS 扇出（Redis Pub/Sub）与 AI Worker 为进程内后台任务，
> 多 worker 部署需将 Pub/Sub 消费与队列消费独立成进程（演进项，本期单进程足够支撑演示负载）。

## 三、生产配置要点（.env）

```ini
ENV=prod
DATABASE_URL=mysql+aiomysql://silverwatch:<口令>@<主机>:3306/silverwatch?charset=utf8mb4
REDIS_URL=redis://<主机>:6379/0
JWT_SECRET=<32 字节以上随机串>
LLM_BASE_URL=<任意 OpenAI 兼容端点>
LLM_API_KEY=<端点 API Key>
LLM_MODEL=<模型名>
PUBLIC_BASE_URL=https://<对外域名>
```

大模型端点示例（均为 OpenAI 兼容，改 env 即切换，代码不变）：

- 华为云 MaaS：`LLM_BASE_URL=https://api.modelarts-maas.com/openai/v1`，`LLM_MODEL=glm-5.3`（或 `deepseek-v4.1-flash` 等）
- DeepSeek 官方：`LLM_BASE_URL=https://api.deepseek.com/v1`
- 本地自托管：`LLM_BASE_URL=http://<vLLM/Ollama 主机>:8000/v1`

## 四、进程托管（Linux：systemd）

`/etc/systemd/system/silverwatch.service`：

```ini
[Unit]
Description=SilverWatch Backend
After=network.target mysql.service redis.service

[Service]
WorkingDirectory=/opt/silverwatch/backend
EnvironmentFile=/opt/silverwatch/backend/.env
ExecStart=/opt/silverwatch/backend/.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
Restart=always
RestartSec=3
User=silverwatch

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl enable --now silverwatch
```

## 五、HTTPS 反向代理

任选 Nginx 或 Caddy。Caddy 最简（自动签发证书）：

```
silverwatch.example.com {
    reverse_proxy 127.0.0.1:8000
}
```

Nginx 关键配置（WebSocket 升级头必须保留；访问日志只记路径不记查询串，
避免 WS 握手 URL 中的 ticket 凭据落盘）：

```nginx
log_format  main  '$remote_addr - $remote_user [$time_local] '
                  '"$request_method $uri $server_protocol" $status '
                  '$body_bytes_sent "$http_referer" "$http_user_agent"';

server {
    access_log /var/log/nginx/silverwatch.access.log main;

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";
        proxy_set_header Host $host;
        proxy_read_timeout 3600s;   # WS 长连接
    }
}
```

Caddy 默认访问日志不含查询串；如自定义日志格式，同样只使用 `{http.request.uri_path}`
而非完整 URI。后端应用层访问日志已内置 `token=` / `ticket=` 参数值脱敏过滤器。

## 六、目标平台差异说明

| 目标 | 差异 |
|---|---|
| **本地 Windows** | `.\scripts\dev.ps1` 一键起（默认 SQLite + fakeredis，零外部依赖） |
| **自有 Linux 服务器** | 按第二节流程 + systemd + 反代 |
| **任意云 VM（含华为云 ECS）** | 同自有服务器；额外在安全组放行 80/443；数据库/缓存可用同 VPC 内托管实例（如 RDS for MySQL、DCS Redis），只改连接串 |
| **Cloudflare Worker** | **受限备选（演进项，非本期承诺）**：长驻 WS 连接、Redis Pub/Sub 与有状态 AI Worker 需改用 Durable Objects / Queues 适配，本期架构不直接支持 |

## 七、验证清单（部署后冒烟）

1. `GET /healthz` → `{"status": "ok"}`
2. `POST /api/v1/auth/login`（caregiver_demo）→ 获取 JWT
3. `GET /api/v1/demo/scenarios` → 4 个内置场景
4. `POST /api/v1/demo/runs`（`fall_lying`）→ 轮询 `GET /api/v1/incidents` 出现 `care_status=open, edge_status=alarming` 工单
5. `GET /api/v1/incidents/{id}/interpretation` → `status=ready`（配置了 LLM）或 `fallback`（未配置）
6. `GET /api/v1/incidents/{id}/clip` → 50Hz 物理量列式数据
7. WS 连接：先 `POST /api/v1/ws/ticket`（带 JWT Bearer 头）换发一次性票据，
   再连 `wss://<域名>/api/v1/ws?ticket=<票据>` 订阅 `incidents`，重放时收到 `incident.created`

## 八、回滚

- 代码：git revert 后按第二节重启；
- 数据库：`alembic downgrade -1`（迁移均提供 downgrade）。
