"""访问日志凭据脱敏：token/ticket 查询参数值在落盘前替换为占位符。

WS 握手凭据走 URL 查询参数（浏览器限制），uvicorn.access 等访问日志统一经
本过滤器输出，保证长期凭据与一次性票据均不明文落盘。
"""
import logging
import re

_PATTERN = re.compile(
    r"([?&](?:token|ticket)=)[^&\s\"']+",
    re.IGNORECASE,
)
PLACEHOLDER = "[REDACTED]"


def redact_query_secrets(text: str) -> str:
    """替换文本中 token=/ticket= 查询参数值为占位符。"""
    return _PATTERN.sub(lambda m: m.group(1) + PLACEHOLDER, text)


class QuerySecretRedactFilter(logging.Filter):
    """对最终输出消息做凭据脱敏（兼容 %-args 与已格式化消息）。"""

    def filter(self, record: logging.LogRecord) -> bool:
        if record.args:
            try:
                message = record.getMessage()
            except Exception:  # noqa: BLE001 - 格式化失败不阻断日志
                return True
            record.msg = redact_query_secrets(message)
            record.args = None
        elif isinstance(record.msg, str):
            record.msg = redact_query_secrets(record.msg)
        return True


def install_access_log_redaction() -> None:
    """为 uvicorn.access 访问日志挂载脱敏过滤器（幂等）。"""
    access_logger = logging.getLogger("uvicorn.access")
    if not any(isinstance(f, QuerySecretRedactFilter) for f in access_logger.filters):
        access_logger.addFilter(QuerySecretRedactFilter())
