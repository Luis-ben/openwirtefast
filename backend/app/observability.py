import threading
import time
from collections import Counter
from datetime import datetime, timezone
from typing import Any, Dict
from uuid import uuid4

from fastapi import Request, Response


_LOCK = threading.Lock()
_REQUEST_COUNT = 0
_REQUEST_ERRORS = 0
_REQUEST_LATENCY_MS = 0.0
_ROUTES: Counter[str] = Counter()


async def request_metrics_middleware(request: Request, call_next) -> Response:
    global _REQUEST_COUNT, _REQUEST_ERRORS, _REQUEST_LATENCY_MS
    request_id = request.headers.get("x-request-id", "").strip()[:80] or uuid4().hex
    started = time.perf_counter()
    status_code = 500
    try:
        response = await call_next(request)
        status_code = response.status_code
    finally:
        elapsed_ms = (time.perf_counter() - started) * 1000
        route = f"{request.method} {request.url.path}"
        with _LOCK:
            _REQUEST_COUNT += 1
            _REQUEST_LATENCY_MS += elapsed_ms
            _ROUTES[route] += 1
            if status_code >= 500:
                _REQUEST_ERRORS += 1
    response.headers["X-Request-ID"] = request_id
    response.headers["X-Response-Time-Ms"] = f"{elapsed_ms:.1f}"
    return response


def request_metrics_snapshot() -> Dict[str, Any]:
    with _LOCK:
        count = _REQUEST_COUNT
        return {
            "captured_at": datetime.now(timezone.utc).isoformat(),
            "request_count": count,
            "server_error_count": _REQUEST_ERRORS,
            "average_latency_ms": round(_REQUEST_LATENCY_MS / count, 2) if count else 0,
            "top_routes": [
                {"route": route, "count": route_count}
                for route, route_count in _ROUTES.most_common(20)
            ],
        }
