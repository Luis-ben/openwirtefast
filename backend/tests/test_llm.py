import pytest

from backend.app.llm import LLMClient
from backend.app.schemas import QualityCheckSchema


def test_llm_status_demo_mode():
    client = LLMClient()
    status = client.status()
    assert "mode" in status
    assert "chat_model" in status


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

