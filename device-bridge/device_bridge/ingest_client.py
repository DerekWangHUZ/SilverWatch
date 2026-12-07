"""L2 广域网发送：HTTPS Ingest + Device Token + 响应三分支处理。"""

from __future__ import annotations

import gzip
import json
from typing import Protocol

import httpx


class Sink(Protocol):
    def send(self, endpoint: str, payload: dict) -> dict: ...


class CloudRejectedError(RuntimeError):
    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(f"cloud rejected with HTTP {status_code}: {detail}")
        self.status_code = status_code
        self.detail = detail


class HttpSink:
    def __init__(self, base_url: str, device_token: str, timeout: float = 10.0,
                 use_gzip: bool = True) -> None:
        self._client = httpx.Client(
            base_url=base_url,
            headers={"Authorization": f"Bearer {device_token}",
                     "Content-Type": "application/json"},
            timeout=timeout,
        )
        self._use_gzip = use_gzip

    def send(self, endpoint: str, payload: dict) -> dict:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers = {}
        if self._use_gzip and len(body) > 1024:
            body = gzip.compress(body)
            headers["Content-Encoding"] = "gzip"
        response = self._client.post(endpoint, content=body, headers=headers)
        try:
            response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            status_code = exc.response.status_code
            if 400 <= status_code < 500:
                raise CloudRejectedError(status_code, exc.response.text) from exc
            raise
        if response.status_code == 204 or not response.content:
            return {}
        return response.json()

    def close(self) -> None:
        self._client.close()


class RecordingSink:
    """进程内收集，供测试与后端 ASGI 嵌入。"""

    def __init__(self) -> None:
        self.sent: list[tuple[str, dict]] = []

    def send(self, endpoint: str, payload: dict) -> dict:
        self.sent.append((endpoint, payload))
        return {"accepted": [], "duplicates": [], "rejected": [], "server_time": ""}

    @property
    def events(self) -> list[dict]:
        return [payload for endpoint, payload in self.sent if endpoint.endswith("/events")]

    @property
    def clips(self) -> list[dict]:
        return [payload for endpoint, payload in self.sent if endpoint.endswith("/clips")]

    @property
    def heartbeats(self) -> list[dict]:
        return [payload for endpoint, payload in self.sent if endpoint.endswith("/heartbeats")]

    @property
    def telemetry(self) -> list[dict]:
        return [payload for endpoint, payload in self.sent if endpoint.endswith("/telemetry")]
