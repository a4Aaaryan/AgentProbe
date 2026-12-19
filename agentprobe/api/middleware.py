"""Bound raw request bytes before parsing, sanitize failures and log safe metadata."""

import asyncio
import time
import uuid

from starlette.responses import JSONResponse

from agentprobe.operational import correlation, event

MAX_REQUEST_BYTES = 1024 * 1024


class RequestGuard:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        request_id, started = uuid.uuid4().hex, time.monotonic()
        token = correlation.set({"request_id": request_id})
        status, response_started = 500, False
        classification = None

        async def safe_send(message):
            nonlocal status, response_started
            if message["type"] == "http.response.start":
                status, response_started = message["status"], True
                message = {**message, "headers": [*message.get("headers", []),
                            (b"x-request-id", request_id.encode("ascii"))]}
            await send(message)

        async def reject(code, name, message):
            nonlocal classification
            classification = name
            await JSONResponse({"code": name, "message": message}, status_code=code)(scope, receive, safe_send)

        try:
            headers = dict(scope.get("headers", []))
            try:
                length = int(headers.get(b"content-length", b"0"))
                if length < 0:
                    raise ValueError
            except ValueError:
                return await reject(400, "invalid_content_length", "Invalid content length")
            if length > MAX_REQUEST_BYTES:
                return await reject(413, "request_too_large", "Request exceeds 1 MiB")
            body = bytearray()
            while True:
                try:
                    message = await asyncio.wait_for(receive(), 10)
                except TimeoutError:
                    return await reject(408, "request_timeout", "Request body timed out")
                if message["type"] == "http.disconnect":
                    classification = "client_disconnected"
                    return
                body.extend(message.get("body", b""))
                if len(body) > MAX_REQUEST_BYTES:
                    return await reject(413, "request_too_large", "Request exceeds 1 MiB")
                if not message.get("more_body", False):
                    break
            delivered = False

            async def replay():
                nonlocal delivered
                if not delivered:
                    delivered = True
                    return {"type": "http.request", "body": bytes(body), "more_body": False}
                return await receive()

            await self.app(scope, replay, safe_send)
        except Exception:
            classification = "internal_error"
            if not response_started:
                await reject(500, "internal_error", "Internal application error")
        finally:
            event("api_request_failed" if status >= 400 else "api_request_completed",
                  http_status=status, http_method=scope["method"],
                  route=getattr(scope.get("route"), "path", "unmatched"),
                  error_classification=classification or ({404: "not_found", 409: "batch_conflict",
                      422: "invalid_request", 503: "dependency_unavailable"}.get(status)),
                  duration_ms=(time.monotonic() - started) * 1000)
            correlation.reset(token)
