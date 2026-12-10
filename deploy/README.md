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
3. `GET /api/v1/elders` → 返回已绑定档案；生产环境只应出现真机档案
4. `GET /api/v1/devices` → 真机设备 `online=true`，`frames_ok` 持续增长
5. `GET /api/v1/elders/{elder_id}/report?period=last_7d` → `status=ready`（LLM 可用）或 `fallback`，字段完整
6. `GET /api/v1/incidents` → 工单列表；对带 clip 的工单再查 `/interpretation` 与 `/clip`
7. WS 连接：先 `POST /api/v1/ws/ticket`（带 JWT Bearer 头）换发一次性票据，
   再连 `wss://<域名>/api/v1/ws?ticket=<票据>` 订阅 `incidents`，重放时收到 `incident.created`

> `/api/v1/demo/*` 场景仅在非 `prod` 的种子环境可用；生产部署不播种演示老人、设备与账号。

## 八、回滚

- 代码：git revert 后按第二节重启；
- 数据库：`alembic downgrade -1`（迁移均提供 downgrade）。

## 九、已部署实例（2026-12-10）

### 9.1 访问入口与主机

| 项 | 值 |
|---|---|
| Web / API（主） | `https://sw.113527.xyz/` |
| 主机 | `<deploy-user>@<host>`（Debian 13，1 vCPU / 2GB） |
| 代码目录 | `/opt/silverwatch` |
| 运行账号 | `silverwatch`（系统账号，无登录 shell） |
| 数据库 | SQLite `/opt/silverwatch/backend/silverwatch.db` |
| 缓存 / 队列 | 本机 Redis `127.0.0.1:6379` |
| 后端监听 | `127.0.0.1:8000`（仅回环） |
| 反向代理 | Nginx `0.0.0.0:80/443`，静态站 + `/api` 代理（含 WS upgrade） |
| 回源限制 | UFW 仅放行 Cloudflare IPv4/IPv6 段访问 80/443；IP 直连超时 |

> 正式链路为 `穿戴端 → 基站 → Cloudflare → Nginx → 后端`，电脑不参与。
> 校园网会重置 `*.ccwu.cc` 的 TLS SNI，因此真机入口使用 `sw.113527.xyz`；
> 旧域名已从 Nginx 与证书中移除，仅保留 `sw.113527.xyz` 一个入口。

### 9.2 进程与配置

- `silverwatch.service`：见 `deploy/systemd/silverwatch.service`，`Restart=always`，单 worker。
- Nginx 站点：见 `deploy/nginx/silverwatch.conf`；访问日志只记录路径，不记录查询串。
- 环境变量：`/opt/silverwatch/backend/.env`（`600 silverwatch:silverwatch`），包含新生成的 `JWT_SECRET`、真实 Redis、真机设备 `bs-27bd59` 凭据。
- Web 静态产物：本地 `npm run build` 后上传至 `/opt/silverwatch/web/dist`；同源 `/api`，无需 CORS。

### 9.3 部署后冒烟结果

1. `GET /healthz` → `{"status":"ok"}`。
2. `POST /api/v1/auth/login`（`caregiver_demo`）→ 获取 JWT。
3. `GET /api/v1/elders` → 仅 `eld_live_01`（真机联调档案），演示档案已清理。
4. `GET /api/v1/devices` → `bs-27bd59` 返回 `online=true`，`frames_ok` 持续增长、`frames_bad` 基本为 0。
5. `GET /api/v1/elders/eld_live_01/report?period=last_7d` → `status=ready`（Agnes `agnes-3.0-flash`），字段完整。
6. WebSocket：`POST /api/v1/ws/ticket` 后连接 `ws://<host>/api/v1/ws?ticket=...`，收到 `ws.subscribed`，设备与事件推送正常。
7. 浏览器公网访问：登录、监护总览、真机详情（实时运动/基站健康/周报/近期事件）渲染正常，WS 徽标为「实时已连接」，无页面错误。
8. 真机：`bs-27bd59` 直连 `https://sw.113527.xyz`，心跳 204、遥测 204、`device.boot` 200；`telemetry_points` 约 10 Hz 落库。

截图证据：`docs/live-elder-detail.png`、`docs/live-incident-ai.png`、`docs/live-family-home.png`。

### 9.4 更新发布流程

```bash
# 1) 本地构建 Web
cd web && npm run build

# 2) 上传代码与静态产物（示例，按实际归档名调整）
scp sw-deploy.tar.gz sw-web-dist.tar.gz <deploy-user>@<host>:/tmp/

# 3) 目标机解包并更新依赖
ssh <deploy-user>@<host>
sudo tar -xzf /tmp/sw-deploy.tar.gz -C /opt/silverwatch
sudo tar -xzf /tmp/sw-web-dist.tar.gz -C /opt/silverwatch/web
sudo -u silverwatch /opt/silverwatch/backend/.venv/bin/pip install -e /opt/silverwatch/backend -e /opt/silverwatch/device-bridge
cd /opt/silverwatch/backend && sudo -u silverwatch .venv/bin/alembic upgrade head
sudo systemctl restart silverwatch
sudo nginx -t && sudo systemctl reload nginx
```

### 9.5 真机直连（当前方式）

基站固件 `SW_CLOUD_DIRECT=1`，直接以 HTTPS 访问 `SW_CLOUD_BASE_URL`，无需电脑或 `sw-bridge`：

- `firmware/base_station/main/cloud_config.local.h`（不入库）：WiFi、`SW_CLOUD_BASE_URL`、`SW_DEVICE_TOKEN`。
- 基站同时保持 SoftAP 给穿戴端，STA 连接现场 WiFi；SNTP 同步后开始上云。
- 烧录：`idf.py -p COMx flash`；验收只使用 HTTP/WS/页面，不用串口做长期观测。
- 如果要回到旧的 UDP 8890 桥接调试模式，把 `SW_CLOUD_DIRECT` 设为 0 并重新烧录。

当前云端 `.env` 未配置 LLM 凭据，事件解读与周报均走规则模板 Fallback；注入 `LLM_BASE_URL/LLM_API_KEY/LLM_MODEL` 后重启 `silverwatch` 即可切换为大模型生成。
