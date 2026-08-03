import asyncio
import hashlib
import json
import math
import re
import threading
import time
from collections import Counter
from datetime import datetime, timezone
from functools import wraps
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse
from weakref import WeakKeyDictionary

import httpx
from tenacity import retry, retry_if_exception, stop_after_attempt, wait_exponential

from .config import get_settings


ENDPOINT_FALLBACK_STATUSES = {
    400,
    401,
    403,
    404,
    405,
    408,
    415,
    422,
    424,
    429,
    500,
    501,
    502,
    503,
    504,
    520,
    521,
    522,
    523,
    524,
    525,
    526,
    527,
}


_PROVIDER_LOCK = threading.Lock()
_PROVIDER_REQUESTS = 0
_PROVIDER_FAILURES = 0
_PROVIDER_LATENCY_MS = 0.0
_PROVIDER_INPUT_TOKENS = 0
_PROVIDER_OUTPUT_TOKENS = 0
_PROVIDER_TOTAL_TOKENS = 0
_PROVIDER_CACHED_TOKENS = 0
_PROVIDER_ENDPOINTS: Counter[str] = Counter()
_PROVIDER_STATUSES: Counter[str] = Counter()
_PROVIDER_LAST: Dict[str, Any] = {}
_PROVIDER_GATES: WeakKeyDictionary = WeakKeyDictionary()


def _provider_request_gate() -> asyncio.Semaphore:
    loop = asyncio.get_running_loop()
    limit = max(1, int(get_settings().llm_max_concurrency or 1))
    current = _PROVIDER_GATES.get(loop)
    if current is None or current[0] != limit:
        current = (limit, asyncio.Semaphore(limit))
        _PROVIDER_GATES[loop] = current
    return current[1]


def _limit_provider_requests(func):
    @wraps(func)
    async def wrapped(*args, **kwargs):
        async with _provider_request_gate():
            # A job can be cancelled while it waits behind another long relay call.
            from .jobs import ensure_current_job_active

            ensure_current_job_active()
            return await func(*args, **kwargs)

    return wrapped


async def _provider_request_hook(request: httpx.Request) -> None:
    request.extensions["booker_started_at"] = time.perf_counter()


async def _provider_response_hook(response: httpx.Response) -> None:
    global _PROVIDER_REQUESTS, _PROVIDER_FAILURES, _PROVIDER_LATENCY_MS, _PROVIDER_LAST
    started = float(response.request.extensions.get("booker_started_at") or time.perf_counter())
    elapsed_ms = max(0.0, (time.perf_counter() - started) * 1000)
    parsed = urlparse(str(response.request.url))
    endpoint = parsed.path or "/"
    status = str(response.status_code)
    with _PROVIDER_LOCK:
        _PROVIDER_REQUESTS += 1
        _PROVIDER_LATENCY_MS += elapsed_ms
        _PROVIDER_ENDPOINTS[endpoint] += 1
        _PROVIDER_STATUSES[status] += 1
        if response.status_code >= 400:
            _PROVIDER_FAILURES += 1
        _PROVIDER_LAST = {
            "at": datetime.now(timezone.utc).isoformat(),
            "host": parsed.hostname or "",
            "endpoint": endpoint,
            "status": response.status_code,
            "latency_ms": round(elapsed_ms, 2),
        }


def provider_metrics_snapshot() -> Dict[str, Any]:
    with _PROVIDER_LOCK:
        count = _PROVIDER_REQUESTS
        return {
            "request_count": count,
            "failure_count": _PROVIDER_FAILURES,
            "average_latency_ms": round(_PROVIDER_LATENCY_MS / count, 2) if count else 0,
            "input_tokens": _PROVIDER_INPUT_TOKENS,
            "output_tokens": _PROVIDER_OUTPUT_TOKENS,
            "total_tokens": _PROVIDER_TOTAL_TOKENS,
            "cached_tokens": _PROVIDER_CACHED_TOKENS,
            "token_reporting": "provider_reported" if _PROVIDER_TOTAL_TOKENS else "unavailable",
            "endpoints": dict(_PROVIDER_ENDPOINTS.most_common(12)),
            "statuses": dict(_PROVIDER_STATUSES),
            "last_request": dict(_PROVIDER_LAST),
        }


