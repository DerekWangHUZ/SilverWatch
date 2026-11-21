# 银龄守望 Web

SilverWatch 为社区照护员、家属和比赛评委提供三套界面。前端使用 Vue 3、TypeScript、Vite、Vue Router、Pinia、Element Plus、Apache ECharts 和 Three.js。支持独立 Mock 和连接仓库内的 FastAPI 后端。

## Windows PowerShell

在仓库根目录执行。建议使用 Node.js 22.12+ 或 24，API 模式另需 Python 3.11+。

```powershell
Set-Location .\web
npm.cmd ci
npm.cmd run dev:mock
```

打开 `http://127.0.0.1:5173`。Mock 登录页的按钮会填入模拟账号，提交后由 Mock 认证接口返回角色。三个默认入口对应照护员 `caregiver_demo`、家属 `family_demo` 和评委 `demo`。`family_demo2` 可以验证另一组绑定。模拟账号口令均为 `demo1234`。Mock 工单与通知保存在当前站点的浏览器本地数据中，不同站点地址和真实 API 会话分别存储。

连接 FastAPI 时，在第一个 PowerShell 窗口从仓库根目录运行：

```powershell
Set-Location .\backend
if (-not (Test-Path .venv)) { python -m venv .venv }
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
$env:JWT_SECRET = [guid]::NewGuid().ToString('N') + [guid]::NewGuid().ToString('N')
.\.venv\Scripts\python.exe scripts\init_db.py
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --log-level warning --no-access-log
```

在另一个窗口从仓库根目录运行：

```powershell
Set-Location .\web
npm.cmd ci
if (-not (Test-Path .env.local)) { Copy-Item .env.example .env.local }
npm.cmd run dev
```

后端命令将 JWT 密钥留在当前进程环境中，使用 warning 日志级别避免 Uvicorn 记录含查询参数的握手路径。默认代理 `http://127.0.0.1:8000`。更改后端端口时同步设置 `.env.local` 中的 `SILVERWATCH_PROXY_TARGET`。浏览器使用同源 `/api`，Vite 同时代理 HTTP 和 WebSocket。后端种子账号见 [backend/README.md](../backend/README.md)。若采用默认的空 LLM 配置，事件解读标记为规则模板。演示任务由 FastAPI 实际执行，内置场景的数据是合成的。

## 演示路径

1. 使用照护员登录，查看监护总览和设备链路，点击「实时演示」。
2. 选择「跌倒后自行起身」，点击「启动演示」。大屏先呈现 10 Hz 遥测与橙色待确认区，再显示确认工单、风险解读和时间线。
3. 观察现场告警在起身后解除，人工处置仍处于待办。打开工单，填写备注并「接警确认」「安排处置」或「确认完成」。
4. 另开一个标签页用 `family_demo` 登录，打开最新通知，查看通知内容、规则模板或大模型解读与人工处置进度。回到照护员标签页，点击「3D 姿态回放」。
5. 跳到冲击帧和确认帧，拖动时间轴或点击波形并切换倍速。对比「快速坐下」场景的疑似排除和「断网补传模拟」的恢复过程。

真实 API 和 Mock 均可走通该路径。Mock 结合仓库中的事件、遥测和解读样例，使用完整的独立合成片段，不把短 Ingest 样例当成 REST 片段。真实 API 模式不会在请求失败时混入 Mock 数据。

## 契约同步和运行检查

```powershell
Set-Location .\web
npm.cmd run types:api
npm.cmd run typecheck
npm.cmd test
npm.cmd run build
```

`types:api` 读取 `docs/contracts/openapi.yaml`，在内存中修正导出文件里未加引号的 YAML `type: null` 后，用 openapi-typescript 生成 `src/api/schema.d.ts`。当契约变化时请一起提交生成结果。Clip 的 CSV/JSON 共用路由未在 OpenAPI 中声明返回类型，前端按后端 `ClipResponse` 校验 JSON 列。WS 外层消息在构建时读取仓库 JSON Schema，增量数据按现有发布端补充校验。

端到端测试可以直接使用本机 Edge：

