"""Local mock HTTP fault service; no external requests or credentials required."""

import asyncio

import httpx


def fault_transport(controller, handler):
    count = 0

    async def dispatch(request):
        nonlocal count
        count += 1
        spec = controller.select(request.url.path, count, 0, None)
        if spec:
            if spec.kind == "delay":
                await asyncio.sleep(spec.delay_ms / 1000)
            elif spec.kind == "connection_timeout":
                raise httpx.ConnectTimeout("Injected connection timeout", request=request)
            elif spec.kind == "malformed_json":
                return httpx.Response(200, content=b"{invalid", request=request)
            elif spec.kind in {"http_500", "http_429", "unavailable"}:
                return httpx.Response({"http_500": 500, "http_429": 429, "unavailable": 503}[spec.kind],
                                      json={"error": spec.kind}, request=request)
        response = await handler(request)
        if spec and spec.kind == "lost_response":
            raise httpx.ReadError("Injected lost response", request=request)
        return response

    return httpx.MockTransport(dispatch)