def _record_provider_usage(data: Dict[str, Any]) -> None:
    global _PROVIDER_INPUT_TOKENS, _PROVIDER_OUTPUT_TOKENS, _PROVIDER_TOTAL_TOKENS, _PROVIDER_CACHED_TOKENS
    usage = data.get("usage") if isinstance(data, dict) else None
    if not isinstance(usage, dict):
        return

    def number(*keys: str) -> int:
        for key in keys:
            try:
                value = int(usage.get(key) or 0)
            except (TypeError, ValueError):
                value = 0
            if value:
                return max(0, value)
        return 0

    input_tokens = number("input_tokens", "prompt_tokens")
    output_tokens = number("output_tokens", "completion_tokens")
    total_tokens = number("total_tokens") or input_tokens + output_tokens
    details = usage.get("input_tokens_details") or usage.get("prompt_tokens_details") or {}
    try:
        cached_tokens = max(0, int(details.get("cached_tokens") or 0)) if isinstance(details, dict) else 0
    except (TypeError, ValueError):
        cached_tokens = 0
    with _PROVIDER_LOCK:
        _PROVIDER_INPUT_TOKENS += input_tokens
        _PROVIDER_OUTPUT_TOKENS += output_tokens
        _PROVIDER_TOTAL_TOKENS += total_tokens
        _PROVIDER_CACHED_TOKENS += cached_tokens


def is_retryable_llm_error(exc: BaseException) -> bool:
    # A read timeout can happen after the provider already generated and billed
    # the response, so repeating it automatically risks duplicate work.
    if isinstance(exc, httpx.ReadTimeout):
        return False
    if isinstance(
        exc,
        (
            httpx.ConnectError,
            httpx.ConnectTimeout,
            httpx.ReadError,
            httpx.RemoteProtocolError,
            httpx.WriteError,
        ),
    ):
        return True
    if isinstance(exc, httpx.HTTPStatusError):
        status = exc.response.status_code
        return status in {408, 424, 429} or status >= 500
    return False


