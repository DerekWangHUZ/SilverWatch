# SilverWatch AI 能力深度与量化评测说明

## 1. 核心 AI 架构

SilverWatch 云端 AI 引擎围绕“垂直传感时序 × 循证护理知识 × 主动防跌倒预警 × 3D 数字孪生联动”构建：

1. **50 Hz 四阶段时序语义推理（`app/ai/motion_semantics.py`）**
   - 从已落库的 50 Hz `Clip` 物理量序列提取冲击前活动状态、主冲击/二次磕碰回弹、确认窗姿态倾角变化与微动次数、确认后起身挣扎与恢复情况，并输出时间锚点供前端 3D 姿态回放跳转。
2. **老人健康画像与双模混合 RAG（`app/ai/rag.py` + `knowledge/guidelines.json`）**
   - 结合慢病史、助行辅具、90 天跌倒史与居家隐患检索 24 条循证老年跌倒护理知识卡片。
   - 配置 `LLM_EMBEDDING_MODEL` 时自动启用向量余弦 + 本地 BM25/Tag 的 RRF 混合检索；未配置或超时时无缝降级为纯本地检索（`<= 5 ms`）。
3. **10 Hz 日常遥测跌倒前兆预警（`app/ai/proactive.py`）**
   - 基于 10 Hz `telemetry_points` 与 `fall.suspected`/`fall.cancelled` 未确认险情建立个体滚动基线对比，识别夜间离床异常、日间活动骤降、险情频次上升与步行态晃动加剧，输出 0–100 风险评分与主动干预闭环。
4. **AI 照护副驾驶与 MaaS 多模型协同（`app/ai/copilot.py` + `app/ai/llm_client.py`）**
   - 支持 `fast`（应急事件解读低延迟模型）、`reasoning`（深度周报、前兆分析与副驾驶多轮问答/文书草稿）与 `embedding` 三档路由，并严格按 `elder_id` 与角色隔离上下文及隐私边界。

## 2. 华为云 MaaS 环境变量配置

在 `backend/.env` 中配置任意 OpenAI 兼容端点即可启用真实大模型与混合检索：

```ini
LLM_BASE_URL=https://api.modelarts-maas.com/v1
LLM_API_KEY=<your-maas-key>
LLM_MODEL=<default-model>

# 可选分层路由
LLM_FAST_MODEL=<low-latency-model>
LLM_REASONING_MODEL=<reasoning-model>
LLM_EMBEDDING_MODEL=<embedding-model>
```

## 3. 一键复现量化评测

在 `backend/` 目录下运行：

```powershell
# 离线兜底与 10 Hz 前兆基准评测（零外部密钥依赖）
.\.venv\Scripts\python.exe -m eval.run_eval --mode fallback

# 真实 MaaS 横向消融对比（Rule Fallback vs v1 标量基线 vs v2 完整引擎）
.\.venv\Scripts\python.exe -m eval.run_eval --mode compare --out ..\docs\eval-report.json

# 养老照护降本/提效参数化测算（以 120 床位机构为例）
.\.venv\Scripts\python.exe -m eval.value_model --beds 120 --hourly-wage 45
```

## 4. 评测口径说明

- **结构化稳定率**：JSON 解析 + Pydantic 二次校验一次通过率。
- **信息增量（Information Gain）**：对比规则模板与 `v1` 标量基线，统计 `v2` 在 50 Hz 运动阶段覆盖率、老人画像个性化命中率、循证知识有效引用率与零幻觉校验率上的提升幅度。
- **10 Hz 前兆预警精确率/召回率**：覆盖正常基线防误报样本与四类前兆异常样本。