```powershell
$swReports = Join-Path 'test-results' ('acceptance-' + [guid]::NewGuid().ToString('N'))
$env:SW_BROWSER_CHANNEL = 'msedge'
$env:SW_API_E2E = '0'
$env:VITE_DATA_MODE = 'mock'
npm.cmd run test:e2e -- --output (Join-Path $swReports 'mock')

$env:SW_API_E2E = '1'
$env:VITE_DATA_MODE = 'api'
npm.cmd run test:e2e -- --output (Join-Path $swReports 'api')
Remove-Item Env:SW_API_E2E, Env:SW_BROWSER_CHANNEL, Env:VITE_DATA_MODE
```

第二次运行前请启动**专用于验收的 FastAPI**。在临时工作目录运行后端，使用单独的 `DATABASE_URL`、JWT 密钥和本地 fakeredis。测试会用种子账号启动合成场景并提交人工确认操作。后端使用非默认端口时，在验收终端设置 `SILVERWATCH_PROXY_TARGET` 指向该实例。API 测试关闭网络追踪以避免存储带 JWT 查询参数的握手 URL。使用 Chromium 时，可以先执行 `npx.cmd playwright install chromium` 并省略 `SW_BROWSER_CHANNEL`。Playwright 自己占用回环端口 4173（Mock）及 4174（API），不需要另开前端服务。自定义种子密码可用进程环境变量 `SW_TEST_PASSWORD` 指定。

## 3D 回放

- 传感器模型显示数据推导的相对 IMU 姿态。使用后端换算后的 g 和 °/s，以时间戳差积分角速度，用四元数累计旋转。加速度模长接近 1 g、角速度较低时，以加速度方向作为倾斜参考进行互补校正。如果开头存在连续静止段，则估计陀螺零偏。
- 人体模型按边缘状态和估计倾斜绘制独立的动作示意。单个六轴 IMU 无法恢复绝对航向、三维位置、真实关节姿态或佩戴坐标系。转身、高动态冲击和未知佩戴方向会降低可解释性。
- 播放由同一 `requestAnimationFrame` 时钟驱动。以片段时间戳检索帧；有效时间间隔用四元数插值，缺帧区间保持上一姿态并在波形中断开。越界、截断或无法验证的关键帧按钮禁用。页面隐藏时停止绘制并冻结播放推进，离开页面销毁渲染上下文相关资源。界面显示播放期间实际绘制帧率。
- 基线参考值是协议中的 3.0 g。大屏读取 10 Hz 保峰遥测，回放使用 clip 自报采样率（当前约定为 50 Hz）。快速坐下被排除时后端没有生成工单或 clip，当前只能在大屏查看该场景。

## 发布与联调边界

执行 `npm.cmd run build` 生成 `dist/`。静态站根路径部署，任意 SPA 路由回退至 `index.html`。同一个 HTTPS 反向代理把 `/api/v1/` 交给 FastAPI，并为 `/api/v1/ws` 保留 WebSocket upgrade。上线前须在后端封闭家属全局 WebSocket 主题及未授权设备访问，并在代理、访问日志和错误采集中过滤 WebSocket 查询串。独立 API 源需要部署方配置 CORS 和 WebSocket 策略，再构建时设置 `VITE_API_BASE_URL`。可向 `VITE_DEMO_RECORDED_SCENARIOS` 填写经团队确认的历史实测场景 ID（逗号分隔）；仓库当前四个内置场景始终显示合成。需要离线演示产物时可执行 `npm.cmd run build -- --mode mock`。

WebSocket 重连依次拉快照、订阅、缓冲增量并以第二份 REST 快照核对。持久对象以 REST 为准，遥测按时间戳合并。当前无服务端序列或补发游标，连接中断期间仅广播的疑似事件可能无法补回。后端演示任务固定复用一台设备并且没有给推送或工单加 `run_id`，本界面以设备、来源和运行时间窗筛选。有多个候选工单时需人工核对，真实场景验收建议演示后端只允许一个并发任务。

未在本轮接入健康周报、真机硬件或生产 MaaS 服务。试点部署前需确认绑定范围、并发隔离和佩戴校准数据，详见 [成员 C 开发实践](../docs/开发实践/成员C-Web前端开发实践.md)。
