"""单容器启动入口：先幂等建表/种子初始化，再以单 Worker 启动 Uvicorn。"""
import asyncio
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import uvicorn

from scripts.init_db import main as init_db_main


def main() -> None:
    port = int(os.environ.get("SERVER_PORT") or os.environ.get("PORT") or "25910")
    host = os.environ.get("HOST", "0.0.0.0")
    asyncio.run(init_db_main())
    uvicorn.run(
        "app.main:app",
        host=host,
        port=port,
        workers=1,
        proxy_headers=True,
        forwarded_allow_ips="*",
    )


if __name__ == "__main__":
    main()
