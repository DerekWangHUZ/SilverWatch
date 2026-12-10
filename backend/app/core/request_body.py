"""请求体解码：统一处理可选 gzip 压缩的 JSON。"""
import gzip
import json
import logging

from fastapi import Request

from app.core.errors import problem_422

logger = logging.getLogger(__name__)


async def decode_json_body(request: Request):
    raw = await request.body()
    encoding = request.headers.get("content-encoding", "").strip().lower()
    if encoding:
        if encoding not in {"gzip", "x-gzip"}:
            raise problem_422(
                "UNSUPPORTED_CONTENT_ENCODING",
                f"不支持的 Content-Encoding: {encoding}",
            )
        try:
            raw = gzip.decompress(raw)
        except OSError as exc:
            raise problem_422("INVALID_GZIP", "请求体 gzip 解压失败") from exc
    try:
        return json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        logger.warning("ingest json decode failed: len=%d", len(raw))
        raise problem_422("SCHEMA_VIOLATION", "请求体必须为合法 JSON") from exc
