import asyncio

import httpx
import pytest

from backend.app import jobs
from backend.app.llm import (
    ENDPOINT_FALLBACK_STATUSES,
    LLMClient,
    _limit_provider_requests,
    _record_provider_usage,
    is_retryable_llm_error,
    provider_metrics_snapshot,
)
from backend.app.schemas import QualityCheckSchema


def test_llm_status_demo_mode():
    client = LLMClient()
    status = client.status()
    assert "mode" in status
    assert "chat_model" in status


def test_llm_project_model_override_is_reported():
    client = LLMClient("gpt-5.6")

    assert client.model_name == "gpt-5.6"
    assert client.status()["chat_model"] == "gpt-5.6"


@pytest.mark.asyncio
async def test_llm_smoke_test_demo_mode():
    client = LLMClient()
    result = await client.smoke_test()
    assert "ok" in result
    assert "message" in result


@pytest.mark.asyncio
async def test_chat_json_demo_mode_returns_task_fallback():
    client = LLMClient()
    fallback = {"summary": "本地结构化结果", "characters": [{"name": "李珣"}]}

    result = await client.chat_json("system", "user", fallback=fallback)

    assert result == fallback


@pytest.mark.asyncio
async def test_chat_json_rejects_non_object_json(monkeypatch):
    client = LLMClient()
    client.settings.openai_api_key = "test-secret"
    fallback = {"summary": "结构化兜底"}

    async def fake_chat(*_args, **_kwargs):
        return '[{"summary":"数组不是对象"}]'

    monkeypatch.setattr(client, "chat", fake_chat)
    result = await client.chat_json("system", "user", fallback=fallback)

    assert result == fallback


@pytest.mark.asyncio
async def test_chat_structured_demo_mode_validates_fallback():
    client = LLMClient()
    fallback = {
        "score": 82,
        "dimensions": {"coherence": {"score": 82, "comment": "连贯"}},
        "suggestions": ["加强钩子"],
        "market_reference": {"trend_fit_score": 7},  # 额外字段应被保留
    }

    result = await client.chat_structured(
        "system", "user", schema=QualityCheckSchema, fallback=fallback
    )

    assert result["score"] == 82
    assert result["dimensions"]["coherence"]["score"] == 82
    assert result["suggestions"] == ["加强钩子"]
    # extra="allow" 保证 LLM 调用后注入的字段不被 schema 丢弃
    assert result["market_reference"]["trend_fit_score"] == 7


def test_coerce_with_schema_recovers_from_malformed_data():
    fallback = {"score": 60, "suggestions": ["占位建议"]}
    # score 是非法字符串，应回退到 fallback 而非抛错
    result = LLMClient._coerce_with_schema(
        {"score": "不是数字"}, QualityCheckSchema, fallback
    )

    assert result["score"] == 60
    assert result["suggestions"] == ["占位建议"]


def test_compatible_endpoint_candidates_cover_root_and_v1():
    client = LLMClient()
    client.settings.openai_base_url = "https://relay.example"
    assert client._endpoint_candidates("responses") == [
        "https://relay.example/responses",
        "https://relay.example/v1/responses",
    ]
    client.settings.openai_base_url = "https://relay.example/v1/chat/completions"
    assert client._endpoint_candidates("responses") == ["https://relay.example/v1/responses"]


def test_response_parsers_accept_both_openai_wire_shapes():
    response_text = LLMClient._responses_text(
        {"output": [{"type": "message", "content": [{"type": "output_text", "text": "OK"}]}]}
    )
    chat_text = LLMClient._chat_completion_text(
        {"choices": [{"message": {"content": [{"type": "text", "text": "OK"}]}}]}
    )
    assert response_text == "OK"
    assert chat_text == "OK"


def test_stream_parser_joins_sse_delta_content():
    body = "\n".join(
        [
            'data: {"choices":[{"delta":{"content":"前半"}}]}',
            'data: {"choices":[{"delta":{"content":"后半"}}]}',
            "data: [DONE]",
        ]
    )
    assert LLMClient._chat_completion_stream_text(body) == "前半后半"


