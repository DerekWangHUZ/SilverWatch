"""WebSocket 上下行消息契约（§2.4）。"""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

FORBID = ConfigDict(extra="forbid")


class SubscribeMessage(BaseModel):
    model_config = FORBID
    op: Literal["subscribe"]
    topics: list[str] = Field(min_length=1, max_length=32)


class PingMessage(BaseModel):
    model_config = FORBID
    op: Literal["ping"]


class SubscribedData(BaseModel):
    topics: list[str]


class WsMessage(BaseModel):
    """服务端推送统一信封。"""
    type: str
    topic: str
    ts: str
    data: dict
