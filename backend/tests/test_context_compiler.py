from backend.app.context_compiler import ContextSection, compile_context, format_evidence_hits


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
