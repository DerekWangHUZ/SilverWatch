"""sw:events 队列消费循环：异步 AI 解读 Worker。

- BRPOP 阻塞消费，1s 轮询停止事件，保证进程可优雅退出；
- interpret_incident 内部自带 Fallback 兜底，任何异常都不会丢任务卡队列。
"""
import asyncio
import json
import logging

from app.ai.interpreter import interpret_incident
from app.core.redis import get_redis

logger = logging.getLogger(__name__)

AI_TASK_QUEUE = "sw:events"


async def run_interpret_worker(stop: asyncio.Event) -> None:
    r = get_redis()
    logger.info("AI 解读 Worker 已启动（消费 %s）", AI_TASK_QUEUE)
    while not stop.is_set():
        try:
            item = await r.brpop(AI_TASK_QUEUE, timeout=1)
        except Exception:  # noqa: BLE001
            logger.exception("Worker 读取队列失败，1s 后重试")
            await asyncio.sleep(1)
            continue
        if item is None:
            continue
        _, payload = item
        try:
            task = json.loads(payload)
            await interpret_incident(task["incident_id"])
        except Exception:  # noqa: BLE001
            logger.exception("解读任务失败: %s", payload)
