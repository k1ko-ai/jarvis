"""Contract-test harness: an httpx2 MockTransport that records requests and replays
provider wire formats (SSE streams, JSON errors). The SDKs moved from httpx to httpx2,
which respx cannot intercept, so the adapters receive this transport instead (D-10)."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

import httpx2

SYNTHETIC_KEY = "sk-SYNTHETIC-contract-test-key-0123456789"

Handler = Callable[[httpx2.Request], httpx2.Response]


class Wire:
    def __init__(self, *responses: httpx2.Response | Handler | Exception) -> None:
        self._responses = list(responses)
        self.requests: list[httpx2.Request] = []

    def _handle(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        if not self._responses:
            raise AssertionError(f"unexpected request {request.method} {request.url}")
        item = self._responses.pop(0)
        if isinstance(item, Exception):
            raise item
        if callable(item) and not isinstance(item, httpx2.Response):
            return item(request)
        return item

    def client(self) -> httpx2.AsyncClient:
        return httpx2.AsyncClient(transport=httpx2.MockTransport(self._handle))

    def body(self, index: int = -1) -> dict[str, Any]:
        return json.loads(self.requests[index].content)

    def raw(self) -> str:
        """Every request as text: headers and bodies (for leak checks)."""
        return "\n".join(
            f"{r.url}\n{r.headers}\n{r.content.decode('utf-8', 'replace')}" for r in self.requests
        )


def sse(lines: list[str]) -> httpx2.Response:
    return httpx2.Response(
        200, headers={"content-type": "text/event-stream"}, content="".join(lines).encode()
    )


def openai_sse(chunks: list[dict[str, Any]]) -> httpx2.Response:
    return sse([f"data: {json.dumps(c)}\n\n" for c in chunks] + ["data: [DONE]\n\n"])


def anthropic_sse(events: list[dict[str, Any]]) -> httpx2.Response:
    return sse([f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events])


def google_sse(responses: list[dict[str, Any]]) -> httpx2.Response:
    return sse([f"data: {json.dumps(r)}\r\n\r\n" for r in responses])


def json_response(status: int, body: dict[str, Any]) -> httpx2.Response:
    return httpx2.Response(status, json=body)