class LLMClient:
    def __init__(self, model_name: str = "") -> None:
        self.settings = get_settings()
        self.model_name = model_name.strip() or self.settings.chat_model
        self._bge_model: Any = None
        self._analysis_calls: Dict[str, int] = {
            "api": 0,
            "fallback": 0,
            "parse_fallback": 0,
        }

    @property
    def available(self) -> bool:
        return bool(self.settings.openai_api_key) or (self.settings.auth_mode or "").strip().lower() == "none"

    @property
    def wire_api(self) -> str:
        value = (self.settings.wire_api or "auto").strip().lower().replace("-", "_")
        return value if value in {"auto", "chat_completions", "responses"} else "auto"

    @property
    def json_mode(self) -> str:
        value = (self.settings.llm_json_mode or "auto").strip().lower()
        return value if value in {"auto", "native", "prompt"} else "auto"

    @property
    def use_anthropic_format(self) -> bool:
        return bool(self.settings.use_anthropic_format)

    def _effective_temperature(self, requested: Optional[float]) -> float:
        value = self.settings.llm_temperature if requested is None else requested
        try:
            temperature = float(value)
            return max(0.0, min(2.0, temperature)) if math.isfinite(temperature) else 0.7
        except (TypeError, ValueError):
            return 0.7

    def _with_configured_system_prompt(self, system: str) -> str:
        custom = (self.settings.system_prompt or "").strip()
        return f"{custom}\n\n{system}" if custom else system

    @property
    def embedding_backend(self) -> str:
        requested = (self.settings.embedding_backend or "auto").strip().lower()
        if requested in {"openai", "api"} and self.available:
            return "openai"
        if requested in {"bge", "bge_m3", "flagembedding"}:
            return "bge_m3"
        if requested == "auto" and self.available:
            return "openai"
        if requested == "auto" and Path(self.settings.embedding_model_path).exists() and self._flag_embedding_available():
            return "bge_m3"
        return "hash_ngram"

    @property
    def embedding_collection_name(self) -> str:
        # Version the collection so changing dimensions never corrupts an old index.
        return f"booker_memory_v2_{self.embedding_backend}"

    async def chat_json(
        self,
        system: str,
        user: str,
        fallback: Dict[str, Any],
        temperature: Optional[float] = None,
        max_output_tokens: Optional[int] = None,
        stream: bool = False,
    ) -> Dict[str, Any]:
        from .utils import safe_json_loads

        if not self.available and self.settings.allow_fake_llm:
            self._analysis_calls["fallback"] += 1
            return fallback

        content = await self.chat(
            system,
            user,
            temperature=temperature,
            response_format="json_object",
            max_output_tokens=max_output_tokens,
            stream=stream,
        )
        self._analysis_calls["api"] += 1
        marker = object()
        parsed = safe_json_loads(content, marker)
        if parsed is marker or not isinstance(parsed, dict):
            self._analysis_calls["parse_fallback"] += 1
            self._analysis_calls["fallback"] += 1
            return fallback
        return parsed

    async def chat_structured(
        self,
        system: str,
        user: str,
        schema: type,
        fallback: Dict[str, Any],
        temperature: Optional[float] = None,
    ) -> Dict[str, Any]:
        """Get a JSON response validated against a Pydantic ``schema``.

        Uses the ``instructor`` library (validation + automatic retries) when it is
        installed and an API key is configured. Otherwise it falls back to the plain
        ``chat_json`` path and validates the result with Pydantic by hand. Either way,
        a validation/transport failure degrades to ``fallback`` so demo mode and
        offline runs keep working.
        """
        if not self.available:
            # Demo/offline mode: validate the fallback so the caller still gets a clean shape.
            return self._coerce_with_schema(fallback, schema, fallback)

        instructed = await self._chat_structured_instructor(system, user, schema, temperature)
        if instructed is not None:
            return instructed

        # Fallback path: reuse the existing httpx JSON call, then validate by hand.
        data = await self.chat_json(system, user, fallback=fallback, temperature=temperature)
        return self._coerce_with_schema(data, schema, fallback)

    async def _chat_structured_instructor(
        self,
        system: str,
        user: str,
        schema: type,
        temperature: Optional[float],
    ) -> Optional[Dict[str, Any]]:
        if self.use_anthropic_format or self.wire_api != "chat_completions" or self.json_mode == "prompt":
            return None
        try:
            import instructor  # type: ignore
            from openai import AsyncOpenAI  # type: ignore
        except Exception:
            return None
        try:
            client = instructor.from_openai(
                AsyncOpenAI(
                    api_key=self.settings.openai_api_key,
                    base_url=self.settings.openai_base_url.rstrip("/"),
                )
            )
            result = await client.chat.completions.create(
                model=self.model_name,
                response_model=schema,
                temperature=self._effective_temperature(temperature),
                max_retries=2,
                messages=[
                    {"role": "system", "content": self._with_configured_system_prompt(system)},
                    {"role": "user", "content": user},
                ],
            )
            return result.model_dump()
        except Exception:
            return None

    @staticmethod
    def _coerce_with_schema(data: Dict[str, Any], schema: type, fallback: Dict[str, Any]) -> Dict[str, Any]:
        try:
            return schema.model_validate(data).model_dump()
        except Exception:
            try:
                return schema.model_validate(fallback).model_dump()
            except Exception:
                return fallback

    async def chat(
        self,
        system: str,
        user: str,
        temperature: Optional[float] = None,
        response_format: Optional[str] = None,
        max_output_tokens: Optional[int] = None,
        stream: bool = False,
    ) -> str:
        if not self.available:
            if self.settings.allow_fake_llm:
                return self._fake_response(user, response_format=response_format)
            raise RuntimeError("OPENAI_API_KEY is not configured.")

        effective_temperature = self._effective_temperature(temperature)
        system = self._with_configured_system_prompt(system)
        if response_format == "json_object" and self.use_anthropic_format:
            system = f"{system}\n\nReturn only a valid JSON object. Do not use Markdown code fences."
        if self.use_anthropic_format:
            return await self._post_anthropic(
                system,
                user,
                effective_temperature,
                max_output_tokens,
                stream=stream,
            )
        if self.wire_api == "responses":
            return await self._post_responses(system, user, effective_temperature, response_format, max_output_tokens)

        payload: Dict[str, Any] = {
            "model": self.model_name,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": effective_temperature,
        }
        reasoning_effort = (self.settings.llm_reasoning_effort or "").strip().lower()
        if reasoning_effort in {"minimal", "low", "medium", "high"}:
            payload["reasoning_effort"] = reasoning_effort
        output_limit = self._output_limit(max_output_tokens)
        if output_limit:
            payload["max_completion_tokens"] = output_limit
        if stream:
            payload["stream"] = True
        if response_format and self.json_mode != "prompt":
            payload["response_format"] = {"type": response_format}

        if self.wire_api == "auto":
            try:
                return await self._post_chat(payload)
            except httpx.HTTPStatusError as exc:
                if exc.response.status_code not in {400, 404, 405, 415, 422, 424, 501}:
                    raise
                return await self._post_responses(system, user, effective_temperature, response_format, max_output_tokens)
            except RuntimeError:
                return await self._post_responses(system, user, effective_temperature, response_format, max_output_tokens)
        return await self._post_chat(payload)

    def status(self) -> Dict[str, Any]:
        return {
            "configured": self.available,
            "mode": "api" if self.available else ("demo" if self.settings.allow_fake_llm else "disabled"),
            "base_url": self.settings.openai_base_url,
            "wire_api": self.wire_api,
            "json_mode": self.json_mode,
            "auth_mode": self.settings.auth_mode,
            "chat_model": self.model_name,
            "llm_request_timeout_seconds": self.settings.llm_request_timeout_seconds,
            "llm_max_output_tokens": self.settings.llm_max_output_tokens,
            "llm_max_concurrency": self.settings.llm_max_concurrency,
            "llm_reasoning_effort": self.settings.llm_reasoning_effort,
            "llm_temperature": self.settings.llm_temperature,
            "model_context_limit": self.settings.model_context_limit,
            "reserved_output_tokens": self.settings.reserved_output_tokens,
            "auto_clear_context": self.settings.auto_clear_context,
            "use_anthropic_format": self.use_anthropic_format,
            "embedding_model": self.settings.embedding_model,
            "allow_fake_llm": self.settings.allow_fake_llm,
            "embedding_backend": self.embedding_backend,
            "embedding_collection": self.embedding_collection_name,
            "semantic_embeddings": self.embedding_backend != "hash_ngram",
            "analysis_calls": dict(self._analysis_calls),
            "provider_metrics": provider_metrics_snapshot(),
        }

    async def smoke_test(self) -> Dict[str, Any]:
        info = self.status()
        if not self.available:
            info.update({"ok": self.settings.allow_fake_llm, "message": "当前为演示模式，未配置 OPENAI_API_KEY。"})
            return info
        try:
            content = await self.chat(
                "你是连接测试助手，只回答 OK。",
                "请回答 OK。",
                temperature=0,
            )
            info.update({"ok": True, "message": content[:120]})
        except Exception as exc:
            info.update({"ok": False, "message": str(exc)})
        return info

    @retry(
        wait=wait_exponential(min=1, max=8),
        stop=stop_after_attempt(3),
        retry=retry_if_exception(is_retryable_llm_error),
        reraise=True,
    )
    @_limit_provider_requests
    async def _post_chat(self, payload: Dict[str, Any]) -> str:
        headers = self._auth_headers()
        last_response: Optional[httpx.Response] = None
        last_parse_error: Optional[Exception] = None
        timeout = max(30, int(self.settings.llm_request_timeout_seconds or 240))
        async with httpx.AsyncClient(
            timeout=timeout,
            event_hooks={"request": [_provider_request_hook], "response": [_provider_response_hook]},
        ) as client:
            for endpoint in self._endpoint_candidates("chat/completions"):
                candidate = dict(payload)
                response = await client.post(endpoint, headers=headers, json=candidate)
                if response.status_code in {400, 422} and "response_format" in candidate:
                    candidate.pop("response_format", None)
                    response = await client.post(endpoint, headers=headers, json=candidate)
                if response.status_code in {400, 422} and "temperature" in candidate:
                    candidate.pop("temperature", None)
                    response = await client.post(endpoint, headers=headers, json=candidate)
                if response.status_code in {400, 422} and "reasoning_effort" in candidate:
                    candidate.pop("reasoning_effort", None)
                    response = await client.post(endpoint, headers=headers, json=candidate)
                if response.status_code in {400, 422} and "max_completion_tokens" in candidate:
                    candidate["max_tokens"] = candidate.pop("max_completion_tokens")
                    response = await client.post(endpoint, headers=headers, json=candidate)
                if response.status_code in {400, 422} and "max_tokens" in candidate:
                    candidate.pop("max_tokens", None)
                    response = await client.post(endpoint, headers=headers, json=candidate)
                if response.status_code in {400, 422} and "stream" in candidate:
                    candidate.pop("stream", None)
                    response = await client.post(endpoint, headers=headers, json=candidate)
                last_response = response
                if response.status_code in ENDPOINT_FALLBACK_STATUSES:
                    continue
                response.raise_for_status()
                try:
                    if candidate.get("stream") and (
                        "text/event-stream" in response.headers.get("content-type", "").lower()
                        or response.text.lstrip().startswith("data:")
                    ):
                        return self._chat_completion_stream_text(response.text)
                    data = response.json()
                    _record_provider_usage(data)
                    return self._chat_completion_text(data)
                except (TypeError, ValueError, RuntimeError) as exc:
                    last_parse_error = exc
        if last_response is not None and last_response.is_error:
            last_response.raise_for_status()
        if last_parse_error is not None:
            raise RuntimeError("Compatible chat endpoint returned no usable message text.") from last_parse_error
        raise RuntimeError("No compatible chat/completions endpoint was found.")

    @retry(
        wait=wait_exponential(min=1, max=8),
        stop=stop_after_attempt(3),
        retry=retry_if_exception(is_retryable_llm_error),
        reraise=True,
    )
    @_limit_provider_requests
    async def _post_responses(
        self,
        system: str,
        user: str,
        temperature: float,
        response_format: Optional[str],
        max_output_tokens: Optional[int] = None,
    ) -> str:
        headers = self._auth_headers()
        payload: Dict[str, Any] = {
            "model": self.model_name,
            "instructions": system,
            "input": user,
            "temperature": temperature,
        }
        if response_format == "json_object" and self.json_mode != "prompt":
            payload["text"] = {"format": {"type": "json_object"}}
        reasoning_effort = (self.settings.llm_reasoning_effort or "").strip().lower()
        if reasoning_effort in {"minimal", "low", "medium", "high"}:
            payload["reasoning"] = {"effort": reasoning_effort}
        output_limit = self._output_limit(max_output_tokens)
        if output_limit:
            payload["max_output_tokens"] = output_limit

        last_response: Optional[httpx.Response] = None
        last_parse_error: Optional[Exception] = None
        timeout = max(30, int(self.settings.llm_request_timeout_seconds or 240))
        async with httpx.AsyncClient(
            timeout=timeout,
            event_hooks={"request": [_provider_request_hook], "response": [_provider_response_hook]},
        ) as client:
            for endpoint in self._endpoint_candidates("responses"):
                candidate = dict(payload)
                response = await client.post(endpoint, headers=headers, json=candidate)
                if response.status_code in {400, 422} and "text" in candidate:
                    candidate.pop("text", None)
                    candidate["instructions"] = f"{system}\n必须只输出合法 JSON，不要使用 Markdown 代码块。"
                    response = await client.post(endpoint, headers=headers, json=candidate)
                if response.status_code in {400, 422} and "temperature" in candidate:
                    candidate.pop("temperature", None)
                    response = await client.post(endpoint, headers=headers, json=candidate)
                if response.status_code in {400, 422} and "reasoning" in candidate:
                    candidate.pop("reasoning", None)
                    response = await client.post(endpoint, headers=headers, json=candidate)
                if response.status_code in {400, 422} and "max_output_tokens" in candidate:
                    candidate.pop("max_output_tokens", None)
                    response = await client.post(endpoint, headers=headers, json=candidate)
                last_response = response
                if response.status_code in ENDPOINT_FALLBACK_STATUSES:
                    continue
                response.raise_for_status()
                try:
                    data = response.json()
                    _record_provider_usage(data)
                    return self._responses_text(data)
                except (TypeError, ValueError, RuntimeError) as exc:
                    last_parse_error = exc
        if last_response is not None and last_response.is_error:
            last_response.raise_for_status()
        if last_parse_error is not None:
            raise RuntimeError("Compatible Responses endpoint returned no usable output text.") from last_parse_error
        raise RuntimeError("No compatible Responses API endpoint was found.")

    @retry(
        wait=wait_exponential(min=1, max=8),
        stop=stop_after_attempt(3),
        retry=retry_if_exception(is_retryable_llm_error),
        reraise=True,
    )
    @_limit_provider_requests
    async def _post_anthropic(
        self,
        system: str,
        user: str,
        temperature: float,
        max_output_tokens: Optional[int] = None,
        stream: bool = False,
    ) -> str:
        headers = self._anthropic_headers()
        payload: Dict[str, Any] = {
            "model": self.model_name,
            "system": system,
            "messages": [{"role": "user", "content": user}],
            "temperature": temperature,
            "max_tokens": self._output_limit(max_output_tokens),
        }
        if stream:
            payload["stream"] = True
        last_response: Optional[httpx.Response] = None
        last_parse_error: Optional[Exception] = None
        timeout = max(30, int(self.settings.llm_request_timeout_seconds or 240))
        async with httpx.AsyncClient(
            timeout=timeout,
            event_hooks={"request": [_provider_request_hook], "response": [_provider_response_hook]},
        ) as client:
            for endpoint in self._anthropic_endpoint_candidates():
                candidate = dict(payload)
                response = await client.post(endpoint, headers=headers, json=candidate)
                if response.status_code in {400, 422} and "stream" in candidate:
                    candidate.pop("stream", None)
                    response = await client.post(endpoint, headers=headers, json=candidate)
                last_response = response
                if response.status_code in ENDPOINT_FALLBACK_STATUSES:
                    continue
                response.raise_for_status()
                try:
                    if candidate.get("stream") and (
                        "text/event-stream" in response.headers.get("content-type", "").lower()
                        or response.text.lstrip().startswith("data:")
                    ):
                        return self._anthropic_stream_text(response.text)
                    data = response.json()
                    _record_provider_usage(data)
                    return self._anthropic_text(data)
                except (TypeError, ValueError, RuntimeError) as exc:
                    last_parse_error = exc
        if last_response is not None and last_response.is_error:
            last_response.raise_for_status()
        if last_parse_error is not None:
            raise RuntimeError("Anthropic endpoint returned no usable message text.") from last_parse_error
        raise RuntimeError("No compatible Anthropic messages endpoint was found.")

    def _output_limit(self, requested: Optional[int]) -> int:
        configured = max(0, int(self.settings.llm_max_output_tokens or 0))
        reserved = max(0, int(self.settings.reserved_output_tokens or 0))
        limits = [limit for limit in (configured, reserved) if limit]
        if requested is not None:
            requested = max(0, int(requested))
            if requested:
                limits.append(requested)
        return min(limits) if limits else 0

    def _endpoint_candidates(self, endpoint: str) -> List[str]:
        base = self.settings.openai_base_url.rstrip("/")
        normalized_endpoint = endpoint.strip("/")
        for known in ("chat/completions", "responses", "embeddings"):
            suffix = f"/{known}"
            if base.lower().endswith(suffix):
                base = base[: -len(suffix)]
                break
        candidates = [f"{base}/{normalized_endpoint}"]
        if not base.lower().endswith("/v1"):
            candidates.append(f"{base}/v1/{normalized_endpoint}")
        return list(dict.fromkeys(candidates))

    def _anthropic_endpoint_candidates(self) -> List[str]:
        base = self.settings.openai_base_url.rstrip("/")
        if base.lower().endswith(("/anthropic/messages", "/v1/messages")):
            return [base]
        for suffix in ("/v1/messages", "/messages"):
            if base.lower().endswith(suffix):
                base = base[: -len(suffix)]
                break
        candidates = [f"{base}/anthropic/messages", f"{base}/messages"]
        if not base.lower().endswith("/v1"):
            candidates.append(f"{base}/v1/messages")
        return list(dict.fromkeys(candidates))

    def _anthropic_headers(self) -> Dict[str, str]:
        headers = self._auth_headers()
        mode = (self.settings.auth_mode or "bearer").strip().lower().replace("-", "_")
        # Native Anthropic requires x-api-key; retain the selected relay header as well.
        if mode != "none" and self.settings.openai_api_key and "x-api-key" not in headers:
            headers["x-api-key"] = self.settings.openai_api_key
        headers["anthropic-version"] = "2023-06-01"
        return headers

    def _auth_headers(self) -> Dict[str, str]:
        mode = (self.settings.auth_mode or "bearer").strip().lower().replace("-", "_")
        headers: Dict[str, str] = {"Content-Type": "application/json"}
        if mode in {"bearer", "both"} and self.settings.openai_api_key:
            headers["Authorization"] = f"Bearer {self.settings.openai_api_key}"
        if mode in {"api_key", "both"} and self.settings.openai_api_key:
            headers["api-key"] = self.settings.openai_api_key
        if mode in {"x_api_key", "both"} and self.settings.openai_api_key:
            headers["x-api-key"] = self.settings.openai_api_key
        return headers

    @staticmethod
    def _anthropic_text(data: Dict[str, Any]) -> str:
        content = data.get("content") or []
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            parts = [
                str(item.get("text") or "")
                for item in content
                if isinstance(item, dict) and item.get("type") in {"text", "output_text"}
            ]
            text = "\n".join(part for part in parts if part)
            if text:
                return text
        raise RuntimeError("Anthropic API returned no text content.")

    @staticmethod
    def _anthropic_stream_text(body: str) -> str:
        parts: List[str] = []
        usage: Dict[str, Any] = {}
        for line in str(body or "").splitlines():
            stripped = line.strip()
            if not stripped.startswith("data:"):
                continue
            raw = stripped[5:].strip()
            if not raw or raw == "[DONE]":
                continue
            try:
                data = json.loads(raw)
            except (TypeError, ValueError):
                continue
            if not isinstance(data, dict):
                continue
            if isinstance(data.get("usage"), dict):
                usage.update(data["usage"])
            if data.get("type") != "content_block_delta":
                continue
            delta = data.get("delta") or {}
            text = delta.get("text") if isinstance(delta, dict) else None
            if isinstance(text, str):
                parts.append(text)
        text = "".join(parts).strip()
        if text:
            if usage:
                _record_provider_usage({"usage": usage})
            return text
        raise RuntimeError("Streaming Anthropic endpoint returned no usable message text.")

    @staticmethod
    def _chat_completion_text(data: Dict[str, Any]) -> str:
        choices = data.get("choices") or []
        if not choices or not isinstance(choices[0], dict):
            raise RuntimeError("Chat Completions API returned no choices.")
        message = choices[0].get("message") or {}
        content = message.get("content") if isinstance(message, dict) else None
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            parts = []
            for item in content:
                if isinstance(item, dict):
                    value = item.get("text") or item.get("content")
                    if isinstance(value, str):
                        parts.append(value)
            if parts:
                return "\n".join(parts)
        raise RuntimeError("Chat Completions API returned no message text.")

    @classmethod
    def _chat_completion_stream_text(cls, body: str) -> str:
        parts: List[str] = []
        usage_data: Optional[Dict[str, Any]] = None
        for line in str(body or "").splitlines():
            stripped = line.strip()
            if not stripped.startswith("data:"):
                continue
            payload = stripped[5:].strip()
            if not payload or payload == "[DONE]":
                continue
            try:
                data = json.loads(payload)
            except (TypeError, ValueError):
                continue
            if isinstance(data.get("usage"), dict):
                usage_data = data
            choices = data.get("choices") or []
            if not choices or not isinstance(choices[0], dict):
                continue
            choice = choices[0]
            delta = choice.get("delta") or choice.get("message") or {}
            content = delta.get("content") if isinstance(delta, dict) else None
            if isinstance(content, str):
                parts.append(content)
            elif isinstance(content, list):
                for item in content:
                    if not isinstance(item, dict):
                        continue
                    value = item.get("text") or item.get("content")
                    if isinstance(value, str):
                        parts.append(value)
        text = "".join(parts)
        if text:
            if usage_data:
                _record_provider_usage(usage_data)
            return text
        raise RuntimeError("Streaming chat endpoint returned no usable message text.")

    @staticmethod
    def _responses_text(data: Dict[str, Any]) -> str:
        direct = data.get("output_text")
        if isinstance(direct, str) and direct.strip():
            return direct
        parts: List[str] = []
        for output in data.get("output", []) or []:
            if not isinstance(output, dict):
                continue
            for content in output.get("content", []) or []:
                if not isinstance(content, dict):
                    continue
                value = content.get("text") or content.get("output_text")
                if isinstance(value, str):
                    parts.append(value)
        if parts:
            return "\n".join(parts)
        choices = data.get("choices") or []
        if choices and isinstance(choices[0], dict):
            message = choices[0].get("message") or {}
            if isinstance(message, dict) and isinstance(message.get("content"), str):
                return message["content"]
        raise RuntimeError("Responses API returned no output text.")

    async def embed(self, texts: List[str]) -> List[List[float]]:
        if self.embedding_backend == "bge_m3":
            try:
                import asyncio

                return await asyncio.to_thread(self._embed_bge, texts)
            except Exception:
                # A local model may be configured but not downloaded yet. Keep the
                # application usable and let the status expose the actual backend.
                return [self._hash_embedding(text) for text in texts]
        if not self.available or self.embedding_backend == "hash_ngram":
            return [self._hash_embedding(text) for text in texts]
        headers = self._auth_headers()
        payload = {"model": self.settings.embedding_model, "input": texts}
        try:
            async with httpx.AsyncClient(
                timeout=120,
                event_hooks={"request": [_provider_request_hook], "response": [_provider_response_hook]},
            ) as client:
                for endpoint in self._endpoint_candidates("embeddings"):
                    response = await client.post(endpoint, headers=headers, json=payload)
                    if response.status_code in ENDPOINT_FALLBACK_STATUSES:
                        continue
                    response.raise_for_status()
                    try:
                        data = response.json()
                        _record_provider_usage(data)
                        vectors = [item["embedding"] for item in data["data"]]
                        if vectors:
                            return vectors
                    except (KeyError, TypeError, ValueError):
                        continue
                raise RuntimeError("No compatible embeddings endpoint was found.")
        except Exception:
            return [self._hash_embedding(text) for text in texts]

    def _fake_response(self, user: str, response_format: Optional[str] = None) -> str:
        if response_format == "json_object":
            return """{
  "summary": "演示模式摘要：系统已根据输入内容提炼主要冲突、人物动机和后续写作线索。",
  "style": {
    "tone": "节奏明快，冲突密集，信息逐层揭露",
    "pacing": "短场景推进，章节末尾保留悬念",
    "sentence": "中短句为主，动作和心理交替",
    "dialogue_ratio": "中等偏高",
    "description_ratio": "适中，服务情节"
  },
  "characters": [],
  "relations": [],
  "facts": [],
  "clues": [],
  "bible": "演示模式创作圣经：主角在高压开局中获得核心线索，围绕身份秘密、阶段升级、势力对抗和真相反转推进。每个大故事承担一次主题兑现，每个小故事完成目标、阻碍、反转和章末钩子。",
  "outline": "演示模式大纲：主角在压力事件中获得目标，围绕升级、误解、对抗和反转逐步推进。",
  "plot_arcs": [
    {
      "arc_type": "major",
      "title": "第一大故事：目标建立与压力升级",
      "chapter_start": 1,
      "chapter_end": 20,
      "goal": "主角获得核心线索并明确长期目标",
      "conflict": "身份秘密、外部追查与资源压力同时逼近",
      "payoff": "完成第一次阶段胜利，并揭开更大真相"
    },
    {
      "arc_type": "minor",
      "title": "旧街小故事：雨夜铜钱",
      "chapter_start": 1,
      "chapter_end": 5,
      "goal": "弄清铜钱为何发光",
      "conflict": "巡夜司搜查与青梅隐瞒",
      "payoff": "找到地宫入口线索"
    }
  ],
  "arc": "第一大故事：目标建立与压力升级",
  "title": "演示章节",
  "brief": "本章建立目标、制造阻碍，并在结尾留下新的选择。",
  "detailed": "开场承接前文压力，中段通过人物互动暴露矛盾，结尾用发现或危机推动下一章。",
  "scenes": [
    {
      "title": "雨夜醒来",
      "pov": "主角",
      "location": "旧街房间",
      "goal": "确认手中线索的来源",
      "obstacle": "外部搜查逼近",
      "conflict": "隐瞒线索与保护身边人的冲突",
      "turn": "铜钱星点亮起",
      "hook": "门外的人提前说出主角的秘密"
    }
  ],
  "content": "夜色压在城上，主角在最后一盏灯下重新整理线索。旧承诺、陌生人的提醒和刚刚出现的证据彼此咬合，让他意识到真正的危险并不在眼前。可门外脚步声已经停下，对方显然比他更早一步知道答案。\\n\\n他没有退路，只能把那封信收进怀里，推门迎上去。",
  "score": 78,
  "issues": ["演示模式未调用真实模型，细节深度有限"],
  "suggestions": ["配置 API Key 后可生成更完整的结构化内容"]
}"""
        preview = user[:240].replace("\n", " ")
        return f"演示模式输出：已接收需求“{preview}...”，请配置 API Key 获得完整 AI 生成结果。"

    def _hash_embedding(self, text: str, dims: int = 384) -> List[float]:
        """Deterministic lexical fallback; unlike the old position hash it is order-stable."""
        vec = [0.0] * dims
        normalized = re.sub(r"\s+", "", (text or "").lower())
        features = re.findall(r"[a-z0-9_]{2,}|[\u4e00-\u9fff]", normalized)
        for token in features:
            grams = [token]
            if re.fullmatch(r"[\u4e00-\u9fff]", token) is None:
                grams.extend(token[index : index + 2] for index in range(max(0, len(token) - 1)))
            for gram in grams:
                digest = hashlib.blake2b(gram.encode("utf-8"), digest_size=8).digest()
                index = int.from_bytes(digest[:4], "big") % dims
                sign = 1.0 if digest[4] % 2 else -1.0
                vec[index] += sign
        norm = sum(value * value for value in vec) ** 0.5 or 1.0
        return [value / norm for value in vec]

    @staticmethod
    def _flag_embedding_available() -> bool:
        try:
            import FlagEmbedding  # type: ignore  # noqa: F401

            return True
        except Exception:
            return False

    def _embed_bge(self, texts: List[str]) -> List[List[float]]:
        if self._bge_model is None:
            from FlagEmbedding import BGEM3FlagModel  # type: ignore

            self._bge_model = BGEM3FlagModel(self.settings.embedding_model_path, use_fp16=False)
        output = self._bge_model.encode(texts, batch_size=8, max_length=2048)
        dense = output.get("dense_vecs") if isinstance(output, dict) else output
        return [list(map(float, vector)) for vector in dense]