def test_provider_metrics_accumulate_reported_token_usage():
    before = provider_metrics_snapshot()
    _record_provider_usage(
        {
            "usage": {
                "input_tokens": 120,
                "output_tokens": 45,
                "total_tokens": 165,
                "input_tokens_details": {"cached_tokens": 30},
            }
        }
    )
    after = provider_metrics_snapshot()

    assert after["input_tokens"] - before["input_tokens"] == 120
    assert after["output_tokens"] - before["output_tokens"] == 45
    assert after["total_tokens"] - before["total_tokens"] == 165
    assert after["cached_tokens"] - before["cached_tokens"] == 30
    assert after["token_reporting"] == "provider_reported"


def test_auth_headers_cover_common_relay_modes():
    client = LLMClient()
    client.settings.openai_api_key = "test-secret"

    client.settings.auth_mode = "bearer"
    assert client._auth_headers()["Authorization"] == "Bearer test-secret"

    client.settings.auth_mode = "api_key"
    assert client._auth_headers()["api-key"] == "test-secret"

    client.settings.auth_mode = "x_api_key"
    assert client._auth_headers()["x-api-key"] == "test-secret"

    client.settings.auth_mode = "both"
    headers = client._auth_headers()
    assert {"Authorization", "api-key", "x-api-key"} <= headers.keys()


def test_endpoint_fallback_statuses_include_transient_gateway_errors():
    assert {408, 424, 429, 500, 502, 503, 504, 520, 524, 527} <= ENDPOINT_FALLBACK_STATUSES


def test_read_timeout_is_not_retried_to_avoid_duplicate_generation():
    request = httpx.Request("POST", "https://relay.example/v1/chat/completions")
    assert not is_retryable_llm_error(httpx.ReadTimeout("slow", request=request))


def test_remote_protocol_error_is_retryable_for_unstable_relays():
    assert is_retryable_llm_error(httpx.RemoteProtocolError("incomplete response"))


@pytest.mark.asyncio
async def test_chat_applies_configured_and_task_output_limits(monkeypatch):
    monkeypatch.setattr(LLMClient, "available", property(lambda _self: True))
    client = LLMClient()
    client.settings.openai_api_key = "test-secret"
    client.settings.wire_api = "chat_completions"
    client.settings.llm_max_output_tokens = 3200
    captured = {}

    async def fake_post(payload):
        captured.update(payload)
        return "OK"

    monkeypatch.setattr(client, "_post_chat", fake_post)
    result = await client.chat("system", "user", max_output_tokens=1800)

    assert result == "OK"
    assert captured["max_completion_tokens"] == 1800


@pytest.mark.asyncio
async def test_auto_wire_falls_back_to_responses_on_relay_424(monkeypatch):
    monkeypatch.setattr(LLMClient, "available", property(lambda _self: True))
    client = LLMClient()
    client.settings.openai_api_key = "test-secret"
    client.settings.wire_api = "auto"
    request = httpx.Request("POST", "https://relay.example/v1/chat/completions")
    response = httpx.Response(424, request=request)

    async def failed_chat(_payload):
        raise httpx.HTTPStatusError("dependency failed", request=request, response=response)

    async def working_responses(*_args, **_kwargs):
        return "OK from responses"

    monkeypatch.setattr(client, "_post_chat", failed_chat)
    monkeypatch.setattr(client, "_post_responses", working_responses)

    assert await client.chat("system", "user") == "OK from responses"


@pytest.mark.asyncio
async def test_provider_request_gate_serializes_unstable_relay_calls():
    client = LLMClient()
    client.settings.llm_max_concurrency = 1
    active = 0
    peak = 0

    @_limit_provider_requests
    async def operation():
        nonlocal active, peak
        active += 1
        peak = max(peak, active)
        await asyncio.sleep(0.01)
        active -= 1

    await asyncio.gather(operation(), operation(), operation())

    assert peak == 1


@pytest.mark.asyncio
async def test_provider_request_gate_rechecks_job_cancellation(monkeypatch):
    called = False

    def cancelled():
        raise jobs.JobCancelled("cancelled while waiting")

    monkeypatch.setattr(jobs, "ensure_current_job_active", cancelled)

    @_limit_provider_requests
    async def operation():
        nonlocal called
        called = True

    with pytest.raises(jobs.JobCancelled):
        await operation()

    assert called is False
