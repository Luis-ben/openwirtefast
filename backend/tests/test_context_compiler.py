import pytest

from backend.app.config import (
    MIN_WRITER_CONTEXT_TOKENS,
    Settings,
    WriterContextConfigError,
    writer_context_token_budget,
)
from backend.app.context_compiler import ContextBudgetExceeded, ContextSection, compile_context, format_evidence_hits


def test_context_compiler_keeps_required_sections_and_reports_truncation():
    result = compile_context(
        [
            ContextSection("章纲", "关键目标与转折", priority=100, required=True),
            ContextSection("低优先级参考", "参考" * 5000, priority=10, max_chars=9000),
        ],
        token_budget=1200,
    )

    assert "【章纲】" in result["text"]
    assert result["estimated_tokens"] <= 1400
    assert result["truncated"] is True
    assert any(item["name"] == "章纲" and item["included"] for item in result["manifest"])


def test_format_evidence_hits_includes_stable_citation():
    value = format_evidence_hits(
        [{"content": "原文证据", "citation": {"chapter_id": 7, "chunk_id": 19}}],
        "B",
    )
    assert "[B1 ch=7 chunk=19]" in value


def test_context_compiler_can_preserve_all_sections_when_auto_compression_is_disabled():
    result = compile_context(
        [
            ContextSection("core", "complete source", priority=100, max_chars=2),
            ContextSection("reference", "all supporting evidence", priority=10, max_chars=2),
        ],
        token_budget=1200,
        auto_compress=False,
    )

    assert "complete source" in result["text"]
    assert "all supporting evidence" in result["text"]
    assert result["truncated"] is False


def test_context_compiler_reports_overflow_when_auto_compression_is_disabled():
    with pytest.raises(ContextBudgetExceeded, match="configured budget"):
        compile_context(
            [ContextSection("reference", "x" * 4000, priority=100)],
            token_budget=1200,
            auto_compress=False,
        )


def test_writer_context_budget_reserves_model_output_and_prompt_overhead():
    settings = Settings(
        model_context_limit=4096,
        reserved_output_tokens=1872,
        writer_context_token_budget=18000,
    )

    assert writer_context_token_budget(settings=settings) == MIN_WRITER_CONTEXT_TOKENS


def test_writer_context_budget_accounts_for_global_system_prompt():
    without_prompt = Settings(
        model_context_limit=8192,
        reserved_output_tokens=256,
        writer_context_token_budget=18000,
    )
    with_prompt = Settings(
        model_context_limit=8192,
        reserved_output_tokens=256,
        writer_context_token_budget=18000,
        system_prompt="rule " * 1000,
    )

    assert writer_context_token_budget(settings=without_prompt) == 6736
    assert writer_context_token_budget(settings=with_prompt) == 5069


def test_writer_context_budget_flags_incompatible_persisted_settings():
    incompatible = Settings(
        model_context_limit=4096,
        reserved_output_tokens=256,
        system_prompt="rule " * 1300,
    )

    with pytest.raises(WriterContextConfigError, match="too little room"):
        writer_context_token_budget(settings=incompatible)
