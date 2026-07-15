import asyncio
import re
from collections import Counter
from dataclasses import asdict, dataclass, replace
from typing import Any, Dict, Iterable, List, Optional, Tuple

import httpx
from sqlmodel import Session, select
from tenacity import RetryError

from .analysis_runs import (
    analysis_result_source,
    complete_analysis_run,
    fail_analysis_run,
    prepare_analysis_run,
    update_analysis_run,
)
from .analyzer_helpers import (
    chunk_text_smart,
    compute_text_hash,
    deduplicate_extractions,
    detect_model_context_window,
    extract_code_level_stats,
    extract_heuristic_hints,
    merge_style_samples,
)
from .book_parser import chunk_text
from .config import get_settings
from .llm import LLMClient
from .models import (
    BookAnalysisReport,
    AnalysisRun,
    Character,
    CharacterLedger,
    Chapter,
    ChapterAnalysis,
    Chunk,
    Clue,
    ClueLedger,
    Fact,
    Relation,
    SourceBook,
    StoryUnitAnalysis,
    StyleProfile,
    VolumeAnalysis,
    now_utc,
)
from .rag import MemoryIndex
from .retrieval import delete_book_fts
from .utils import count_cjk_words, json_dumps, safe_json_loads, to_int, top_keywords


SYSTEM_ANALYST = """你是资深长篇小说主编、网文拆书分析师和创作教练。

核心任务：
1. 先读懂作品：主线欲望、阶段压力、人物选择、情绪体验和主题承诺。
2. 再拆结构：场景目标、冲突、转折、因果链、伏笔投放与回收。
3. 最后转成创作方法：提炼可迁移的写法、节奏、钩子和人物推进模板。

输出要求：
- 少堆术语，多给结论：每条判断都要能回答“作者为什么这么写、读者为什么会继续看”。
- 具体行为：不用"关联/相关"等模糊词，要有谁-对谁-做什么-为什么-结果。
- 原文证据：关键判断引用短证据，不要大段复述原文。
- 可执行模板：技法要能直接套用到下一次写作。
- 保持清爽、精炼、准确；不要为了显得技术化而输出粗糙标签。
- JSON格式输出"""


@dataclass
class AnalysisPlan:
    mode: str
    depth: str
    reason: str
    total_chars: int
    chapter_count: int
    chunk_chars: int
    chunk_overlap: int
    arc_chapters: int
    parallel_chunks: int
    long_context_chars: int


def llm_analysis_status(llm: Any) -> Dict[str, Any]:
    status_method = getattr(llm, "status", None)
    if callable(status_method):
        value = status_method()
        if isinstance(value, dict):
            return value
    settings = getattr(llm, "settings", None)
    return {
        "mode": "api" if getattr(llm, "available", True) else "demo",
        "chat_model": str(getattr(settings, "chat_model", "test-or-custom")),
    }


def finalize_analysis_result(
    session: Session,
    book: SourceBook,
    run: AnalysisRun,
    llm: LLMClient,
    result: Dict[str, Any],
    quality: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    payload = dict(result)
    payload["analysis_run_id"] = run.id
    status = llm_analysis_status(llm)
    calls = status.get("analysis_calls", {}) if isinstance(status.get("analysis_calls"), dict) else {}
    degraded = payload.get("degraded_stages", [])
    degraded = list(degraded) if isinstance(degraded, list) else ([str(degraded)] if degraded else [])
    if int(calls.get("fallback", 0) or 0) > 0:
        degraded.append("llm_local_fallback")
    if int(calls.get("parse_fallback", 0) or 0) > 0:
        degraded.append("llm_json_parse_fallback")
    if degraded:
        payload["degraded_stages"] = list(dict.fromkeys(degraded))
    payload["llm_usage"] = calls
    source = analysis_result_source(status.get("mode", "unknown"), payload.get("degraded_stages"))
    payload["result_source"] = source
    activate_analysis_chapters(session, book.id, run.id)
    complete_analysis_run(
        session,
        run,
        book,
        payload,
        result_source=source,
        quality=quality,
    )
    return payload


def upsert_chapter_analysis_record(
    session: Session,
    run_id: str,
    book_id: int,
    chapter: Chapter,
    data: Dict[str, Any],
    quality: Optional[Dict[str, Any]] = None,
    rendered_summary: Optional[str] = None,
) -> ChapterAnalysis:
    record = session.exec(
        select(ChapterAnalysis).where(
            ChapterAnalysis.run_id == run_id,
            ChapterAnalysis.chapter_index == chapter.chapter_index,
        )
    ).first()
    if record is None:
        record = ChapterAnalysis(
            book_id=book_id,
            run_id=run_id,
            chapter_id=chapter.id,
            chapter_index=chapter.chapter_index,
        )
    record.title = chapter.title
    record.story_summary = _analysis_field_text(data.get("summary") or data.get("chapter_summary"))
    record.protagonist_emotion = _analysis_field_text(
        data.get("protagonist_emotion") or data.get("character_moves")
    )
    record.worldbuilding = _analysis_field_text(data.get("worldbuilding") or data.get("world_rules"))
    record.golden_finger = _analysis_field_text(data.get("golden_finger") or data.get("power_progress"))
    record.author_style = _analysis_field_text(data.get("author_style") or data.get("style"))
    record.skill_json = json_dumps(data.get("reusable_skill", {}))
    record.quality_json = json_dumps(quality or {})
    raw_payload = dict(data)
    if rendered_summary is not None:
        raw_payload["_rendered_summary"] = rendered_summary
    record.raw_json = json_dumps(raw_payload)
    record.updated_at = now_utc()
    session.add(record)
    return record


def activate_analysis_chapters(session: Session, book_id: int, run_id: str) -> None:
    records = session.exec(
        select(ChapterAnalysis).where(
            ChapterAnalysis.book_id == book_id,
            ChapterAnalysis.run_id == run_id,
        )
    ).all()
    by_index = {record.chapter_index: record for record in records}
    chapters = session.exec(select(Chapter).where(Chapter.book_id == book_id)).all()
    for chapter in chapters:
        record = by_index.get(chapter.chapter_index)
        if not record:
            continue
        raw = safe_json_loads(record.raw_json, {})
        chapter.summary = str(raw.get("_rendered_summary") or record.story_summary or "")[:5000]
        chapter.word_count = count_cjk_words(chapter.content or "")
        session.add(chapter)


def _analysis_field_text(value: Any) -> str:
    if isinstance(value, (dict, list)):
        return json_dumps(value)[:5000]
    return str(value or "")[:5000]


def analysis_chunks_for_chapter(
    session: Session,
    *,
    book_id: int,
    run_id: str,
    chapter: Chapter,
    parts: List[str],
    start_index: int,
    summary: str,
) -> List[Chunk]:
    existing = session.exec(
        select(Chunk).where(
            Chunk.book_id == book_id,
            Chunk.analysis_run_id == run_id,
            Chunk.chapter_id == chapter.id,
        )
    ).all()
    by_hash: Dict[str, List[Chunk]] = {}
    for chunk in existing:
        digest = chunk.content_sha256 or compute_text_hash(chunk.content or "")
        by_hash.setdefault(digest, []).append(chunk)

    result: List[Chunk] = []
    for offset, content in enumerate(parts, start=1):
        digest = compute_text_hash(content)
        matches = by_hash.get(digest, [])
        chunk = matches.pop(0) if matches else Chunk(
            book_id=book_id,
            analysis_run_id=run_id,
            chapter_id=chapter.id,
            chunk_index=start_index + offset,
            content=content,
        )
        chunk.chunk_index = start_index + offset
        chunk.summary = _first_line(summary)
        chunk.content_sha256 = digest
        session.add(chunk)
        result.append(chunk)
    return result


def build_analysis_plan(
    chapters: List[Chapter],
    mode: Optional[str] = None,
    depth: Optional[str] = None,
    llm: Optional[LLMClient] = None,
) -> AnalysisPlan:
    """
    智能拆书策略（方案C混合架构）
    - 根据模型上下文窗口动态调整
    - 支持几百万字超大文本
    """
    settings = get_settings()
    requested_mode = _normalize_choice(mode or settings.book_analysis_mode, {"auto", "long_context", "layered", "deep_layered"}, "auto")
    requested_depth = _normalize_choice(depth or settings.book_analysis_depth, {"fast", "standard", "deep"}, "standard")
    total_chars = sum(len(chapter.content or "") for chapter in chapters)
    chapter_count = len(chapters)
    longest_chapter = max((len(chapter.content or "") for chapter in chapters), default=0)

    # 【方案C增强】检测模型上下文窗口
    if llm:
        model_context_size = detect_model_context_window(llm)
    else:
        model_context_size = max(8000, settings.book_analysis_long_context_chars)

    # 决策逻辑
    if requested_mode == "auto":
        if model_context_size >= 100000:  # 长上下文模型
            max_single_pass_chapters = max(1, settings.book_analysis_long_context_max_chapters)
            if total_chars <= model_context_size * 0.6 and chapter_count <= max_single_pass_chapters:
                resolved_mode = "long_context"
                chunk_chars = max(12000, model_context_size // 10)
                reason = f"长上下文模型（{model_context_size // 1000}K），大块处理"
            else:
                resolved_mode = "layered"
                chunk_chars = 4800
                reason = (
                    f"长上下文输入可容纳，但 {chapter_count} 章的结构化输出超过单轮安全预算，分层递归"
                    if total_chars <= model_context_size * 0.6
                    else f"超大文本（{total_chars // 10000}万字），分层递归"
                )
        elif model_context_size >= 30000:  # 中等上下文
            resolved_mode = "layered"
            chunk_chars = 3600
            reason = f"标准分层拆书（模型{model_context_size // 1000}K上下文）"
        else:  # 小上下文模型
            resolved_mode = "layered"
            chunk_chars = 2400
            reason = f"小上下文模型（{model_context_size // 1000}K），细分块处理"
    else:
        resolved_mode = requested_mode
        chunk_chars = settings.book_analysis_chunk_chars
        reason = "使用用户指定的拆书模式。"
        if resolved_mode == "deep_layered":
            chunk_chars = min(chunk_chars, 3600)
            reason = "百万字主编级深拆：章节精读→小故事→分卷→全书总审。"

    # 深度调整
    if requested_depth == "fast":
        chunk_chars = min(chunk_chars, max(3600, settings.book_analysis_chunk_chars))
        chunk_overlap = 120
        arc_chapters = max(20, settings.book_analysis_arc_chapters)
        parallel_chunks = 4
    elif requested_depth == "deep":
        chunk_chars = max(2400, min(chunk_chars, settings.book_analysis_chunk_chars))
        chunk_overlap = 300
        arc_chapters = min(8, settings.book_analysis_arc_chapters)
        parallel_chunks = 2
        if resolved_mode == "deep_layered":
            arc_chapters = 6
            parallel_chunks = 2
    else:  # standard
        chunk_overlap = 200
        arc_chapters = settings.book_analysis_arc_chapters
        parallel_chunks = max(2, settings.book_analysis_parallel_chunks)
        if resolved_mode == "deep_layered":
            arc_chapters = 8

    return AnalysisPlan(
        mode=resolved_mode,
        depth=requested_depth,
        reason=reason,
        total_chars=total_chars,
        chapter_count=chapter_count,
        chunk_chars=max(1200, chunk_chars),
        chunk_overlap=chunk_overlap,
        arc_chapters=max(2, arc_chapters),
        parallel_chunks=parallel_chunks,
        long_context_chars=model_context_size,
    )


def prepare_book_analysis_run(
    book_id: int,
    mode: Optional[str] = None,
    depth: Optional[str] = None,
    run_id: Optional[str] = None,
) -> str:
    llm = LLMClient()
    with session_for_analysis() as session:
        book = session.get(SourceBook, book_id)
        if not book:
            raise ValueError("Book not found.")
        chapters = session.exec(
            select(Chapter).where(Chapter.book_id == book_id).order_by(Chapter.chapter_index)
        ).all()
        plan = build_analysis_plan(chapters, mode=mode, depth=depth, llm=llm)
        run = prepare_analysis_run(session, book, asdict(plan), llm_analysis_status(llm), run_id=run_id)
        return run.id


async def analyze_book(
    book_id: int,
    progress_cb,
    mode: Optional[str] = None,
    depth: Optional[str] = None,
    run_id: Optional[str] = None,
) -> Dict[str, Any]:
    """
    方案C混合拆书引擎
    - Layer 1: 代码预处理（统计、切分、启发式）
    - Layer 2: AI理解层（chunk -> chapter -> arc -> book）
    - Layer 3: RAG持久化（SQL + 向量库）
    """
    llm = LLMClient()
    memory = MemoryIndex(llm)

    with session_for_analysis() as session:
        book = session.get(SourceBook, book_id)
        if not book:
            raise ValueError("Book not found.")

        chapters = session.exec(
            select(Chapter).where(Chapter.book_id == book_id).order_by(Chapter.chapter_index)
        ).all()

        # ═══════════════════════════════════════════════
        # Layer 1: 代码预处理层
        # ═══════════════════════════════════════════════
        progress_cb(2, "分析文本结构...")

        # 1.1 智能策略决策
        plan = build_analysis_plan(chapters, mode=mode, depth=depth, llm=llm)
        run = prepare_analysis_run(session, book, asdict(plan), llm_analysis_status(llm), run_id=run_id)
        update_analysis_run(
            session,
            run,
            stage="structure",
            progress=5,
            checkpoint={
                "analysis_run_id": run.id,
                "total_chapters": len(chapters),
                "completed_chapters": safe_json_loads(run.checkpoint_json, {}).get("completed_chapters", []),
            },
        )
        progress_cb(5, f"策略：{plan.mode} / {plan.depth} - {plan.reason}")

        # 1.2 代码级统计（无AI调用）
        code_stats = extract_code_level_stats(chapters)
        progress_cb(8, f"已分析 {code_stats['total_words']} 字，{code_stats['chapter_count']} 章")

        # 1.3 仅清理当前运行的可重建账本。历史成功版本保持可读。
        reset_analysis_run_memory(session, book_id, run.id)

        if plan.mode == "deep_layered":
            return await analyze_book_deep_layered(
                session=session,
                book=book,
                chapters=chapters,
                code_stats=code_stats,
                plan=plan,
                llm=llm,
                memory=memory,
                progress_cb=progress_cb,
                run=run,
            )

        if plan.mode == "long_context":
            try:
                return await analyze_book_long_context(
                    session=session,
                    book=book,
                    chapters=chapters,
                    code_stats=code_stats,
                    plan=plan,
                    llm=llm,
                    memory=memory,
                    progress_cb=progress_cb,
                    run=run,
                )
            except Exception as exc:
                if not _should_fallback_from_long_context(exc):
                    raise
                plan = replace(
                    plan,
                    mode="layered",
                    chunk_chars=min(plan.chunk_chars, max(2400, get_settings().book_analysis_chunk_chars)),
                    reason=f"长上下文单轮请求失败（{type(exc).__name__}），自动降级为分层分析",
                )
                progress_cb(13, "长上下文请求超时，已自动切换分层拆书")
                run.mode = "layered"
                update_analysis_run(
                    session,
                    run,
                    stage="layered_fallback",
                    progress=13,
                    checkpoint={"long_context_fallback": type(exc).__name__},
                )

        # ═══════════════════════════════════════════════
        # Layer 2: AI理解层
        # ═══════════════════════════════════════════════
        chapter_cards: List[Dict[str, Any]] = []
        style_samples: List[Dict[str, Any]] = []
        all_chunks: List[Chunk] = []
        total = max(1, len(chapters))
        existing_chapters = {
            item.chapter_index: item
            for item in session.exec(
                select(ChapterAnalysis).where(
                    ChapterAnalysis.book_id == book_id,
                    ChapterAnalysis.run_id == run.id,
                )
            ).all()
        }

        progress_cb(10, "开始AI分层拆书...")

        # 2.1 Chunk级并行分析
        for idx, chapter in enumerate(chapters):
            chapter_content = chapter.content or ""

            # 代码切分（智能边界）
            chunks = chunk_text_smart(
                chapter_content,
                max_chars=plan.chunk_chars,
                overlap=plan.chunk_overlap,
                prefer_sentence_boundary=True
            )

            existing_record = existing_chapters.get(chapter.chapter_index)
            cached_card = safe_json_loads(existing_record.raw_json, {}) if existing_record else {}
            if isinstance(cached_card, dict) and cached_card.get("summary"):
                chapter_card = cached_card
                chunk_results = [chapter_card for _ in chunks]
            else:
                heuristic_hints = extract_heuristic_hints(chapter_content, limit=30)
                chunk_results = await analyze_chapter_chunks_v2(
                    llm=llm,
                    chapter=chapter,
                    chunks=chunks,
                    plan=plan,
                    heuristic_hints=heuristic_hints,
                )
                dedup_info = deduplicate_extractions(chunk_results)
                if len(chunk_results) == 1:
                    raw_chapter_card = single_chunk_chapter_card(chapter, chunk_results[0])
                else:
                    raw_chapter_card = await reduce_chapter_card_v2(
                        llm=llm,
                        chapter=chapter,
                        chunk_results=chunk_results,
                        dedup_info=dedup_info,
                        plan=plan,
                    )
                chapter_card = normalize_chapter_card(chapter, raw_chapter_card, chunk_results)

            # 持久化chunks
            for data in chunk_results:
                style_samples.append(data.get("style", {}))
                persist_extractions(
                    session,
                    book_id=book_id,
                    project_id=None,
                    chapter_no=chapter.chapter_index,
                    analysis_run_id=run.id,
                    data=data,
                )

            style_samples.append(chapter_card.get("style", {}))
            rendered_summary = format_chapter_card(chapter, chapter_card)
            chapter.word_count = count_cjk_words(chapter_content)
            session.add(chapter)
            upsert_chapter_analysis_record(
                session,
                run.id,
                book_id,
                chapter,
                chapter_card,
                rendered_summary=rendered_summary,
            )
            all_chunks.extend(
                analysis_chunks_for_chapter(
                    session,
                    book_id=book_id,
                    run_id=run.id,
                    chapter=chapter,
                    parts=chunks,
                    start_index=len(all_chunks),
                    summary=rendered_summary,
                )
            )
            session.commit()

            chapter_cards.append({
                "chapter_index": chapter.chapter_index,
                "title": chapter.title,
                "word_count": chapter.word_count,
                "summary": rendered_summary,
                "card": chapter_card,
            })

            progress_pct = min(75, 10 + int((idx + 1) / total * 65))
            update_analysis_run(
                session,
                run,
                stage="chapters",
                progress=progress_pct,
                checkpoint={
                    "completed_chapters": [item["chapter_index"] for item in chapter_cards],
                    "last_chapter": chapter.chapter_index,
                },
            )
            progress_cb(progress_pct, f"已完成 {idx + 1}/{total} 章 ({chapter.word_count}字)")

        # ═══════════════════════════════════════════════
        # Layer 3: 数据持久化 + RAG索引
        # ═══════════════════════════════════════════════
        progress_cb(78, "构建向量索引...")
        await memory.add_chunks(session, all_chunks)
        prune_book_extractions(session, book_id, analysis_run_id=run.id)

        # 2.3 Arc级递归总结
        progress_cb(82, "合成阶段剧情卡...")
        staged = safe_json_loads(run.result_json, {})
        if isinstance(staged.get("first_level_arcs"), list) and isinstance(staged.get("final_arcs"), list):
            first_level_arcs = staged["first_level_arcs"]
            final_arcs = staged["final_arcs"]
        else:
            first_level_arcs, final_arcs = await synthesize_arc_hierarchy(llm, chapter_cards, plan)
            staged.update({"first_level_arcs": first_level_arcs, "final_arcs": final_arcs})
            run.result_json = json_dumps(staged)
            update_analysis_run(
                session,
                run,
                stage="arcs",
                progress=88,
                checkpoint={"arcs_completed": True},
            )

        # 2.4 Book级报告生成
        progress_cb(90, "生成全书总结...")
        book_prompt = build_book_report_prompt_v2(
            book.title,
            chapter_cards,
            final_arcs,
            code_stats,
            plan
        )
        degraded_stages: List[str] = []
        fallback_report = heuristic_book_report(chapter_cards, first_level_arcs, style_samples, plan)
        staged_report = safe_json_loads(run.result_json, {}).get("book_report_raw")
        if isinstance(staged_report, dict) and staged_report.get("summary"):
            report = staged_report
        elif get_settings().book_analysis_ai_final_report:
            try:
                report = await llm.chat_json(
                    SYSTEM_ANALYST,
                    book_prompt,
                    fallback=fallback_report,
                    temperature=0.2,
                )
            except Exception as exc:
                if not _should_fallback_from_long_context(exc):
                    raise
                report = fallback_report
                degraded_stages.append("book_report_transport_fallback")
        else:
            report = fallback_report
            degraded_stages.append("book_report_local_reduce")
        staged = safe_json_loads(run.result_json, {})
        staged["book_report_raw"] = report
        run.result_json = json_dumps(staged)
        update_analysis_run(
            session,
            run,
            stage="book_report_received",
            progress=94,
            checkpoint={"book_report_received": True},
        )
        if degraded_stages:
            warnings = report.get("analysis_warnings", [])
            warnings = warnings if isinstance(warnings, list) else [str(warnings)]
            warnings.append("章节与阶段由 API 模型分析；全书总报告使用本地确定性归并。")
            report["analysis_warnings"] = warnings

        # 合并文风样本
        merged_style = merge_style_samples(style_samples)
        report_style = report.get("style", {}) if isinstance(report.get("style"), dict) else {}
        report_style.update(merged_style)

        # 保存结果
        summary = str(report.get("summary", ""))
        style_payload = report_style
        style_payload.update(normalize_story_skill_payload(report, chapter_cards, plan))
        style_payload.update({
            "analysis_strategy": asdict(plan),
            "code_stats": code_stats,
            "plot_arcs": report.get("plot_arcs", []),
            "logic_notes": report.get("logic_notes", []),
            "writing_lessons": report.get("writing_lessons", []),
            "arc_summaries": first_level_arcs,
            "final_arc_summaries": final_arcs,
            "degraded_stages": degraded_stages,
        })

        report_record = session.exec(
            select(BookAnalysisReport).where(
                BookAnalysisReport.book_id == book_id,
                BookAnalysisReport.run_id == run.id,
            )
        ).first()
        if report_record is None:
            report_record = BookAnalysisReport(book_id=book_id, run_id=run.id, mode="layered")
        report_record.summary = summary
        report_record.author_style_json = json_dumps(report.get("style", {}))
        report_record.reusable_skill_json = json_dumps(style_payload.get("reusable_skill", {}))
        report_record.quality_json = json_dumps(report.get("quality", {}))
        report_record.raw_json = json_dumps(report)
        report_record.updated_at = now_utc()
        session.add(report_record)
        upsert_style_profile(session, book_id, style_payload, report.get("writing_lessons", []), run_id=run.id)
        session.commit()

        progress_cb(100, f"拆书完成！共 {code_stats['total_words']} 字")

        result = {
            "book_id": book.id,
            "summary": summary,
            "style_profile": style_payload,
            "code_stats": code_stats,
            "analysis_strategy": asdict(plan),
            "degraded_stages": degraded_stages,
        }
        return finalize_analysis_result(session, book, run, llm, result)


async def finalize_layered_from_checkpoint(
    book_id: int,
    progress_cb,
    mode: Optional[str] = None,
    depth: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Finish a layered analysis from committed chapter/chunk artifacts without repeating API calls."""
    with session_for_analysis() as session:
        book = session.get(SourceBook, book_id)
        if not book:
            return None
        chapters = session.exec(
            select(Chapter).where(Chapter.book_id == book_id).order_by(Chapter.chapter_index)
        ).all()
        chunks = session.exec(select(Chunk).where(Chunk.book_id == book_id)).all()
        if not chapters or any(not (chapter.summary or "").strip() for chapter in chapters):
            return None

        rebuilt_artifacts = False
        if not chunks:
            progress_cb(84, "检查点缺少索引，正在从原文重建 RAG 与实体账本")
            rebuilt_artifacts = True
            for chapter in chapters:
                parts = chunk_text_smart(
                    chapter.content or "",
                    max_chars=max(2400, get_settings().book_analysis_chunk_chars),
                    overlap=200,
                    prefer_sentence_boundary=True,
                )
                for content in parts:
                    data = heuristic_chunk_analysis(content)
                    persist_extractions(
                        session,
                        book_id=book_id,
                        project_id=None,
                        chapter_no=chapter.chapter_index,
                        data=data,
                    )
                    chunk_model = Chunk(
                        book_id=book_id,
                        chapter_id=chapter.id,
                        chunk_index=len(chunks) + 1,
                        content=content,
                        summary=_first_line(chapter.summary),
                    )
                    session.add(chunk_model)
                    chunks.append(chunk_model)
            session.commit()
            await MemoryIndex(LLMClient()).add_chunks(session, chunks)
            prune_book_extractions(session, book_id)

        plan = build_analysis_plan(chapters, mode=mode, depth=depth, llm=LLMClient())
        plan = replace(
            plan,
            mode="layered",
            reason="从已提交的章节与 RAG 检查点恢复，末级报告使用本地确定性归并",
        )
        code_stats = extract_code_level_stats(chapters)
        chapter_cards: List[Dict[str, Any]] = []
        for chapter in chapters:
            card = {
                "summary": chapter.summary,
                "chapter_summary": chapter.summary,
                "chapter_role": "推进",
                "beat_sequence": [],
                "character_moves": [],
                "logic_chain": [],
                "open_clues": [],
                "payoffs": [],
            }
            chapter_cards.append(
                {
                    "chapter_index": chapter.chapter_index,
                    "title": chapter.title,
                    "word_count": chapter.word_count,
                    "summary": chapter.summary,
                    "card": card,
                }
            )

        group_size = max(2, plan.arc_chapters)
        first_level_arcs = []
        for index in range(0, len(chapter_cards), group_size):
            group = chapter_cards[index : index + group_size]
            first_level_arcs.append(
                heuristic_arc_card(
                    group,
                    _item_chapter_start(group[0]),
                    _item_chapter_end(group[-1]),
                    level=1,
                )
            )
        final_arcs = first_level_arcs
        degraded_stages = [
            "resume_from_chapter_checkpoint",
            "arc_local_reduce",
            "book_report_local_reduce",
        ]
        if rebuilt_artifacts:
            degraded_stages.extend(["rag_local_rebuild", "entity_local_rebuild"])
        report = heuristic_book_report(chapter_cards, first_level_arcs, [], plan)
        warnings = report.get("analysis_warnings", [])
        warnings = warnings if isinstance(warnings, list) else [str(warnings)]
        warnings.append("已复用 API 章节分析和 RAG 检查点；阶段卡与全书报告由本地确定性归并完成。")
        report["analysis_warnings"] = warnings

        report_style = report.get("style", {}) if isinstance(report.get("style"), dict) else {}
        style_payload = dict(report_style)
        style_payload.update(normalize_story_skill_payload(report, chapter_cards, plan))
        style_payload.update(
            {
                "analysis_strategy": asdict(plan),
                "code_stats": code_stats,
                "plot_arcs": report.get("plot_arcs", []),
                "logic_notes": report.get("logic_notes", []),
                "writing_lessons": report.get("writing_lessons", []),
                "arc_summaries": first_level_arcs,
                "final_arc_summaries": final_arcs,
                "degraded_stages": degraded_stages,
                "analysis_warnings": warnings,
            }
        )

        book.summary = str(report.get("summary", ""))
        book.style_profile_json = json_dumps(style_payload)
        book.status = "analyzed"
        book.chapter_count = len(chapters)
        book.word_count = sum(chapter.word_count for chapter in chapters)
        book.updated_at = now_utc()
        session.add(book)
        upsert_style_profile(session, book_id, style_payload, report.get("writing_lessons", []))
        session.commit()

        progress_cb(100, f"已从检查点完成拆书，共 {book.word_count} 字")
        return {
            "book_id": book.id,
            "summary": book.summary,
            "style_profile": style_payload,
            "code_stats": code_stats,
            "analysis_strategy": asdict(plan),
            "degraded_stages": degraded_stages,
        }


async def analyze_book_long_context(
    session: Session,
    book: SourceBook,
    chapters: List[Chapter],
    code_stats: Dict[str, Any],
    plan: AnalysisPlan,
    llm: LLMClient,
    memory: MemoryIndex,
    progress_cb,
    run: AnalysisRun,
) -> Dict[str, Any]:
    """Analyze a book with one long-context editorial pass, then persist the same artifacts as layered mode."""
    progress_cb(12, "使用长上下文精读整书...")
    source_payload = build_long_context_source(chapters, plan)
    prompt = build_long_context_book_prompt(book.title, source_payload, code_stats, plan)
    staged_result = safe_json_loads(run.result_json, {}).get("long_context_raw")
    if isinstance(staged_result, dict) and staged_result:
        report = staged_result
        progress_cb(20, "复用已完成的长上下文模型结果")
    else:
        report = await llm.chat_json(
            SYSTEM_ANALYST,
            prompt,
            fallback=heuristic_long_context_report(book.title, chapters, code_stats, plan),
            temperature=0.25,
        )
        run.result_json = json_dumps({"long_context_raw": report})
        update_analysis_run(
            session,
            run,
            stage="long_context_received",
            progress=45,
            checkpoint={"long_context_received": True},
        )

    progress_cb(48, "整理长上下文拆书结果...")
    chapter_payloads = _chapter_payload_map(report.get("chapters", []))
    chapter_cards: List[Dict[str, Any]] = []
    for chapter in chapters:
        payload = chapter_payloads.get(chapter.chapter_index, {})
        rendered_summary = format_long_context_chapter_summary(chapter, payload)
        chapter.word_count = count_cjk_words(chapter.content or "")
        session.add(chapter)
        persist_extractions(
            session,
            book_id=book.id,
            project_id=None,
            chapter_no=chapter.chapter_index,
            analysis_run_id=run.id,
            data=payload,
        )
        upsert_chapter_analysis_record(
            session,
            run.id,
            book.id,
            chapter,
            payload,
            rendered_summary=rendered_summary,
        )
        chapter_cards.append(
            {
                "chapter_index": chapter.chapter_index,
                "title": chapter.title,
                "word_count": chapter.word_count,
                "summary": rendered_summary,
                "card": payload,
            }
        )
    session.commit()

    progress_cb(68, "构建长文本RAG索引...")
    chunks: List[Chunk] = []
    for chapter in chapters:
        parts = chunk_text_smart(
            chapter.content or "",
            max_chars=max(2600, min(6000, plan.chunk_chars)),
            overlap=plan.chunk_overlap,
            prefer_sentence_boundary=True,
        )
        chunks.extend(
            analysis_chunks_for_chapter(
                session,
                book_id=book.id,
                run_id=run.id,
                chapter=chapter,
                parts=parts,
                start_index=len(chunks),
                summary=next(
                    (item["summary"] for item in chapter_cards if item["chapter_index"] == chapter.chapter_index),
                    "",
                ),
            )
        )
    session.commit()
    await memory.add_chunks(session, chunks)

    progress_cb(84, "写入人物、伏笔和风格档案...")
    persist_extractions(
        session,
        book_id=book.id,
        project_id=None,
        chapter_no=None,
        analysis_run_id=run.id,
        data=report,
    )
    style_payload = report.get("style", {}) if isinstance(report.get("style"), dict) else {}
    style_payload.update(normalize_story_skill_payload(report, chapter_cards, plan))
    style_payload.update(
        {
            "analysis_strategy": asdict(plan),
            "code_stats": code_stats,
            "long_context": True,
            "structure": report.get("structure", {}),
            "plot_arcs": report.get("plot_arcs", []),
            "logic_notes": report.get("logic_notes", []),
            "writing_lessons": report.get("writing_lessons", []),
            "improvement_notes": report.get("improvement_notes", []),
            "chapter_outline": [
                {
                    "chapter_index": item["chapter_index"],
                    "title": item["title"],
                    "summary": _first_line(item["summary"]),
                }
                for item in chapter_cards
            ],
        }
    )

    summary = str(report.get("summary") or report.get("book_summary") or "")
    upsert_style_profile(session, book.id, style_payload, report.get("writing_lessons", []), run_id=run.id)
    session.commit()

    progress_cb(100, f"长上下文拆书完成！共 {code_stats['total_words']} 字")
    result = {
        "book_id": book.id,
        "summary": summary,
        "style_profile": style_payload,
        "code_stats": code_stats,
        "analysis_strategy": asdict(plan),
    }
    return finalize_analysis_result(session, book, run, llm, result)


async def analyze_book_deep_layered(
    session: Session,
    book: SourceBook,
    chapters: List[Chapter],
    code_stats: Dict[str, Any],
    plan: AnalysisPlan,
    llm: LLMClient,
    memory: MemoryIndex,
    progress_cb,
    run: AnalysisRun,
) -> Dict[str, Any]:
    progress_cb(10, "百万字深拆：章节精读启动...")
    chapter_required_keys = [
        "summary",
        "story",
        "protagonist_emotion",
        "worldbuilding",
        "golden_finger",
        "author_style",
        "reusable_skill",
    ]
    chapter_cards: List[Dict[str, Any]] = []
    all_chunks: List[Chunk] = []
    total = max(1, len(chapters))
    existing_chapters = {
        item.chapter_index: item
        for item in session.exec(
            select(ChapterAnalysis).where(ChapterAnalysis.book_id == book.id, ChapterAnalysis.run_id == run.id)
        ).all()
    }

    for idx, chapter in enumerate(chapters):
        previous_context = "\n".join(_first_line(item.get("summary", "")) for item in chapter_cards[-3:])
        chapter_fallback = heuristic_deep_chapter(chapter)
        chapter_prompt = build_deep_chapter_prompt(
            chapter,
            build_deep_chapter_source(chapter.content or "", plan),
            previous_context,
            extract_heuristic_hints(chapter.content or "", limit=24),
        )
        existing_record = existing_chapters.get(chapter.chapter_index)
        existing_data = safe_json_loads(existing_record.raw_json, {}) if existing_record else {}
        if isinstance(existing_data, dict) and existing_data.get("summary"):
            data = existing_data
            quality = safe_json_loads(existing_record.quality_json, {})
            if not isinstance(quality, dict) or "ok" not in quality:
                quality = analysis_quality_check(data, chapter_required_keys)
        else:
            data = await analyze_deep_chapter(llm, chapter, plan, previous_context)
            quality = analysis_quality_check(data, chapter_required_keys)

        if not quality["ok"] and quality.get("repair_status") not in {"repaired", "deferred"}:
            pending_quality = dict(quality)
            pending_quality.update(
                {
                    "repair_status": "pending",
                    "repair_attempts": int(quality.get("repair_attempts", 0) or 0),
                }
            )
            upsert_chapter_analysis_record(
                session,
                run.id,
                book.id,
                chapter,
                data,
                pending_quality,
                rendered_summary=format_deep_chapter_summary(chapter, data),
            )
            session.commit()
            data, quality = await repair_analysis_resilient(
                llm,
                data,
                pending_quality,
                chapter_prompt,
                chapter_fallback,
                chapter_required_keys,
            )

        rendered_summary = format_deep_chapter_summary(chapter, data)
        chapter.word_count = count_cjk_words(chapter.content or "")
        session.add(chapter)
        persist_extractions(
            session,
            book_id=book.id,
            project_id=None,
            chapter_no=chapter.chapter_index,
            analysis_run_id=run.id,
            data=data,
        )
        upsert_chapter_analysis_record(
            session,
            run.id,
            book.id,
            chapter,
            data,
            quality,
            rendered_summary=rendered_summary,
        )
        parts = chunk_text_smart(
            chapter.content or "",
            max_chars=max(2600, plan.chunk_chars),
            overlap=plan.chunk_overlap,
            prefer_sentence_boundary=True,
        )
        all_chunks.extend(
            analysis_chunks_for_chapter(
                session,
                book_id=book.id,
                run_id=run.id,
                chapter=chapter,
                parts=parts,
                start_index=len(all_chunks),
                summary=rendered_summary,
            )
        )

        chapter_cards.append(
            {
                "chapter_index": chapter.chapter_index,
                "title": chapter.title,
                "word_count": chapter.word_count,
                "summary": rendered_summary,
                "card": data,
                "quality": quality,
            }
        )
        session.commit()
        completed = [item["chapter_index"] for item in chapter_cards]
        update_analysis_run(
            session,
            run,
            stage="chapters",
            progress=min(52, 10 + int((idx + 1) / total * 42)),
            checkpoint={"completed_chapters": completed, "last_chapter": chapter.chapter_index},
        )
        progress_cb(min(52, 10 + int((idx + 1) / total * 42)), f"章节精读 {idx + 1}/{total}")

    progress_cb(55, "百万字深拆：小故事合成...")
    story_units = await synthesize_story_units(llm, session, book.id, chapter_cards, plan, run_id=run.id)

    progress_cb(68, "百万字深拆：分卷/大故事合成...")
    volumes = await synthesize_volume_analyses(llm, session, book.id, story_units, plan, run_id=run.id)

    progress_cb(80, "百万字深拆：全书主编总审...")
    staged_report = safe_json_loads(run.result_json, {}).get("deep_report_raw")
    if isinstance(staged_report, dict) and staged_report.get("summary"):
        report = staged_report
    else:
        report = await synthesize_deep_book_report(llm, book.title, chapter_cards, story_units, volumes, code_stats, plan)
        run.result_json = json_dumps({"deep_report_raw": report})
        update_analysis_run(
            session,
            run,
            stage="book_report_received",
            progress=85,
            checkpoint={"book_report_received": True},
        )
    report_quality = analysis_quality_check(
        report,
        ["summary", "story_overview", "protagonist_emotional_story", "worldbuilding", "golden_finger", "author_style", "reusable_skill"],
    )
    if not report_quality["ok"]:
        report, report_quality = await repair_analysis_resilient(
            llm,
            report,
            report_quality,
            build_deep_book_report_prompt(book.title, story_units, volumes, code_stats, plan),
            heuristic_deep_book_report(book.title, chapter_cards, story_units, volumes, plan),
            ["summary", "story_overview", "protagonist_emotional_story", "worldbuilding", "golden_finger", "author_style", "reusable_skill"],
        )
    run.result_json = json_dumps({"deep_report_raw": report})
    update_analysis_run(
        session,
        run,
        stage="book_report_validated",
        progress=87,
        checkpoint={"book_report_received": True},
        quality=report_quality,
    )

    progress_cb(88, "百万字深拆：写入账本和RAG...")
    await memory.add_chunks(session, all_chunks)
    persist_extractions(
        session,
        book_id=book.id,
        project_id=None,
        chapter_no=None,
        analysis_run_id=run.id,
        data=report,
    )
    persist_editorial_ledgers(session, book.id, report, run_id=run.id)

    story_units_payload = [unit.get("raw", unit) for unit in story_units]
    volumes_payload = [volume.get("raw", volume) for volume in volumes]
    style_payload = dict(report.get("author_style", {})) if isinstance(report.get("author_style"), dict) else {}
    style_payload.update(normalize_story_skill_payload(report, chapter_cards, plan))
    style_payload.update(
        {
            "analysis_strategy": asdict(plan),
            "code_stats": code_stats,
            "deep_layered": True,
            "story_units": story_units_payload,
            "volume_analyses": volumes_payload,
            "arc_summaries": story_units_payload,
            "final_arc_summaries": volumes_payload,
            "plot_arcs": report.get("plot_arcs", []),
            "logic_notes": report.get("logic_notes", []),
            "writing_lessons": report.get("writing_lessons", []),
            "quality": report_quality,
        }
    )

    summary = str(report.get("summary", ""))
    report_record = session.exec(
        select(BookAnalysisReport).where(BookAnalysisReport.book_id == book.id, BookAnalysisReport.run_id == run.id)
    ).first()
    if report_record is None:
        report_record = BookAnalysisReport(
            book_id=book.id,
            run_id=run.id,
            mode="deep_layered",
        )
    report_record.summary = summary
    report_record.story_overview_json = json_dumps(report.get("story_overview", {}))
    report_record.protagonist_emotional_story_json = json_dumps(report.get("protagonist_emotional_story", {}))
    report_record.worldbuilding_json = json_dumps(report.get("worldbuilding", {}))
    report_record.golden_finger_json = json_dumps(report.get("golden_finger", {}))
    report_record.author_style_json = json_dumps(report.get("author_style", {}))
    report_record.reusable_skill_json = json_dumps(report.get("reusable_skill", {}))
    report_record.quality_json = json_dumps(report_quality)
    report_record.raw_json = json_dumps(report)
    report_record.updated_at = now_utc()
    session.add(report_record)
    upsert_style_profile(session, book.id, style_payload, report.get("writing_lessons", []), run_id=run.id)
    session.commit()

    progress_cb(100, f"百万字主编级深拆完成！共 {code_stats['total_words']} 字")
    result = {
        "book_id": book.id,
        "summary": summary,
        "style_profile": style_payload,
        "code_stats": code_stats,
        "analysis_strategy": asdict(plan),
    }
    return finalize_analysis_result(session, book, run, llm, result, quality=report_quality)


async def analyze_deep_chapter(
    llm: LLMClient,
    chapter: Chapter,
    plan: AnalysisPlan,
    previous_context: str,
) -> Dict[str, Any]:
    content = chapter.content or ""
    if len(content) <= max(6000, int(plan.long_context_chars * 0.28)):
        source = build_deep_chapter_source(content, plan)
        prompt = build_deep_chapter_prompt(chapter, source, previous_context, extract_heuristic_hints(content, limit=24))
        return await llm.chat_json(SYSTEM_ANALYST, prompt, fallback=heuristic_deep_chapter(chapter), temperature=0.25)

    parts = chunk_text_smart(content, max_chars=plan.chunk_chars, overlap=plan.chunk_overlap, prefer_sentence_boundary=True)
    part_cards = []
    for index, part in enumerate(parts, start=1):
        prompt = build_chapter_part_prompt(chapter, index, len(parts), part, previous_context)
        card = await llm.chat_json(SYSTEM_ANALYST, prompt, fallback=heuristic_deep_chapter_part(chapter, index, part), temperature=0.2)
        part_cards.append(card)
    prompt = build_deep_chapter_reduce_prompt(chapter, part_cards, previous_context)
    return await llm.chat_json(SYSTEM_ANALYST, prompt, fallback=heuristic_deep_chapter(chapter), temperature=0.25)


async def synthesize_story_units(
    llm: LLMClient,
    session: Session,
    book_id: int,
    chapter_cards: List[Dict[str, Any]],
    plan: AnalysisPlan,
    run_id: str = "",
) -> List[Dict[str, Any]]:
    group_size = max(3, min(10, plan.arc_chapters))
    units: List[Dict[str, Any]] = []
    existing_units = {
        item.unit_index: item
        for item in session.exec(
            select(StoryUnitAnalysis).where(
                StoryUnitAnalysis.book_id == book_id,
                StoryUnitAnalysis.run_id == (run_id or ""),
            )
        ).all()
    }
    for unit_index, group in enumerate([chapter_cards[i : i + group_size] for i in range(0, len(chapter_cards), group_size)], start=1):
        start = to_int(group[0].get("chapter_index"), 1)
        end = to_int(group[-1].get("chapter_index"), start)
        prompt = build_story_unit_prompt(group, unit_index, start, end)
        fallback = heuristic_story_unit(group, unit_index, start, end)
        record = existing_units.get(unit_index)
        cached = safe_json_loads(record.raw_json, {}) if record else {}
        if isinstance(cached, dict) and cached.get("summary"):
            data = cached
            quality = safe_json_loads(record.quality_json, {})
            if not isinstance(quality, dict) or "ok" not in quality:
                quality = analysis_quality_check(data, ["summary", "story_goal", "protagonist_emotion", "worldbuilding", "golden_finger", "reusable_skill"])
        else:
            data = await llm.chat_json(SYSTEM_ANALYST, prompt, fallback=fallback, temperature=0.2)
            quality = analysis_quality_check(data, ["summary", "story_goal", "protagonist_emotion", "worldbuilding", "golden_finger", "reusable_skill"])
            if not quality["ok"]:
                data, quality = await repair_analysis_resilient(
                    llm,
                    data,
                    quality,
                    prompt,
                    fallback,
                    ["summary", "story_goal", "protagonist_emotion", "worldbuilding", "golden_finger", "reusable_skill"],
                )
        data["chapter_start"] = to_int(data.get("chapter_start"), start)
        data["chapter_end"] = to_int(data.get("chapter_end"), end)
        if record is None:
            record = StoryUnitAnalysis(
                book_id=book_id,
                run_id=run_id or "",
                unit_index=unit_index,
            )
        record.chapter_start = start
        record.chapter_end = end
        record.title = str(data.get("title", f"小故事{unit_index}"))
        record.summary = str(data.get("summary", ""))
        record.emotional_story = _analysis_field_text(data.get("protagonist_emotion"))
        record.worldbuilding = _analysis_field_text(data.get("worldbuilding"))
        record.golden_finger = _analysis_field_text(data.get("golden_finger"))
        record.skill_json = json_dumps(data.get("reusable_skill", {}))
        record.quality_json = json_dumps(quality)
        record.raw_json = json_dumps(data)
        record.updated_at = now_utc()
        session.add(record)
        units.append({"unit_index": unit_index, "chapter_start": start, "chapter_end": end, "summary": data.get("summary", ""), "raw": data, "quality": quality})
        session.commit()
        run = session.get(AnalysisRun, run_id) if run_id else None
        if run:
            update_analysis_run(
                session,
                run,
                stage="story_units",
                progress=min(67, 55 + int(unit_index / max(1, len(chapter_cards) / group_size) * 12)),
                checkpoint={"completed_units": [item["unit_index"] for item in units]},
            )
    return units


async def synthesize_volume_analyses(
    llm: LLMClient,
    session: Session,
    book_id: int,
    story_units: List[Dict[str, Any]],
    plan: AnalysisPlan,
    run_id: str = "",
) -> List[Dict[str, Any]]:
    units_per_volume = 4 if plan.depth == "deep" else 5
    volumes: List[Dict[str, Any]] = []
    existing_volumes = {
        item.volume_index: item
        for item in session.exec(
            select(VolumeAnalysis).where(
                VolumeAnalysis.book_id == book_id,
                VolumeAnalysis.run_id == (run_id or ""),
            )
        ).all()
    }
    for volume_index, group in enumerate([story_units[i : i + units_per_volume] for i in range(0, len(story_units), units_per_volume)], start=1):
        start = to_int(group[0].get("chapter_start"), 1)
        end = to_int(group[-1].get("chapter_end"), start)
        prompt = build_volume_prompt(group, volume_index, start, end)
        fallback = heuristic_volume(group, volume_index, start, end)
        record = existing_volumes.get(volume_index)
        cached = safe_json_loads(record.raw_json, {}) if record else {}
        if isinstance(cached, dict) and cached.get("summary"):
            data = cached
            quality = safe_json_loads(record.quality_json, {})
            if not isinstance(quality, dict) or "ok" not in quality:
                quality = analysis_quality_check(data, ["summary", "protagonist_arc", "world_arc", "golden_finger_arc", "reusable_skill"])
        else:
            data = await llm.chat_json(SYSTEM_ANALYST, prompt, fallback=fallback, temperature=0.2)
            quality = analysis_quality_check(data, ["summary", "protagonist_arc", "world_arc", "golden_finger_arc", "reusable_skill"])
            if not quality["ok"]:
                data, quality = await repair_analysis_resilient(
                    llm,
                    data,
                    quality,
                    prompt,
                    fallback,
                    ["summary", "protagonist_arc", "world_arc", "golden_finger_arc", "reusable_skill"],
                )
        if record is None:
            record = VolumeAnalysis(
                book_id=book_id,
                run_id=run_id or "",
                volume_index=volume_index,
            )
        record.chapter_start = start
        record.chapter_end = end
        record.title = str(data.get("title", f"分卷{volume_index}"))
        record.summary = str(data.get("summary", ""))
        record.protagonist_arc = _analysis_field_text(data.get("protagonist_arc"))
        record.world_arc = _analysis_field_text(data.get("world_arc"))
        record.golden_finger_arc = _analysis_field_text(data.get("golden_finger_arc"))
        record.skill_json = json_dumps(data.get("reusable_skill", {}))
        record.quality_json = json_dumps(quality)
        record.raw_json = json_dumps(data)
        record.updated_at = now_utc()
        session.add(record)
        volumes.append({"volume_index": volume_index, "chapter_start": start, "chapter_end": end, "summary": data.get("summary", ""), "raw": data, "quality": quality})
        session.commit()
        run = session.get(AnalysisRun, run_id) if run_id else None
        if run:
            update_analysis_run(
                session,
                run,
                stage="volumes",
                progress=min(79, 68 + volume_index * 2),
                checkpoint={"completed_volumes": [item["volume_index"] for item in volumes]},
            )
    return volumes


async def synthesize_deep_book_report(
    llm: LLMClient,
    title: str,
    chapter_cards: List[Dict[str, Any]],
    story_units: List[Dict[str, Any]],
    volumes: List[Dict[str, Any]],
    code_stats: Dict[str, Any],
    plan: AnalysisPlan,
) -> Dict[str, Any]:
    prompt = build_deep_book_report_prompt(title, story_units, volumes, code_stats, plan)
    fallback = heuristic_deep_book_report(title, chapter_cards, story_units, volumes, plan)
    return await llm.chat_json(SYSTEM_ANALYST, prompt, fallback=fallback, temperature=0.25)


def build_deep_chapter_source(content: str, plan: AnalysisPlan) -> str:
    max_chars = max(6000, min(int(plan.long_context_chars * 0.28), 18000))
    return _chapter_excerpt(content, max_chars)


def build_deep_chapter_prompt(
    chapter: Chapter,
    source: str,
    previous_context: str,
    hints: Dict[str, Any],
) -> str:
    return f"""请精读这一章，输出 JSON。不要做粗糙标签抽取，要回答这章在“百万字长篇”里承担什么功能。

必须分析：
1. 这章讲了什么故事。
2. 主角情感故事发生了什么变化。
3. 世界观透露了什么规则/势力/日常质感。
4. 金手指/核心能力/特殊资源如何出现、限制或推动剧情。
5. 作者文风有什么可学写法。
6. 提炼成本章可复用 skill。

上一段上下文摘要：
{previous_context or "无"}

代码候选信息，仅供校验：
- 人物候选：{", ".join(hints.get("character_hints", [])[:12])}
- 关键词：{", ".join(hints.get("keyword_hints", [])[:16])}

输出格式：
{{
  "summary": "本章故事摘要，写清目标-阻碍-转折-结果，120-240字",
  "story": {{"goal":"本章目标","conflict":"阻碍","turn":"转折","outcome":"结果","chapter_function":"本章在长篇里的功能"}},
  "protagonist_emotion": "主角情绪/关系/内在需求如何变化",
  "worldbuilding": "本章透露的世界观、势力、规则、生活质感",
  "golden_finger": "金手指/核心能力/特殊资源的规则、限制、代价、爽点功能；没有则写不明显",
  "author_style": "本章文风判断：叙述、对话、节奏、描写、章尾钩子",
  "key_events": ["具体事件"],
  "characters": [{{"name":"人物","role":"定位","motivation":"动机","state":"章末状态","notes":"证据"}}],
  "relations": [{{"source":"人物A","target":"人物B","type":"关系变化","evidence":"短证据"}}],
  "facts": [{{"type":"世界观/人物/因果/金手指/时间线","content":"事实","evidence":"短证据"}}],
  "clues": [{{"content":"伏笔","payoff_hint":"回收方向","evidence":"短证据"}}],
  "reusable_skill": {{
    "name": "本章可复用写法",
    "use_when": "适用场景",
    "steps": ["步骤1","步骤2","步骤3"],
    "prompt_template": "可直接复用的创作提示词",
    "avoid": ["常见错误"]
  }},
  "roughness": ["本章粗糙点/空泛处/可改进处"],
  "evidence": ["支撑关键判断的短证据"]
}}

章节：第{chapter.chapter_index}章《{chapter.title}》

【原文】
{source}"""


def build_chapter_part_prompt(chapter: Chapter, part_index: int, part_count: int, source: str, previous_context: str) -> str:
    return f"""这一章过长，先精读第 {part_index}/{part_count} 段，输出 JSON。只分析本段，不要冒充整章结论。
字段：summary、key_events、protagonist_emotion、worldbuilding、golden_finger、author_style、characters、facts、clues、evidence、roughness。
上一章/前文摘要：{previous_context or "无"}
章节：第{chapter.chapter_index}章《{chapter.title}》
原文片段：
{source}"""


def build_deep_chapter_reduce_prompt(chapter: Chapter, part_cards: List[Dict[str, Any]], previous_context: str) -> str:
    return f"""请把同一章的多个片段分析合成完整章节精读卡，输出 JSON，字段必须与章节精读一致。
重点：讲了什么故事、主角情感故事、世界观、金手指、作者文风、可复用skill。
上一段上下文：{previous_context or "无"}
章节：第{chapter.chapter_index}章《{chapter.title}》
片段卡：
{_compact_json(part_cards, max_chars=26000)}"""


def build_story_unit_prompt(group: List[Dict[str, Any]], unit_index: int, start: int, end: int) -> str:
    return f"""请把第 {start}-{end} 章合成一个“小故事单元”拆书卡，输出 JSON。
必须回答：这几章讲了什么小故事、主角情感故事如何推进、世界观如何展开、金手指如何升级/受限、作者用了什么结构skill。
输出字段：
{{
  "title": "小故事标题",
  "chapter_start": {start},
  "chapter_end": {end},
  "summary": "小故事摘要，目标-阻碍-转折-兑现，180-320字",
  "story_goal": "小故事目标",
  "protagonist_emotion": "主角情感线推进",
  "worldbuilding": "世界观推进",
  "golden_finger": "金手指推进",
  "payoffs": ["兑现"],
  "open_clues": ["未回收伏笔"],
  "roughness": ["粗糙点"],
  "reusable_skill": {{"name":"小故事skill","use_when":"适用场景","steps":["步骤"],"prompt_template":"模板","avoid":["避坑"]}},
  "evidence": ["短证据"]
}}
章节卡：
{_compact_json(group, max_chars=26000)}"""


def build_volume_prompt(group: List[Dict[str, Any]], volume_index: int, start: int, end: int) -> str:
    return f"""请把第 {start}-{end} 章的小故事单元合成“分卷/大故事”分析，输出 JSON。
重点：大故事讲了什么、主角情感弧、世界观层级、金手指成长路径、作者文风和结构skill。
输出字段：
{{
  "title": "分卷标题",
  "summary": "分卷总结，260-520字",
  "protagonist_arc": "主角情感/关系/内在需求变化",
  "world_arc": "世界观从局部到更大秩序的展开",
  "golden_finger_arc": "金手指规则、限制、升级、代价",
  "style_arc": "作者在本卷的节奏、对话、描写、钩子",
  "payoffs": ["阶段兑现"],
  "open_clues": ["后续悬念"],
  "roughness": ["粗糙点"],
  "reusable_skill": {{"name":"分卷skill","use_when":"适用场景","steps":["步骤"],"prompt_template":"模板","avoid":["避坑"]}}
}}
小故事卡：
{_compact_json(group, max_chars=28000)}"""


def build_deep_book_report_prompt(
    title: str,
    story_units: List[Dict[str, Any]],
    volumes: List[Dict[str, Any]],
    code_stats: Dict[str, Any],
    plan: AnalysisPlan,
) -> str:
    return f"""请作为资深长篇小说主编，基于多轮分层拆书结果做全书总审，输出 JSON。
这不是标签抽取。必须严格回答用户关心的核心：
1. 这本书讲了什么故事。
2. 主角情感故事是什么。
3. 应该/实际是什么样子的世界观。
4. 采取了什么金手指，规则、限制、代价和爽点功能是什么。
5. 作者文风是什么。
6. 最后提炼成可复用 skill。

输出字段：
{{
  "summary": "全书主编总结，400-800字",
  "story_overview": {{"what_story":"故事主线","story_type":"类型","core_conflict":"核心冲突","reader_promise":"读者承诺"}},
  "protagonist_emotional_story": {{"protagonist":"主角","outer_goal":"外在目标","inner_need":"内在需求","emotional_arc":"情感弧","key_relationships":["关系"],"turning_points":["转折"]}},
  "worldbuilding": {{"world_type":"世界类型","rules":["规则"],"power_structure":"势力结构","daily_texture":"日常质感","freshness":"新鲜点","risks":["风险"]}},
  "golden_finger": {{"name":"金手指","trigger":"触发","rules":["规则"],"costs":["代价"],"growth_path":"成长路径","story_function":"故事功能"}},
  "author_style": {{"voice":"文风一句话","narration":"叙述","dialogue":"对话","pacing":"节奏","description":"描写","signature_moves":["标志写法"]}},
  "reusable_skill": {{"name":"skill名称","use_when":"使用场景","steps":["步骤"],"prompt_template":"提示词模板","avoid":["避坑"]}},
  "characters": [{{"name":"人物","role":"定位","desire":"欲望","emotional_arc":"情感弧","relationships":["关系"],"evidence":["证据"]}}],
  "clue_ledger": [{{"clue":"伏笔","introduced_chapter":1,"payoff_chapter":null,"status":"open/resolved","setup":"设置","payoff":"回收","evidence":["证据"]}}],
  "plot_arcs": ["主要剧情线"],
  "logic_notes": ["因果/设定/时间线"],
  "writing_lessons": ["可迁移写法"],
  "roughness": ["全书粗糙点和修正建议"]
}}

统计：{json_dumps(code_stats)}
策略：{asdict(plan)}
小故事单元：
{_compact_json(story_units, max_chars=36000)}
分卷分析：
{_compact_json(volumes, max_chars=36000)}
书名：{title}"""


def analysis_quality_check(data: Dict[str, Any], required_keys: List[str]) -> Dict[str, Any]:
    issues: List[str] = []
    if not isinstance(data, dict):
        return {"ok": False, "score": 0, "issues": ["输出不是JSON对象"]}
    for key in required_keys:
        value = data.get(key)
        if value in (None, "", [], {}):
            issues.append(f"缺少 {key}")
    text = json_dumps(data)
    vague = ["相关", "一定程度", "比较", "可能", "有所体现", "待模型判断"]
    vague_hits = sum(text.count(item) for item in vague)
    placeholder_hits = sum(text.count(item) for item in ["待模型", "待分析", "兜底分析", "兜底小故事", "兜底分卷"])
    if len(text) < 260:
        issues.append("分析过短")
    if vague_hits >= 8:
        issues.append("空泛词过多")
    if placeholder_hits >= 2:
        issues.append("模型占位内容过多")
    evidence = data.get("evidence") or data.get("facts") or data.get("clue_ledger")
    if not evidence:
        issues.append("缺少证据或事实支撑")
    score = max(0, 100 - len(issues) * 18 - vague_hits * 2 - min(30, placeholder_hits * 6))
    return {"ok": score >= 70 and len(issues) <= 1, "score": score, "issues": issues}


async def repair_analysis_once(
    llm: LLMClient,
    data: Dict[str, Any],
    quality: Dict[str, Any],
    original_prompt: str,
    fallback: Dict[str, Any],
) -> Dict[str, Any]:
    prompt = f"""上一次拆书输出质量不合格，请修复为更具体、证据更明确的 JSON。
问题：{json_dumps(quality)}
上次输出：{_compact_json(data, max_chars=12000)}
原任务：{_trim(original_prompt, 12000)}
要求：补齐缺失字段，减少空泛词，必须写清故事、主角情感、世界观、金手指、文风、skill。"""
    return await llm.chat_json(SYSTEM_ANALYST, prompt, fallback=fallback, temperature=0.2)


async def repair_analysis_resilient(
    llm: LLMClient,
    data: Dict[str, Any],
    quality: Dict[str, Any],
    original_prompt: str,
    fallback: Dict[str, Any],
    required_keys: List[str],
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    attempts = int(quality.get("repair_attempts", 0) or 0) + 1
    try:
        repaired = await repair_analysis_once(llm, data, quality, original_prompt, fallback)
    except (httpx.HTTPError, RetryError) as exc:
        if _same_analysis_payload(data, fallback):
            raise
        error_text = str(exc)
        if isinstance(exc, httpx.HTTPStatusError):
            error_text = f"HTTP {exc.response.status_code}: {error_text}"
        deferred = dict(quality)
        deferred.update(
            {
                "repair_status": "deferred",
                "repair_attempts": attempts,
                "repair_error": _trim(error_text, 500),
            }
        )
        return data, deferred

    if _same_analysis_payload(repaired, fallback):
        deferred = dict(quality)
        deferred.update(
            {
                "repair_status": "deferred",
                "repair_attempts": attempts,
                "repair_error": "修复响应无法解析，已保留模型初稿。",
            }
        )
        return data, deferred

    repaired_quality = analysis_quality_check(repaired, required_keys)
    original_score = int(quality.get("score", 0) or 0)
    if int(repaired_quality.get("score", 0) or 0) < original_score:
        deferred = dict(quality)
        deferred.update(
            {
                "repair_status": "deferred",
                "repair_attempts": attempts,
                "repair_error": "修复稿质量分倒退，已保留模型初稿。",
            }
        )
        return data, deferred
    repaired_quality.update(
        {
            "repair_status": "repaired" if repaired_quality["ok"] else "deferred",
            "repair_attempts": attempts,
        }
    )
    return repaired, repaired_quality


def _same_analysis_payload(data: Any, fallback: Dict[str, Any]) -> bool:
    if not isinstance(data, dict):
        return False
    comparable = {key: value for key, value in data.items() if not str(key).startswith("_")}
    return comparable == fallback


def persist_editorial_ledgers(
    session: Session,
    book_id: int,
    report: Dict[str, Any],
    run_id: str = "",
) -> None:
    for model in (CharacterLedger, ClueLedger):
        existing = session.exec(
            select(model).where(model.book_id == book_id, model.run_id == (run_id or ""))
        ).all()
        for record in existing:
            session.delete(record)
    for item in report.get("characters", []) or []:
        if not isinstance(item, dict):
            continue
        name = clean_character_name(str(item.get("name", "")))
        if not name:
            continue
        session.add(
            CharacterLedger(
                book_id=book_id,
                run_id=run_id or "",
                name=name,
                role=str(item.get("role", "")),
                desire=str(item.get("desire") or item.get("motivation") or ""),
                emotional_arc=str(item.get("emotional_arc", "")),
                relationships_json=json_dumps(item.get("relationships", [])),
                evidence_json=json_dumps(item.get("evidence", [])),
                raw_json=json_dumps(item),
            )
        )
    for item in report.get("clue_ledger", []) or report.get("clues", []) or []:
        if not isinstance(item, dict):
            continue
        clue = str(item.get("clue") or item.get("content") or "").strip()
        if not clue:
            continue
        session.add(
            ClueLedger(
                book_id=book_id,
                run_id=run_id or "",
                clue=clue[:260],
                introduced_chapter=to_int(item.get("introduced_chapter"), 0) or None,
                payoff_chapter=to_int(item.get("payoff_chapter") or item.get("resolved_chapter"), 0) or None,
                status=str(item.get("status", "open")),
                setup=str(item.get("setup", "")),
                payoff=str(item.get("payoff") or item.get("payoff_hint") or ""),
                evidence_json=json_dumps(item.get("evidence", [])),
                raw_json=json_dumps(item),
            )
        )
    session.commit()


def format_deep_chapter_summary(chapter: Chapter, data: Dict[str, Any]) -> str:
    lines = [
        f"第{chapter.chapter_index}章《{chapter.title}》",
        f"故事：{data.get('summary', '')}",
        f"主角情感：{data.get('protagonist_emotion', '')}",
        f"世界观：{data.get('worldbuilding', '')}",
        f"金手指：{data.get('golden_finger', '')}",
        f"文风：{data.get('author_style', '')}",
    ]
    skill = data.get("reusable_skill", {})
    if isinstance(skill, dict) and skill.get("name"):
        lines.append(f"Skill：{skill.get('name')} - {'；'.join(_as_text_list(skill.get('steps', []), limit=4))}")
    roughness = _as_text_list(data.get("roughness", []), limit=4)
    if roughness:
        lines.append("粗糙点：" + "；".join(roughness))
    return "\n".join([line for line in lines if line and not line.endswith("：")])[:5000]


def heuristic_deep_chapter(chapter: Chapter) -> Dict[str, Any]:
    text = " ".join((chapter.content or "").split())
    keywords = meaningful_keywords([text], limit=6)
    return {
        "summary": _trim(text, 220) or "待分析章节。",
        "story": {
            "goal": "待模型精读确认",
            "conflict": "待模型精读确认",
            "turn": "待模型精读确认",
            "outcome": "待模型精读确认",
            "chapter_function": "章节推进",
        },
        "protagonist_emotion": "待模型精读确认主角情感变化。",
        "worldbuilding": "待模型精读确认世界观规则。",
        "golden_finger": "待模型精读确认金手指或核心能力。",
        "author_style": "待模型精读确认作者文风。",
        "key_events": keywords,
        "characters": extract_character_mentions(text, limit=6),
        "facts": [{"type": "关键词", "content": item, "evidence": item} for item in keywords],
        "clues": [],
        "reusable_skill": {
            "name": "章节目标推进法",
            "use_when": "需要把章节写清楚时使用",
            "steps": ["明确目标", "制造阻碍", "给出转折", "留下下一步"],
            "prompt_template": "请按目标-阻碍-转折-结果写一章，并补充情感线、世界观、金手指和文风。",
            "avoid": ["只写事件不写情绪", "只给设定不让设定推动剧情"],
        },
        "roughness": ["兜底分析，需真实模型精读"],
        "evidence": keywords,
    }


def heuristic_deep_chapter_part(chapter: Chapter, part_index: int, content: str) -> Dict[str, Any]:
    data = heuristic_deep_chapter(chapter)
    data["summary"] = f"第{part_index}段：" + _trim(" ".join(content.split()), 180)
    return data


def heuristic_story_unit(group: List[Dict[str, Any]], unit_index: int, start: int, end: int) -> Dict[str, Any]:
    summary = "；".join(_first_line(str(item.get("summary", ""))) for item in group[:8])
    return {
        "title": f"第{unit_index}个小故事",
        "chapter_start": start,
        "chapter_end": end,
        "summary": _trim(summary, 360),
        "story_goal": "待模型确认小故事目标",
        "protagonist_emotion": "待模型确认情感推进",
        "worldbuilding": "待模型确认世界观推进",
        "golden_finger": "待模型确认金手指推进",
        "payoffs": [],
        "open_clues": [],
        "roughness": ["兜底小故事分析"],
        "reusable_skill": {
            "name": "小故事闭环法",
            "use_when": "3-8章需要形成阶段闭环时",
            "steps": ["设置小目标", "连续加压", "局部兑现", "保留大钩子"],
            "prompt_template": "请把这组章节设计成小故事闭环。",
            "avoid": ["只有事件堆叠，没有阶段兑现"],
        },
        "evidence": [],
    }


def heuristic_volume(group: List[Dict[str, Any]], volume_index: int, start: int, end: int) -> Dict[str, Any]:
    summary = "；".join(_first_line(str(item.get("summary", ""))) for item in group)
    return {
        "title": f"第{volume_index}卷",
        "summary": _trim(summary, 520),
        "protagonist_arc": "待模型确认分卷主角弧",
        "world_arc": "待模型确认分卷世界观",
        "golden_finger_arc": "待模型确认金手指成长",
        "style_arc": "待模型确认文风",
        "payoffs": [],
        "open_clues": [],
        "roughness": ["兜底分卷分析"],
        "reusable_skill": {
            "name": "分卷升级法",
            "use_when": "20-40章需要形成大故事推进时",
            "steps": ["扩大目标", "揭示更大规则", "升级能力限制", "完成阶段兑现"],
            "prompt_template": "请把多个小故事合成一卷大故事。",
            "avoid": ["卷内目标漂移"],
        },
    }


def heuristic_deep_book_report(
    title: str,
    chapter_cards: List[Dict[str, Any]],
    story_units: List[Dict[str, Any]],
    volumes: List[Dict[str, Any]],
    plan: AnalysisPlan,
) -> Dict[str, Any]:
    summary = "；".join(_first_line(str(volume.get("summary", ""))) for volume in volumes) or "；".join(
        _first_line(str(item.get("summary", ""))) for item in story_units
    )
    report = {
        "summary": _trim(summary, 800) or f"{title} 的百万字深拆兜底报告。",
        "story_overview": {
            "what_story": _trim(summary, 360) or "待模型确认故事主线",
            "story_type": "待模型确认",
            "core_conflict": "待模型确认",
            "reader_promise": "待模型确认",
        },
        "protagonist_emotional_story": {
            "protagonist": "待模型确认",
            "outer_goal": "待模型确认",
            "inner_need": "待模型确认",
            "emotional_arc": "待模型确认",
            "key_relationships": [],
            "turning_points": [],
        },
        "worldbuilding": {
            "world_type": "待模型确认",
            "rules": [],
            "power_structure": "待模型确认",
            "daily_texture": "待模型确认",
            "freshness": "待模型确认",
            "risks": [],
        },
        "golden_finger": {
            "name": "待模型确认",
            "trigger": "待模型确认",
            "rules": [],
            "costs": [],
            "growth_path": "待模型确认",
            "story_function": "待模型确认",
        },
        "author_style": {
            "voice": "待模型确认",
            "narration": "待模型确认",
            "dialogue": "待模型确认",
            "pacing": "待模型确认",
            "description": "待模型确认",
            "signature_moves": [],
        },
        "reusable_skill": {
            "name": "百万字分层拆书转创作法",
            "use_when": "从长篇参考书提炼原创写作方法",
            "steps": ["章节精读", "小故事闭环", "分卷升级", "全书总审", "转成skill"],
            "prompt_template": "请按故事、情感线、世界观、金手指、文风、skill拆解长篇小说。",
            "avoid": ["用RAG替代分析", "只做标签抽取", "不检查证据"],
        },
        "characters": [],
        "clue_ledger": [],
        "plot_arcs": [str(item.get("summary", "")) for item in story_units[:8]],
        "logic_notes": ["兜底报告需要真实模型补充因果链"],
        "writing_lessons": ["多轮分层比单次长文本更适合百万字小说"],
        "roughness": ["兜底报告，真实质量取决于模型配置"],
    }
    return report


async def analyze_chapter_chunks_v2(
    llm: LLMClient,
    chapter: Chapter,
    chunks: List[str],
    plan: AnalysisPlan,
    heuristic_hints: Dict[str, Any],
) -> List[Dict[str, Any]]:
    """
    Chunk级AI分析（方案C：注入代码启发式提示）
    """
    semaphore = asyncio.Semaphore(plan.parallel_chunks)

    async def run_one(chunk_index: int, content: str) -> Dict[str, Any]:
        async with semaphore:
            prompt = build_chunk_prompt_v2(
                chapter,
                chunk_index,
                len(chunks),
                content,
                heuristic_hints
            )
            try:
                return await llm.chat_json(
                    SYSTEM_ANALYST,
                    prompt,
                    fallback=heuristic_chunk_analysis(content),
                    temperature=0.2,
                )
            except Exception:
                return heuristic_chunk_analysis(content)

    tasks = [run_one(index + 1, chunk) for index, chunk in enumerate(chunks)]
    return list(await asyncio.gather(*tasks))


def build_chunk_prompt_v2(
    chapter: Chapter,
    chunk_index: int,
    chunk_count: int,
    content: str,
    heuristic_hints: Dict[str, Any]
) -> str:
    """
    增强的chunk分析prompt：注入代码启发式候选
    """
    char_hints = heuristic_hints.get("character_hints", [])[:10]
    keyword_hints = heuristic_hints.get("keyword_hints", [])[:15]

    hints_section = ""
    if char_hints or keyword_hints:
        hints_section = f"""
代码已识别候选信息（供参考，需AI精炼）：
- 人物候选：{', '.join(char_hints) if char_hints else '无'}
- 关键词：{', '.join(keyword_hints) if keyword_hints else '无'}
"""

    return f"""分析以下小说片段，按Story Grid方法提取场景结构和可学技法。

【分析要求】
1. 场景结构：Goal目标-Conflict冲突-Outcome结果（每个场景必有）
2. 因果链：标注cause原因→effect结果，不用"关联"等模糊词
3. 人物行动：谁-对谁-做什么-为什么-结果-证据（具体行为）
4. 钩子爽点：标注类型（悬念/反转/爽点/情绪奖励/伏笔）
5. 可学技法：提取可复用的写作模式（带实例）
{hints_section}
【输出格式】
{{
  "summary": "场景摘要（60-120字）：目标→冲突→结果",

  "scene_analysis": {{
    "unit_type": "scene或sequel（scene=目标驱动推进单元Goal-Conflict-Outcome；sequel=情绪缓冲单元Reaction反应-Dilemma两难-Decision决定。网文爽点回味多为sequel）",
    "goal": "主角/场景目标（想要什么）",
    "conflict": "阻碍/对抗力量（谁/什么阻止）",
    "outcome": "结果（成功/失败/意外转折）",
    "reaction": "（sequel单元）情绪反应：角色对上一场景结果的感受",
    "dilemma": "（sequel单元）面临的两难选择",
    "decision": "（sequel单元）做出的决定，引出下一个scene目标",
    "turning_point": "转折点（如果有）",
    "value_shift": "价值变化（从X状态→Y状态，如：安全→危险/无知→知情）"
  }},

  "causal_chain": [
    {{
      "sequence": 1,
      "cause": "触发原因（前置事件）",
      "actor": "行动者",
      "action": "具体行为",
      "target": "作用对象",
      "reason": "动机",
      "effect": "直接结果",
      "consequence": "后续影响",
      "evidence": "原文证据（简短引用）"
    }}
  ],

  "characters": [
    {{
      "name": "人物名",
      "goal_in_scene": "本场景目标",
      "actions": ["具体行为1", "具体行为2"],
      "state_before": "场景前状态",
      "state_after": "场景后状态",
      "arc_progress": "人物弧光进展"
    }}
  ],

  "interactions": [
    {{
      "actor": "人物A",
      "action": "对B做的具体行为",
      "target": "人物B",
      "response": "B的反应",
      "relationship_change": "关系变化（从X→Y）",
      "evidence": "原文证据"
    }}
  ],

  "hooks_payoffs": [
    {{
      "type": "悬念/反转/爽点/情绪奖励/伏笔",
      "content": "具体内容",
      "setup_method": "如何设置",
      "payoff_timing": "回收时机（立即/延后/未回收）",
      "reader_impact": "读者情绪影响"
    }}
  ],

  "technique_templates": [
    {{
      "name": "技法名称",
      "pattern": "可复用模式（如：困境→尝试→失败→反思→新尝试）",
      "example_from_text": "本文实例",
      "how_to_replicate": "下次怎么套用",
      "when_to_use": "适用场景"
    }}
  ],

  "writing_craft": {{
    "opening": "开场手法（如何切入）",
    "pacing": "节奏控制（快慢变化）",
    "dialogue": "对话特点（功能/风格）",
    "description": "描写手法（感官/细节）",
    "sentence_rhythm": "句式节奏（长短/停顿）"
  }},

  "diagnosis": {{
    "strengths": ["本段优点（可学习）"],
    "issues": ["本段问题（可改进）"],
    "learnings": ["关键学习点"],
    "next_time": ["下次写作可套用的具体做法"]
  }}
}}

章节：第{chapter.chapter_index}章《{chapter.title}》
片段：{chunk_index}/{chunk_count}

【原文】
{content}"""


async def reduce_chapter_card_v2(
    llm: LLMClient,
    chapter: Chapter,
    chunk_results: List[Dict[str, Any]],
    dedup_info: Dict[str, Any],
    plan: AnalysisPlan,
) -> Dict[str, Any]:
    """
    章节级聚合（方案C：使用代码去重信息）
    """
    chunk_payload = _compact_json(
        [
            {
                "index": index + 1,
                "summary": item.get("summary", ""),
                "events": item.get("events", []),
                "characters": item.get("characters", []),
                "facts": item.get("facts", []),
                "clues": item.get("clues", []),
                "style": item.get("style", {}),
            }
            for index, item in enumerate(chunk_results)
        ],
        max_chars=18000 if plan.depth == "deep" else 12000,
    )

    dedup_summary = f"""
去重统计：{dedup_info.get('unique_character_count', 0)} 个独立人物，{dedup_info.get('unique_fact_count', 0)} 条事实，{dedup_info.get('unique_relation_count', 0)} 对关系。
请基于此进行智能合并，避免重复。
"""

    prompt = f"""合并同章节的片段分析，输出章节级拆书卡。

【合并要求】
1. 场景序列：按时间顺序整理Goal→Conflict→Outcome
2. 因果链：连接各片段的cause-effect，形成完整链条
3. 人物弧光：追踪人物状态变化（开始→过程→结束）
4. 钩子回收：标注哪些钩子已回收、哪些延后
5. 章节功能：本章在全书的作用（开局/推进/转折/爽点/铺垫）
{dedup_summary}

【输出格式】
{{
  "chapter_summary": "本章剧情（100-200字）：Goal→Conflict→Outcome",

  "scene_sequence": [
    {{
      "scene_num": 1,
      "unit_type": "Scene或Sequel（Scene=目标-冲突-结果的推进单元；Sequel=反应-斟酌-决定的缓冲/爽点回味单元）",
      "location": "场景地点",
      "goal": "场景目标（Scene）/ 面临的两难（Sequel的dilemma）",
      "conflict": "冲突（Scene）/ 情绪反应（Sequel的reaction）",
      "outcome": "结果（Scene）/ 做出的决定（Sequel的decision）",
      "pov_character": "POV人物",
      "value_shift": "价值变化"
    }}
  ],

  "causal_chain": [
    {{
      "event": "事件",
      "cause": "原因（可追溯到上一事件）",
      "effect": "结果（引发下一事件）",
      "actors": ["相关人物"],
      "evidence": "原文证据"
    }}
  ],

  "character_arcs": [
    {{
      "name": "人物",
      "want": "本章想要什么",
      "need": "真正需要什么（如果不同）",
      "actions": ["关键行动"],
      "state_change": "状态变化（从X→Y）",
      "arc_phase": "处于弧光哪个阶段"
    }}
  ],

  "relationships": [
    {{
      "between": ["人物A", "人物B"],
      "before": "本章前关系",
      "after": "本章后关系",
      "key_interactions": ["关键互动"],
      "conflict_or_bond": "冲突/联结点"
    }}
  ],

  "hooks_payoffs": [
    {{
      "type": "类型",
      "content": "内容",
      "status": "已回收/延后/新设置",
      "setup_location": "设置位置",
      "payoff_location": "回收位置（如果已回收）"
    }}
  ],

  "chapter_function": {{
    "role": "开局/推进/转折/爽点/铺垫/收尾",
    "story_level": "大故事/中故事/小故事",
    "tension_level": "张力等级（1-10）",
    "reader_emotion": "读者情绪（期待/紧张/满足/悬念）"
  }},

  "technique_patterns": [
    {{
      "pattern": "本章使用的写作模式",
      "effectiveness": "效果如何",
      "replicable": "是否可复用"
    }}
  ],

  "diagnosis": {{
    "chapter_strengths": ["本章优点"],
    "chapter_issues": ["本章问题"],
    "pacing_notes": "节奏评价",
    "suggestions": ["改进建议"]
  }}
}}

【片段分析数据】
{chunk_payload}"""

    return await llm.chat_json(
        SYSTEM_ANALYST,
        prompt,
        fallback=heuristic_chapter_card(chapter, chunk_results),
        temperature=0.2,
    )


def single_chunk_chapter_card(chapter: Chapter, chunk: Dict[str, Any]) -> Dict[str, Any]:
    scene = chunk.get("scene_analysis", {}) if isinstance(chunk.get("scene_analysis"), dict) else {}
    return {
        "chapter_summary": str(chunk.get("summary", "")),
        "scene_sequence": [scene] if scene else [],
        "causal_chain": chunk.get("causal_chain", []),
        "character_arcs": chunk.get("characters", []),
        "relationships": chunk.get("interactions", chunk.get("relations", [])),
        "hooks_payoffs": chunk.get("hooks_payoffs", chunk.get("clues", [])),
        "chapter_function": {
            "role": "推进",
            "story_level": "章节",
            "tension_level": 5,
            "reader_emotion": scene.get("value_shift", "") if scene else "",
        },
        "technique_patterns": chunk.get("technique_templates", []),
        "diagnosis": chunk.get("diagnosis", {}),
        "style": chunk.get("style", chunk.get("writing_craft", {})),
    }


def normalize_chapter_card(
    chapter: Chapter,
    card: Dict[str, Any],
    chunk_results: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """Bridge the detailed chapter schema to the canonical fields used by reducers and reports."""
    normalized = dict(card or {})
    fallback = heuristic_chapter_card(chapter, chunk_results)
    chapter_function = normalized.get("chapter_function", {})
    if not isinstance(chapter_function, dict):
        chapter_function = {}
    summary = str(
        normalized.get("summary")
        or normalized.get("chapter_summary")
        or fallback.get("chapter_summary")
        or ""
    )
    scenes = normalized.get("beat_sequence") or normalized.get("scene_sequence") or []
    character_moves = normalized.get("character_moves") or normalized.get("character_arcs") or []
    logic_chain = normalized.get("logic_chain") or normalized.get("causal_chain") or []
    hooks = normalized.get("hooks_payoffs") or []
    open_clues = normalized.get("open_clues") or [
        item for item in hooks
        if isinstance(item, dict) and not any(word in str(item.get("status", "")) for word in ("已回收", "兑现", "payoff"))
    ]
    payoffs = normalized.get("payoffs") or [
        item for item in hooks
        if isinstance(item, dict) and any(word in str(item.get("status", "")) for word in ("已回收", "兑现", "payoff"))
    ]
    normalized.update(
        {
            "summary": summary,
            "chapter_summary": summary,
            "chapter_role": str(normalized.get("chapter_role") or chapter_function.get("role") or "推进"),
            "beat_sequence": scenes,
            "character_moves": character_moves,
            "logic_chain": logic_chain,
            "open_clues": open_clues,
            "payoffs": payoffs,
            "style": normalized.get("style") or normalized.get("writing_craft") or {},
        }
    )
    return normalized


def build_book_report_prompt_v2(
    title: str,
    chapter_cards: List[Dict[str, Any]],
    arc_cards: List[Dict[str, Any]],
    code_stats: Dict[str, Any],
    plan: AnalysisPlan,
) -> str:
    """
    全书报告prompt（方案C：注入代码统计）
    """
    arc_payload = _compact_json(arc_cards, max_chars=28000)
    chapter_lines = [
        f"第{item['chapter_index']}章《{item['title']}》：{_first_line(str(item.get('summary', '')))}"
        for item in chapter_cards
    ]
    chapter_catalog = balanced_excerpt(chapter_lines, max_chars=14000)

    stats_section = f"""
代码层统计：
- 总字数：{code_stats.get('total_words', 0)}
- 章节数：{code_stats.get('chapter_count', 0)}
- 平均章长：{code_stats.get('avg_chapter_words', 0)} 字
- 平均句长：{code_stats.get('avg_sentence_length', 0)} 字
- 对话密度：{code_stats.get('dialogue_density', 0)}
- 对话占比：{code_stats.get('estimated_dialogue_ratio', 0) * 100:.1f}%
"""

    return f"""请基于分层拆书结果生成全书拆书报告，输出 JSON。
分析模式：{plan.mode} / {plan.depth}

{stats_section}

要求：
1. 先按阶段理解全书，再总结主线结构，不要只看前半部。
2. 明确人物弧、主线/副线、伏笔闭环、因果逻辑和文风策略。
3. 输出的是原创写作参考，不要仿写原书表达。

输出格式：
{{
  "summary": "全书总结，覆盖开端、中段、后段和结局/最新进展",
  "story_overview": {{
    "what_story": "这本书到底讲了什么故事，用主线欲望+关键阻碍+最终/阶段兑现说明",
    "story_type": "故事类型/题材定位",
    "core_conflict": "最核心的冲突",
    "reader_promise": "它承诺给读者的爽点、情绪或主题"
  }},
  "protagonist_emotional_story": {{
    "protagonist": "主角名",
    "outer_goal": "外在目标",
    "inner_need": "内在缺口/情感需求",
    "emotional_arc": "主角从什么情绪/状态走向什么状态",
    "key_relationships": ["影响主角情感线的人物关系"],
    "turning_points": ["情感线关键转折"]
  }},
  "worldbuilding": {{
    "world_type": "世界观类型",
    "rules": ["世界运行规则"],
    "power_structure": "势力/阶层/秩序",
    "daily_texture": "日常质感和生活细节",
    "freshness": "世界观新鲜点",
    "risks": ["世界观粗糙或不自洽处"]
  }},
  "golden_finger": {{
    "name": "金手指/核心能力/外挂/系统/特殊资源",
    "trigger": "如何获得或触发",
    "rules": ["使用规则"],
    "costs": ["代价/限制"],
    "growth_path": "升级路径",
    "story_function": "它如何推动剧情和爽点"
  }},
  "author_style": {{
    "voice": "作者文风一句话判断",
    "narration": "叙述方式",
    "dialogue": "对话习惯",
    "pacing": "节奏习惯",
    "description": "描写习惯",
    "signature_moves": ["作者最常用的写法"]
  }},
  "reusable_skill": {{
    "name": "可复用写作skill名称",
    "use_when": "什么时候使用",
    "steps": ["步骤1", "步骤2", "步骤3"],
    "prompt_template": "下次创作可直接使用的提示词/方法模板",
    "avoid": ["使用时要避开的错误"]
  }},
  "style": {{
    "tone": "整体语气",
    "pacing": "节奏",
    "sentence": "句式",
    "dialogue_ratio": "对话比例",
    "description_ratio": "描写比例",
    "hooks": ["常用钩子"],
    "conflicts": ["冲突类型"],
    "reader_rewards": ["爽点/期待感"]
  }},
  "plot_arcs": ["主要剧情线和阶段结构"],
  "logic_notes": ["因果、时间线、设定约束、伏笔回收方式"],
  "writing_lessons": ["可学习的高层写作方法"]
}}

书名：{title}

阶段拆书卡：
{arc_payload}

章节目录摘要（长书会保留首尾和等距章节，阶段卡覆盖全书）：
{chapter_catalog}"""


def build_long_context_source(chapters: List[Chapter], plan: AnalysisPlan) -> str:
    budget = max(12000, int(plan.long_context_chars * 0.58))
    total_chars = sum(len(chapter.content or "") for chapter in chapters)
    if total_chars <= budget:
        return "\n\n".join(
            f"【第{chapter.chapter_index}章《{chapter.title}》】\n{chapter.content or ''}"
            for chapter in chapters
        )

    per_chapter = max(900, budget // max(1, len(chapters)))
    return "\n\n".join(
        f"【第{chapter.chapter_index}章《{chapter.title}》】\n{_chapter_excerpt(chapter.content or '', per_chapter)}"
        for chapter in chapters
    )


def build_long_context_book_prompt(
    title: str,
    source_payload: str,
    code_stats: Dict[str, Any],
    plan: AnalysisPlan,
) -> str:
    stats_section = f"""
代码层统计（只作为辅助，不要替代阅读判断）：
- 总字数：{code_stats.get('total_words', 0)}
- 章节数：{code_stats.get('chapter_count', 0)}
- 平均章长：{code_stats.get('avg_chapter_words', 0)} 字
- 平均句长：{code_stats.get('avg_sentence_length', 0)} 字
- 对话占比：{code_stats.get('estimated_dialogue_ratio', 0) * 100:.1f}%
"""

    return f"""请用长上下文方式精读这本小说，输出清爽、准确、可执行的 JSON 拆书报告。

你的工作方式：
1. 先把它当作完整作品读，判断读者体验、主线欲望、阶段压力和主题承诺。
2. 再拆章节和阶段，不要把每个字段写成空泛标签。
3. 只提炼能帮助原创写作的结构和方法，不仿写、不复述长段原文。
4. 如果原文信息不足，明确写“不确定”，不要编造。

分析模式：{plan.mode} / {plan.depth}
书名：{title}

{stats_section}

输出格式：
{{
  "summary": "全书精读总结，覆盖开端、中段、后段和结局/最新进展，300-600字",
  "story_overview": {{
    "what_story": "这本书到底讲了什么故事，用主线欲望+关键阻碍+最终/阶段兑现说明",
    "story_type": "故事类型/题材定位",
    "core_conflict": "最核心的冲突",
    "reader_promise": "它承诺给读者的爽点、情绪或主题"
  }},
  "protagonist_emotional_story": {{
    "protagonist": "主角名",
    "outer_goal": "外在目标",
    "inner_need": "内在缺口/情感需求",
    "emotional_arc": "主角从什么情绪/状态走向什么状态",
    "key_relationships": ["影响主角情感线的人物关系"],
    "turning_points": ["情感线关键转折"]
  }},
  "worldbuilding": {{
    "world_type": "世界观类型",
    "rules": ["世界运行规则"],
    "power_structure": "势力/阶层/秩序",
    "daily_texture": "日常质感和生活细节",
    "freshness": "世界观新鲜点",
    "risks": ["世界观粗糙或不自洽处"]
  }},
  "golden_finger": {{
    "name": "金手指/核心能力/外挂/系统/特殊资源",
    "trigger": "如何获得或触发",
    "rules": ["使用规则"],
    "costs": ["代价/限制"],
    "growth_path": "升级路径",
    "story_function": "它如何推动剧情和爽点"
  }},
  "author_style": {{
    "voice": "作者文风一句话判断",
    "narration": "叙述方式",
    "dialogue": "对话习惯",
    "pacing": "节奏习惯",
    "description": "描写习惯",
    "signature_moves": ["作者最常用的写法"]
  }},
  "reader_experience": {{
    "core_hook": "读者为什么会继续看",
    "emotional_curve": "情绪曲线如何变化",
    "refreshing_points": ["清爽/高级/有效的写法"],
    "rough_points": ["显得粗糙、套路或拖沓的地方"]
  }},
  "structure": {{
    "main_desire": "主角或作品的核心欲望",
    "pressure_engine": "持续制造压力的机制",
    "stage_design": ["阶段1：目标-阻碍-兑现", "阶段2：目标-阻碍-兑现"],
    "theme_promise": "作品承诺给读者的主题和情绪"
  }},
  "chapters": [
    {{
      "chapter_index": 1,
      "title": "章节名",
      "summary": "本章发生了什么，重点写目标-冲突-结果，80-180字",
      "chapter_role": "本章在全书中的功能",
      "key_events": ["具体事件"],
      "character_moves": ["谁做了什么，状态如何变化"],
      "logic_chain": ["原因->行动->结果"],
      "open_clues": ["未回收伏笔"],
      "payoffs": ["本章兑现"],
      "craft_notes": ["可学习写法"],
      "characters": [{{"name":"人物","role":"定位","motivation":"动机","state":"章末状态","notes":"证据或说明"}}],
      "relations": [{{"source":"人物A","target":"人物B","type":"关系变化","evidence":"短证据"}}],
      "facts": [{{"type":"设定/人物/因果/时间线","content":"事实","evidence":"短证据"}}],
      "clues": [{{"content":"伏笔","payoff_hint":"可能回收方向"}}]
    }}
  ],
  "plot_arcs": [
    {{"title":"阶段/故事线","chapter_start":1,"chapter_end":10,"goal":"目标","conflict":"阻碍","payoff":"兑现","craft":"结构写法"}}
  ],
  "characters": [{{"name":"人物","role":"定位","motivation":"核心动机","state":"阶段状态","notes":"人物弧判断"}}],
  "relations": [{{"source":"人物A","target":"人物B","type":"关系","evidence":"短证据"}}],
  "facts": [{{"type":"设定/因果/时间线","content":"关键事实","evidence":"短证据"}}],
  "clues": [{{"content":"长线伏笔","payoff_hint":"回收方向"}}],
  "style": {{
    "tone": "整体语气",
    "pacing": "节奏",
    "sentence": "句式",
    "dialogue_ratio": "对话比例判断",
    "description_ratio": "描写比例判断",
    "hooks": ["常用钩子"],
    "conflicts": ["冲突类型"],
    "reader_rewards": ["读者奖励"]
  }},
  "reusable_skill": {{
    "name": "可复用写作skill名称",
    "use_when": "什么时候使用",
    "steps": ["步骤1", "步骤2", "步骤3"],
    "prompt_template": "下次创作可直接使用的提示词/方法模板",
    "avoid": ["使用时要避开的错误"]
  }},
  "logic_notes": ["因果、时间线、设定约束、伏笔回收方式"],
  "writing_lessons": ["能直接迁移到原创项目的写法"],
  "improvement_notes": ["如果要写得更清爽、更高级，应改进什么"]
}}

【原文/长上下文材料】
{source_payload}"""


def heuristic_long_context_report(
    title: str,
    chapters: List[Chapter],
    code_stats: Dict[str, Any],
    plan: AnalysisPlan,
) -> Dict[str, Any]:
    chapter_cards = [
        {
            "chapter_index": chapter.chapter_index,
            "title": chapter.title,
            "word_count": count_cjk_words(chapter.content or ""),
            "summary": _trim(" ".join((chapter.content or "").split()), 220),
            "card": {},
        }
        for chapter in chapters
    ]
    first_level_arcs = [
        heuristic_arc_card(
            chapter_cards[index : index + max(1, plan.arc_chapters)],
            chapter_cards[index]["chapter_index"],
            chapter_cards[min(len(chapter_cards) - 1, index + max(1, plan.arc_chapters) - 1)]["chapter_index"],
            level=1,
        )
        for index in range(0, len(chapter_cards), max(1, plan.arc_chapters))
    ]
    report = heuristic_book_report(chapter_cards, first_level_arcs, [], plan)
    report.update(
        {
            "summary": report.get("summary") or f"{title} 的长上下文兜底拆书摘要。",
            "reader_experience": {
                "core_hook": "演示/兜底模式下只能依据文本统计和章节摘录判断。",
                "emotional_curve": "需要真实长上下文模型进一步判断。",
                "refreshing_points": [],
                "rough_points": ["未调用真实模型，分析深度有限"],
            },
            "structure": {
                "main_desire": "待模型精读确认",
                "pressure_engine": "待模型精读确认",
                "stage_design": [item.get("summary", "") for item in first_level_arcs[:6]],
                "theme_promise": "待模型精读确认",
            },
            "chapters": [
                {
                    "chapter_index": item["chapter_index"],
                    "title": item["title"],
                    "summary": item["summary"],
                    "chapter_role": "兜底章节摘要",
                    "key_events": [],
                    "character_moves": [],
                    "logic_chain": [],
                    "open_clues": [],
                    "payoffs": [],
                    "craft_notes": [],
                }
                for item in chapter_cards
            ],
        }
    )
    return report


def normalize_story_skill_payload(
    report: Dict[str, Any],
    chapter_cards: List[Dict[str, Any]],
    plan: AnalysisPlan,
) -> Dict[str, Any]:
    """Normalize the editorial core card the user cares about most."""
    summaries = [str(item.get("summary", "")) for item in chapter_cards if item.get("summary")]
    first_summary = _first_line("\n".join(summaries[:3])) or "待模型补充。"
    final_summary = _first_line("\n".join(summaries[-3:])) or first_summary
    keywords = meaningful_keywords(summaries, limit=8)
    warnings: List[str] = []

    def record(key: str, fallback: Dict[str, Any]) -> Dict[str, Any]:
        value = report.get(key)
        if isinstance(value, dict) and any(str(item).strip() for item in value.values()):
            return value
        warnings.append(f"{key} 缺失或为空，已使用兜底结构。")
        return fallback

    story_overview = record(
        "story_overview",
        {
            "what_story": str(report.get("summary") or f"故事从 {first_summary} 推进到 {final_summary}。"),
            "story_type": "待模型判断",
            "core_conflict": "待模型判断",
            "reader_promise": "待模型判断",
        },
    )
    protagonist_emotional_story = record(
        "protagonist_emotional_story",
        {
            "protagonist": "待模型判断",
            "outer_goal": "待模型判断",
            "inner_need": "待模型判断",
            "emotional_arc": "待模型判断主角从何种状态走向何种状态。",
            "key_relationships": [],
            "turning_points": [],
        },
    )
    worldbuilding = record(
        "worldbuilding",
        {
            "world_type": "待模型判断",
            "rules": [],
            "power_structure": "待模型判断",
            "daily_texture": "待模型判断",
            "freshness": "待模型判断",
            "risks": [],
        },
    )
    golden_finger = record(
        "golden_finger",
        {
            "name": "待模型判断",
            "trigger": "待模型判断",
            "rules": [],
            "costs": [],
            "growth_path": "待模型判断",
            "story_function": "待模型判断",
        },
    )
    author_style = record(
        "author_style",
        {
            "voice": _style_voice(report),
            "narration": "待模型判断",
            "dialogue": str((report.get("style") or {}).get("dialogue_ratio", "")) if isinstance(report.get("style"), dict) else "",
            "pacing": str((report.get("style") or {}).get("pacing", "")) if isinstance(report.get("style"), dict) else "",
            "description": str((report.get("style") or {}).get("description_ratio", "")) if isinstance(report.get("style"), dict) else "",
            "signature_moves": _as_text_list((report.get("style") or {}).get("hooks", []), limit=6)
            if isinstance(report.get("style"), dict)
            else [],
        },
    )
    reusable_skill = record(
        "reusable_skill",
        {
            "name": "长篇小说阶段推进拆书法",
            "use_when": "需要把参考小说拆成原创写作方法时使用。",
            "steps": [
                "先确认故事讲了什么、主角要什么、读者等什么。",
                "再拆世界规则、金手指限制、阶段压力和伏笔兑现。",
                "最后把作者文风转成可复用步骤，避免照搬原文表达。",
            ],
            "prompt_template": "请按故事主线、主角情感线、世界观、金手指、作者文风、可复用skill拆解这段长篇小说，并指出粗糙点和可迁移写法。",
            "avoid": ["只列标签不解释原因", "脱离原文编造设定", "把局部片段误判成全书规律"],
        },
    )

    return {
        "story_overview": story_overview,
        "protagonist_emotional_story": protagonist_emotional_story,
        "worldbuilding": worldbuilding,
        "golden_finger": golden_finger,
        "author_style": author_style,
        "reusable_skill": reusable_skill,
        "analysis_warnings": warnings,
        "analysis_keywords": keywords,
        "million_word_strategy": {
            "engine": "ai_multi_pass_layered",
            "primary": "多轮AI分层精读",
            "rag_role": "用于证据检索、人物/伏笔/设定回查，不替代主分析",
            "mode": plan.mode,
            "depth": plan.depth,
        },
    }


def _style_voice(report: Dict[str, Any]) -> str:
    style = report.get("style", {})
    if isinstance(style, dict):
        parts = [
            str(style.get("tone", "")),
            str(style.get("pacing", "")),
            str(style.get("sentence", "")),
        ]
        voice = "；".join(item for item in parts if item)
        if voice:
            return voice
    return "待模型判断"


def format_long_context_chapter_summary(chapter: Chapter, payload: Dict[str, Any]) -> str:
    if not payload:
        return "\n".join(
            [
                f"第{chapter.chapter_index}章《{chapter.title}》",
                f"摘要：{_trim(' '.join((chapter.content or '').split()), 260)}",
                "结构功能：待长上下文模型补充",
            ]
        )
    lines = [
        f"第{chapter.chapter_index}章《{payload.get('title') or chapter.title}》",
        f"摘要：{payload.get('summary', '')}",
        f"结构功能：{payload.get('chapter_role', '')}",
    ]
    for label, key in [
        ("关键事件", "key_events"),
        ("人物推进", "character_moves"),
        ("因果链", "logic_chain"),
        ("开放伏笔", "open_clues"),
        ("兑现", "payoffs"),
        ("可学写法", "craft_notes"),
    ]:
        values = _as_text_list(payload.get(key, []), limit=6)
        if values:
            lines.append(f"{label}：" + "；".join(values))
    return "\n".join([line for line in lines if line and not line.endswith("：")])[:5000]


def _chapter_payload_map(items: Any) -> Dict[int, Dict[str, Any]]:
    mapped: Dict[int, Dict[str, Any]] = {}
    if not isinstance(items, list):
        return mapped
    for fallback_index, item in enumerate(items, start=1):
        if not isinstance(item, dict):
            continue
        chapter_index = to_int(
            item.get("chapter_index") or item.get("chapter_no") or item.get("index"),
            fallback_index,
        )
        mapped[chapter_index] = item
    return mapped


def _chapter_excerpt(text: str, limit: int) -> str:
    cleaned = text.strip()
    if len(cleaned) <= limit:
        return cleaned
    head_len = max(260, int(limit * 0.45))
    tail_len = max(260, int(limit * 0.35))
    middle_len = max(120, limit - head_len - tail_len - 80)
    middle_start = max(0, len(cleaned) // 2 - middle_len // 2)
    return "\n".join(
        [
            cleaned[:head_len],
            "【中段节选】",
            cleaned[middle_start : middle_start + middle_len],
            "【末段节选】",
            cleaned[-tail_len:],
        ]
    )[:limit]


def format_chapter_card(chapter: Chapter, card: Dict[str, Any]) -> str:
    lines = [
        f"第{chapter.chapter_index}章《{chapter.title}》",
        f"摘要：{card.get('summary', '')}",
        f"结构功能：{card.get('chapter_role', '')}",
    ]
    for label, key in [
        ("节拍", "beat_sequence"),
        ("人物推进", "character_moves"),
        ("因果逻辑", "logic_chain"),
        ("开放伏笔", "open_clues"),
        ("兑现", "payoffs"),
    ]:
        values = _as_text_list(card.get(key, []), limit=6)
        if values:
            lines.append(f"{label}：" + "；".join(values))
    return "\n".join([line for line in lines if line and not line.endswith("：")])[:5000]


async def synthesize_arc_hierarchy(
    llm: LLMClient,
    chapter_cards: List[Dict[str, Any]],
    plan: AnalysisPlan,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    first_level = await synthesize_arc_cards(llm, chapter_cards, plan, level=1)
    final_level = first_level
    level = 2
    while len(_compact_json(final_level, max_chars=100000)) > 26000 and len(final_level) > 1:
        final_level = await synthesize_arc_cards(llm, final_level, plan, level=level)
        level += 1
    return first_level, final_level


async def synthesize_arc_cards(
    llm: LLMClient,
    items: List[Dict[str, Any]],
    plan: AnalysisPlan,
    level: int,
) -> List[Dict[str, Any]]:
    if not items:
        return []
    group_size = plan.arc_chapters if level == 1 else max(4, plan.arc_chapters // 2)
    groups = [items[index : index + group_size] for index in range(0, len(items), group_size)]
    cards: List[Dict[str, Any]] = []
    for group_index, group in enumerate(groups, start=1):
        start = _item_chapter_start(group[0])
        end = _item_chapter_end(group[-1])
        payload = _compact_json(group, max_chars=22000 if plan.depth == "deep" else 16000)
        prompt = f"""请把连续章节/阶段卡合并成更高一层的剧情阶段卡，输出 JSON。
要求：
1. 覆盖第 {start}-{end} 章，不遗漏后段。
2. 提炼主线目标、因果推进、人物弧、伏笔投放与回收。
3. 写出可学习的结构方法，不模仿原文措辞。

输出格式：
{{
  "title": "阶段标题",
  "chapter_start": {start},
  "chapter_end": {end},
  "summary": "阶段摘要，180-320字",
  "major_events": ["关键事件"],
  "character_arcs": ["人物弧线"],
  "logic_chain": ["因果/时间线"],
  "open_clues": ["仍未回收的伏笔"],
  "payoffs": ["已兑现内容"],
  "style_notes": ["阶段文风和节奏特征"],
  "writing_lessons": ["可学习写法"]
}}

第 {group_index}/{len(groups)} 个阶段，来源：
{payload}"""
        card = await llm.chat_json(
            SYSTEM_ANALYST,
            prompt,
            fallback=heuristic_arc_card(group, start, end, level),
            temperature=0.2,
        )
        card["chapter_start"] = to_int(card.get("chapter_start"), start)
        card["chapter_end"] = to_int(card.get("chapter_end"), end)
        card["level"] = level
        cards.append(card)
    return cards


def build_book_report_prompt(
    title: str,
    chapter_cards: List[Dict[str, Any]],
    arc_cards: List[Dict[str, Any]],
    plan: AnalysisPlan,
) -> str:
    """
    旧版prompt（兼容保留）
    """
    return build_book_report_prompt_v2(
        title,
        chapter_cards,
        arc_cards,
        code_stats={},
        plan=plan
    )


def balanced_excerpt(lines: List[str], max_chars: int) -> str:
    cleaned = [_trim(line, 420) for line in lines if line.strip()]
    full = "\n".join(cleaned)
    if len(full) <= max_chars:
        return full
    if not cleaned:
        return ""

    selected: List[Tuple[int, str]] = []
    selected_indexes = set()

    def add(index: int) -> None:
        if 0 <= index < len(cleaned) and index not in selected_indexes:
            selected_indexes.add(index)
            selected.append((index, cleaned[index]))

    for index in range(min(3, len(cleaned))):
        add(index)
    for index in range(max(0, len(cleaned) - 3), len(cleaned)):
        add(index)

    cursor = 0
    while True:
        current = "\n".join(line for _, line in sorted(selected))
        if len(current) >= max_chars * 0.85 or len(selected_indexes) >= len(cleaned):
            break
        ratio = (cursor + 1) / (max(1, len(cleaned) // 8) + 1)
        add(round(ratio * (len(cleaned) - 1)))
        cursor += 1
        if cursor > len(cleaned):
            break

    result = "\n".join(line for _, line in sorted(selected))
    if len(result) > max_chars:
        result = result[: max_chars - 40].rstrip() + "\n[章节目录已均衡压缩]"
    return result


def heuristic_chunk_analysis(content: str) -> Dict[str, Any]:
    """
    代码级fallback：chunk分析失败时的启发式输出。

    除人物外，还会用本地规则抽出关系 / 事实 / 伏笔，保证演示模式拆书后
    图谱与阵营分析仍有可用边，而不是只剩孤立人物节点。
    """
    keywords = meaningful_keywords([content], limit=8)
    characters = extract_character_mentions(content)
    name_hint = "、".join(item["name"] for item in characters[:3])
    relations = extract_local_relations(content, characters, limit=8)
    facts = extract_local_facts(content, keywords, limit=6)
    clues = extract_local_clues(content, limit=4)

    return {
        "summary": f"本片段围绕 {name_hint or ', '.join(keywords[:4]) or '主要人物行动'} 展开",
        "scene_analysis": {
            "goal": "未知（AI分析失败）",
            "conflict": "未知",
            "outcome": "未知"
        },
        "causal_chain": [],
        "characters": characters[:8],
        "relations": relations,
        "facts": facts,
        "clues": clues,
        "interactions": [
            {
                "actor": item.get("source", ""),
                "action": item.get("type", "关联"),
                "target": item.get("target", ""),
                "response": "",
                "relationship_change": item.get("type", "关联"),
                "evidence": item.get("evidence", ""),
            }
            for item in relations
        ],
        "hooks_payoffs": [
            {
                "type": "伏笔",
                "content": item.get("content", ""),
                "setup_method": "本地启发式抽取",
                "payoff_timing": "未回收",
                "reader_impact": item.get("payoff_hint", ""),
            }
            for item in clues
        ],
        "technique_templates": [],
        "writing_craft": {
            "opening": "待分析",
            "pacing": "待分析",
            "dialogue": "待分析",
            "description": "待分析"
        },
        "diagnosis": {
            "strengths": [],
            "issues": ["AI分析失败，使用代码启发式fallback"],
            "learnings": [],
            "next_time": []
        }
    }


def heuristic_chapter_card(chapter: Chapter, chunk_results: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    代码级fallback：章节聚合失败时的启发式输出
    """
    summaries = [str(item.get("summary", "")) for item in chunk_results]
    combined_summary = "；".join([s for s in summaries if s])[:200] or f"第{chapter.chapter_index}章"

    return {
        "chapter_summary": combined_summary,
        "scene_sequence": [],
        "causal_chain": [],
        "character_arcs": [],
        "relationships": [],
        "hooks_payoffs": [],
        "chapter_function": {
            "role": "推进",
            "story_level": "待分析",
            "tension_level": 5
        },
        "technique_patterns": [],
        "diagnosis": {
            "chapter_strengths": [],
            "chapter_issues": ["AI分析失败，使用代码启发式fallback"],
            "pacing_notes": "待分析",
            "suggestions": []
        }
    }


def heuristic_arc_card(group: List[Dict[str, Any]], start: int, end: int, level: int) -> Dict[str, Any]:
    cards = [item.get("card", item) if isinstance(item, dict) else {} for item in group]
    texts = [str(item.get("summary", "")) for item in group] + [str(card.get("summary", "")) for card in cards]
    keywords = meaningful_keywords(texts, limit=12)
    character_arcs = _character_lines(_flatten(card.get("character_moves", []) for card in cards), limit=8)
    open_clues = _as_text_list(_flatten(card.get("open_clues", []) for card in cards), limit=8)
    logic_chain = _as_text_list(_flatten(card.get("logic_chain", []) for card in cards), limit=8)
    focus_terms = [word for word in keywords if clean_character_name(word) or word.endswith(("录", "经", "剑", "阵"))][:6]
    focus = ", ".join(focus_terms) or "阶段目标、修行设定、人物关系"
    return {
        "title": f"第{start}-{end}章阶段：{focus_terms[0] if focus_terms else '目标升级'}",
        "chapter_start": start,
        "chapter_end": end,
        "summary": f"本阶段覆盖第{start}-{end}章，围绕 {focus} 推进，完成目标建立、阻碍升级和阶段性信息揭露。",
        "major_events": [f"{word} 相关事件推进" for word in focus_terms[:5]] or ["阶段目标推进", "阻碍升级", "信息揭露"],
        "character_arcs": character_arcs,
        "logic_chain": logic_chain or ["阶段目标驱动行动，阻碍和新信息推动下一阶段"],
        "open_clues": open_clues,
        "payoffs": [],
        "style_notes": ["阶段内保持目标压力与章末钩子"],
        "writing_lessons": ["用连续小目标支撑大故事推进"],
        "level": level,
    }


def heuristic_book_report(
    chapter_cards: List[Dict[str, Any]],
    arc_cards: List[Dict[str, Any]],
    style_samples: List[Dict[str, Any]],
    plan: AnalysisPlan,
) -> Dict[str, Any]:
    texts = [str(item.get("summary", "")) for item in chapter_cards] + [str(item.get("summary", "")) for item in arc_cards]
    keywords = meaningful_keywords(texts, limit=16)
    arc_titles = [
        f"第{item.get('chapter_start', '?')}-{item.get('chapter_end', '?')}章：{item.get('title', '阶段推进')}"
        for item in arc_cards[:12]
    ]
    logic_notes = _as_text_list(_flatten(item.get("logic_chain", []) for item in arc_cards), limit=10)
    writing_lessons = _as_text_list(_flatten(item.get("writing_lessons", []) for item in arc_cards), limit=8)
    focus_keywords = [word for word in keywords if clean_character_name(word) or word.endswith(("录", "经", "剑", "阵"))][:6]
    focus_text = ", ".join(focus_keywords) or "修行设定、人物关系、阶段冲突"
    if arc_cards:
        first = arc_cards[0]
        middle = arc_cards[len(arc_cards) // 2]
        last = arc_cards[-1]
        summary = (
            f"全书按 {len(arc_cards)} 个阶段推进。前段第{first.get('chapter_start', '?')}-{first.get('chapter_end', '?')}章："
            f"{_trim(str(first.get('summary', '')), 120)}；中段第{middle.get('chapter_start', '?')}-{middle.get('chapter_end', '?')}章："
            f"{_trim(str(middle.get('summary', '')), 120)}；后段第{last.get('chapter_start', '?')}-{last.get('chapter_end', '?')}章："
            f"{_trim(str(last.get('summary', '')), 120)}。核心线索集中在 {focus_text}。"
        )
    else:
        summary = f"全书围绕 {', '.join(keywords[:6])} 等核心元素推进，采用 {plan.mode} 分层拆书后可见：章节通过阶段目标、持续悬念和阶段兑现形成长线阅读动力。"
    return {
        "summary": summary,
        "style": {
            "tone": "商业类型小说语气，重目标、冲突和反馈",
            "pacing": "以章节小目标推动，结尾保留悬念",
            "sentence": "中短句为主，便于连续阅读",
            "dialogue_ratio": "中等",
            "description_ratio": "适中",
            "hooks": ["压力开场", "反转信息", "阶段奖励", "新危机"],
            "conflicts": ["身份差异", "资源争夺", "秘密暴露", "阵营对抗"],
            "reader_rewards": ["升级", "打脸", "解谜", "关系推进"],
        },
        "plot_arcs": arc_titles or [f"{word} 相关剧情线" for word in keywords[:5]],
        "logic_notes": logic_notes or ["保持人物目标、因果线和时间线连续"],
        "writing_lessons": writing_lessons or ["每章建立明确目标与阻碍", "大故事套小故事，阶段性兑现爽点"],
    }


CHARACTER_STOPWORDS = {
    "一个",
    "这个",
    "那个",
    "自己",
    "他们",
    "我们",
    "众人",
    "小辈",
    "后辈",
    "师叔",
    "师兄",
    "师弟",
    "师父",
    "童儿",
    "同伴",
    "老道士",
    "道人",
    "弟子",
    "王爷",
    "高手",
    "元气",
    "方向",
    "应该",
    "宗主",
    "平日",
    "颜色",
    "水潭",
    "方法",
    "皮肤",
    "明白",
    "年轻人",
    "修为",
    "境界",
    "剑气",
    "宗门",
    "仙道",
    "时间",
    "时候",
    "心中",
    "脸上",
    "眼中",
}

GENERIC_KEYWORD_FRAGMENTS = (
    "本片段",
    "展开",
    "摘要",
    "结构功能",
    "推进阶段",
    "保留",
    "节拍",
    "人物推进",
    "因果逻辑",
    "开放伏笔",
    "标并",
    "结尾",
    "围绕",
    "本阶段",
    "相关信息",
    "本地",
    "关键词",
    "不过",
    "此时",
    "被他",
    "方式",
    "然而",
    "珣师弟",
    "剑意雷光",
    "意阻",
    "嗡然",
    "时辰",
    "笑道",
    "击落",
    "怨气",
    "妖身",
    "依然",
    "所染",
)

TITLE_SUFFIXES = ("老道士", "师叔", "师兄", "师弟", "师姐", "师妹", "师父", "师尊", "长老", "世子")
KEEP_TITLE_SUFFIXES = ("散人", "真人", "老祖", "道人")
ACTION_WORDS = (
    "说道",
    "问道",
    "笑道",
    "喝道",
    "叫道",
    "叹道",
    "沉声",
    "低声",
    "冷笑",
    "点头",
    "摇头",
    "皱眉",
    "闻言",
    "心中",
    "脸色",
    "眼中",
    "身形",
    "手中",
    "看着",
    "望着",
    "想起",
    "知道",
    "觉得",
    "提醒",
    "恨声",
)


def extract_character_mentions(content: str, limit: int = 8) -> List[Dict[str, str]]:
    scores: Counter[str] = Counter()
    contexts: Dict[str, str] = {}
    title_pattern = r"([\u4e00-\u9fff]{1,4}(?:老道士|师叔|师兄|师弟|师姐|师妹|师父|师尊|长老|世子|散人|真人|老祖|道人))"
    action_pattern = r"([\u4e00-\u9fff]{2,4})(?:" + "|".join(ACTION_WORDS) + r")"
    single_surnames = "赵钱孙李周吴郑王冯陈褚卫蒋沈韩杨朱秦许何吕张孔曹严华金魏陶姜谢邹喻柏水窦章云苏潘葛范彭郎鲁韦昌马苗方俞任袁柳鲍史唐费廉岑薛雷贺倪汤罗毕郝邬安常乐时傅皮卞齐康伍余元卜顾孟平黄穆萧尹姚邵湛汪祁毛禹狄米贝明伏成戴谈宋庞熊纪舒屈项祝董梁杜阮蓝闵席季强贾路江童颜郭梅盛林刁钟徐邱骆高夏蔡田胡凌霍虞柯管卢莫房解应宗丁宣邓郁单杭洪左石崔吉龚程陆荣翁荀惠甄宁甘武符刘景詹龙叶"
    compound_surnames = "司马|诸葛|欧阳|上官|慕容|东方|宇文|长孙|令狐|轩辕"
    surname_pattern = rf"((?:{compound_surnames}|[{single_surnames}])[\u4e00-\u9fff]{{1,2}}?)(?=[，。、“”！？!?\s]|在|又|和|与|对|向|把|将|被|从|给|为|是|说|想|问|道|恨|看|入|出|提|用|拿|到)"

    for pattern in (title_pattern, action_pattern, surname_pattern):
        for match in re.finditer(pattern, content):
            name = clean_character_name(match.group(1))
            if not name:
                continue
            scores[name] += 3 if pattern == title_pattern else 1
            contexts.setdefault(name, _nearby_text(content, match.start(), match.end()))

    for name in re.findall(r"《([^》]{2,6})》", content):
        cleaned = clean_character_name(name)
        if cleaned:
            scores[cleaned] += 1
            contexts.setdefault(cleaned, "标题或专名")

    payload: List[Dict[str, str]] = []
    for name, _ in scores.most_common(limit):
        payload.append(
            {
                "name": name,
                "role": infer_character_role(name, contexts.get(name, "")),
                "motivation": infer_motivation(contexts.get(name, "")),
                "state": contexts.get(name, "")[:120],
            }
        )
    return payload


def meaningful_keywords(texts: Iterable[str], limit: int = 12) -> List[str]:
    words = top_keywords(texts, limit=limit * 4)
    result: List[str] = []
    for word in words:
        if any(fragment in word for fragment in GENERIC_KEYWORD_FRAGMENTS):
            continue
        if any(char in word for char in "的他她它"):
            continue
        if len(word) < 2:
            continue
        result.append(word)
        if len(result) >= limit:
            break
    return result


def clean_character_name(name: str) -> str:
    name = re.sub(r"^[这那一几某个]+", "", name.strip(" ，。！？、：“”\"'"))
    for suffix in TITLE_SUFFIXES:
        if name.endswith(suffix):
            base = name[: -len(suffix)]
            if len(base) < 2:
                return ""
            name = base
            break
    if name.endswith("老") and len(name) >= 3:
        name = name[:-1]
    if name.endswith("师") and len(name) >= 3:
        name = name[:-1]
    if any(name.endswith(suffix) for suffix in KEEP_TITLE_SUFFIXES):
        pass
    if len(name) < 2 or len(name) > 5:
        return ""
    if any(char in name for char in "的得着过在了不没很又还与和及或而其此他她你我咱俺们是就都个从也只"):
        return ""
    if name.startswith(("但", "就", "看", "对", "被", "把", "将", "有", "无", "可", "若", "却", "便", "只", "正", "连", "小", "老", "大", "忙", "先", "后", "从", "并", "等", "多", "好", "每", "既", "凡", "当", "原", "于", "以", "由", "问", "答", "听", "说", "见", "似", "忽", "最", "更", "再", "已", "尽")):
        return ""
    if name.endswith(("吧", "日", "手", "扬", "刻", "色", "望", "星", "处", "由", "正", "潭", "为", "谢", "肤", "子", "白", "吗", "爷", "法", "点", "入", "无", "大", "高", "强", "起", "开", "坐", "露", "喘", "须", "里", "来", "去", "上", "下", "中", "前", "后", "边", "外", "内", "些", "界", "宗")):
        return ""
    if name.endswith("人") and not any(name.endswith(suffix) for suffix in KEEP_TITLE_SUFFIXES):
        return ""
    if any(fragment in name for fragment in ("老道", "道士", "小辈", "后辈", "众人", "光影", "身子", "快嘴", "时候", "笑脸", "低声", "通玄界", "大伙儿", "明心剑", "水底", "金瞳", "盛举")):
        return ""
    if name in CHARACTER_STOPWORDS:
        return ""
    if re.search(r"(时候|自己|什么|怎么|为何|这里|那里|只是|已经|没有|可以|便是|正是|此时|无疑)$", name):
        return ""
    return name


def infer_character_role(name: str, context: str) -> str:
    if any(word in name or word in context for word in ("师叔", "师父", "师尊", "长老", "真人", "老祖", "散人")):
        return "修行势力中的长辈/强者"
    if any(word in context for word in ("师兄", "师弟", "童儿", "小辈", "道童")):
        return "门派弟子/同门"
    if any(word in context for word in ("敌", "恨", "杀", "血魇", "阴毒")):
        return "冲突对象"
    return "剧情人物"


def infer_motivation(context: str) -> str:
    if any(word in context for word in ("追", "查", "真相", "秘密")):
        return "追查线索"
    if any(word in context for word in ("修炼", "修为", "境界", "仙道")):
        return "提升修为/求道"
    if any(word in context for word in ("救", "护", "帮")):
        return "保护或协助他人"
    if any(word in context for word in ("杀", "恨", "仇")):
        return "复仇或对抗"
    return "围绕当前目标行动"


def extract_event_sentences(content: str, keywords: List[str], characters: List[Dict[str, str]], limit: int = 5) -> List[str]:
    names = [item["name"] for item in characters]
    sentences = split_sentences(content)
    scored: List[Tuple[int, str]] = []
    for sentence in sentences:
        score = 0
        score += sum(2 for name in names if name in sentence)
        score += sum(1 for word in keywords[:6] if word in sentence)
        score += sum(1 for word in ("发现", "决定", "出手", "追", "杀", "救", "逃", "修炼", "暴露", "交易", "冲突", "计划") if word in sentence)
        if score > 0 and 18 <= len(sentence) <= 180:
            scored.append((score, sentence))
    scored.sort(key=lambda item: item[0], reverse=True)
    return [_trim(sentence, 120) for _, sentence in scored[:limit]]


def extract_local_facts(content: str, keywords: List[str], limit: int = 6) -> List[Dict[str, str]]:
    facts: List[Dict[str, str]] = []
    for sentence in split_sentences(content):
        if not any(word in sentence for word in ("修为", "境界", "法宝", "剑气", "血魇", "宗门", "仙道", "散人", "真人", "老祖", "阵法", "禁制", "丹药", "元神", "通玄", "连霞山", "坐忘峰")):
            continue
        fact_type = "设定"
        if any(word in sentence for word in ("因为", "所以", "否则", "若能", "如果")):
            fact_type = "因果"
        elif any(word in sentence for word in ("修为", "境界", "元神", "血魇")):
            fact_type = "能力/修行"
        elif any(word in sentence for word in ("法宝", "剑气", "丹药", "阵法", "禁制")):
            fact_type = "道具/术法"
        facts.append({"type": fact_type, "content": _trim(sentence, 160), "evidence": "本地逻辑抽取"})
        if len(facts) >= limit:
            break
    if len(facts) < limit:
        for word in keywords[: limit - len(facts)]:
            facts.append({"type": "关键词", "content": word, "evidence": "本地关键词统计"})
    return facts


def extract_local_clues(content: str, limit: int = 4) -> List[Dict[str, str]]:
    clues: List[Dict[str, str]] = []
    for sentence in split_sentences(content):
        if not any(word in sentence for word in ("不知", "为何", "秘密", "疑", "似乎", "忽然", "总有一天", "未明", "真相", "阴毒", "诡谲", "隐约", "殊不知", "机缘", "如果到时不成")):
            continue
        clues.append({"content": _trim(sentence, 150), "payoff_hint": "后续章节需要确认原因、代价或回收方式"})
        if len(clues) >= limit:
            break
    return clues


def extract_local_relations(content: str, characters: List[Dict[str, str]], limit: int = 6) -> List[Dict[str, str]]:
    names = [item["name"] for item in characters]
    relations: List[Dict[str, str]] = []
    seen = set()
    for sentence in split_sentences(content):
        present = [name for name in names if name in sentence]
        if len(present) < 2:
            continue
        for source, target in zip(present, present[1:]):
            relation_type = infer_relation_type(sentence)
            key = (source, target, relation_type)
            if key in seen:
                continue
            seen.add(key)
            relations.append(
                {
                    "source": source,
                    "target": target,
                    "type": relation_type,
                    "evidence": _trim(sentence, 140),
                }
            )
            if len(relations) >= limit:
                return relations
    return relations


def infer_relation_type(sentence: str) -> str:
    if any(word in sentence for word in ("师叔", "师兄", "师弟", "师父", "同门", "宗门")):
        return "同门/师承"
    if any(word in sentence for word in ("杀", "恨", "仇", "敌", "斗", "血魇", "冲突")):
        return "冲突"
    if any(word in sentence for word in ("救", "帮", "合作", "联手", "提醒")):
        return "协作"
    return "关联"


def split_sentences(content: str) -> List[str]:
    return [
        " ".join(sentence.split())
        for sentence in re.split(r"(?<=[。！？!?])\s*", content)
        if sentence and len(sentence.strip()) >= 8
    ]


def _nearby_text(content: str, start: int, end: int, radius: int = 80) -> str:
    return " ".join(content[max(0, start - radius) : min(len(content), end + radius)].split())


def _merge_character_payloads(items: List[Any], limit: int) -> List[Dict[str, str]]:
    merged: Dict[str, Dict[str, str]] = {}
    for item in items:
        if not isinstance(item, dict):
            continue
        name = clean_character_name(str(item.get("name", "")))
        if not name:
            continue
        current = merged.setdefault(name, {"name": name, "role": "", "motivation": "", "state": ""})
        for key in ("role", "motivation", "state"):
            if item.get(key) and len(str(item.get(key))) > len(current.get(key, "")):
                current[key] = str(item.get(key))
    return list(merged.values())[:limit]


def _character_lines(items: List[Any], limit: int) -> List[str]:
    lines = _as_text_list(items, limit=limit * 3)
    result: List[str] = []
    for line in lines:
        name = line.split("：", 1)[0].strip()
        if clean_character_name(name):
            result.append(line)
        if len(result) >= limit:
            break
    return result


def _prefer_existing(current: str, candidate: Any) -> str:
    candidate_text = " ".join(str(candidate or "").split())
    if not candidate_text:
        return current or ""
    current_text = current or ""
    if not current_text or len(candidate_text) > len(current_text):
        return candidate_text[:260]
    return current_text


def prune_book_extractions(
    session: Session,
    book_id: int,
    analysis_run_id: Optional[str] = None,
) -> Dict[str, int]:
    chapters = session.exec(select(Chapter).where(Chapter.book_id == book_id)).all()
    corpus = "\n".join(chapter.content for chapter in chapters)
    character_query = select(Character).where(Character.book_id == book_id)
    if analysis_run_id is not None:
        character_query = character_query.where(Character.analysis_run_id == analysis_run_id)
    characters = session.exec(character_query).all()
    kept_names = set()
    deleted_characters = 0

    for character in characters:
        cleaned = clean_character_name(character.name)
        mentions = corpus.count(character.name)
        if cleaned != character.name or mentions < 2:
            session.delete(character)
            deleted_characters += 1
            continue
        kept_names.add(character.name)

    deleted_relations = 0
    relation_query = select(Relation).where(Relation.book_id == book_id)
    if analysis_run_id is not None:
        relation_query = relation_query.where(Relation.analysis_run_id == analysis_run_id)
    relations = session.exec(relation_query).all()
    for relation in relations:
        if relation.source_name not in kept_names or relation.target_name not in kept_names:
            session.delete(relation)
            deleted_relations += 1

    session.commit()
    return {"characters": deleted_characters, "relations": deleted_relations}


def reset_book_analysis(session: Session, book_id: int) -> None:
    for model in (
        Chunk,
        Character,
        Relation,
        Fact,
        Clue,
        ChapterAnalysis,
        StoryUnitAnalysis,
        VolumeAnalysis,
        BookAnalysisReport,
        CharacterLedger,
        ClueLedger,
    ):
        records = session.exec(select(model).where(model.book_id == book_id)).all()
        for record in records:
            session.delete(record)
    session.commit()


def reset_analysis_run_memory(session: Session, book_id: int, run_id: str) -> None:
    """Clear mutable extraction rows for one retry while preserving completed layers."""
    book = session.get(SourceBook, book_id)
    for model in (Character, Relation, Fact, Clue):
        query = select(model).where(model.book_id == book_id)
        if book and book.active_analysis_run_id:
            query = query.where(model.analysis_run_id == run_id)
        else:
            query = query.where(model.analysis_run_id.in_([run_id, ""]))
        records = session.exec(query).all()
        for record in records:
            session.delete(record)
    if not book or not book.active_analysis_run_id:
        delete_book_fts(session, book_id)
        stale_chunks = session.exec(
            select(Chunk).where(Chunk.book_id == book_id, Chunk.analysis_run_id == "")
        ).all()
        for chunk in stale_chunks:
            session.delete(chunk)
    session.commit()


def clear_project_chapter_extractions(
    session: Session,
    project_id: int,
    chapter_no: int,
) -> Dict[str, int]:
    """Remove memory derived from an older version of one project chapter.

    Draft versions are kept for history, while the mutable writing ledger must
    describe only the latest version. The caller controls the transaction so a
    replacement and its new memory can be committed together.
    """
    facts = session.exec(
        select(Fact).where(Fact.project_id == project_id, Fact.chapter_no == chapter_no)
    ).all()
    all_project_facts = session.exec(select(Fact).where(Fact.project_id == project_id)).all()
    all_clues = session.exec(select(Clue).where(Clue.project_id == project_id)).all()
    clues = [item for item in all_clues if item.introduced_chapter == chapter_no]
    resolved_clues = [
        item
        for item in all_clues
        if item.introduced_chapter != chapter_no and item.resolved_chapter == chapter_no
    ]
    relations = session.exec(
        select(Relation).where(Relation.project_id == project_id)
    ).all()
    characters = session.exec(
        select(Character).where(Character.project_id == project_id)
    ).all()

    removed_relations = 0
    adjusted_relations = 0
    for relation in relations:
        if relation.chapter_start == chapter_no:
            if relation.chapter_end is not None and relation.chapter_end > chapter_no:
                relation.chapter_start = chapter_no + 1
                session.add(relation)
                adjusted_relations += 1
            else:
                session.delete(relation)
                removed_relations += 1
        elif relation.chapter_end == chapter_no:
            relation.chapter_end = max(relation.chapter_start or 1, chapter_no - 1)
            session.add(relation)
            adjusted_relations += 1

    removed_characters = 0
    for character in characters:
        history = safe_json_loads(character.evidence_json, [])
        if not isinstance(history, list):
            history = []
        removed_history = [
            item
            for item in history
            if isinstance(item, dict) and item.get("chapter") == chapter_no
        ]
        if removed_history:
            history = [
                item
                for item in history
                if not (isinstance(item, dict) and item.get("chapter") == chapter_no)
            ]
            character.evidence_json = json_dumps(history[-30:])
            prior_state = next(
                (
                    str(item.get("state") or "").strip()
                    for item in reversed(history)
                    if isinstance(item, dict) and str(item.get("state") or "").strip()
                ),
                "",
            )
            if prior_state:
                character.state = prior_state
            session.add(character)
        try:
            first_seen = int(str(character.first_seen or "").strip())
        except ValueError:
            continue
        if first_seen == chapter_no:
            later_chapters = [
                int(item.get("chapter"))
                for item in history
                if isinstance(item, dict) and str(item.get("chapter") or "").isdigit()
            ]
            if later_chapters:
                character.first_seen = str(min(later_chapters))
                session.add(character)
            else:
                session.delete(character)
                removed_characters += 1

    for clue in resolved_clues:
        clue.status = "open"
        clue.resolved_chapter = None
        session.add(clue)

    reactivated_facts = 0
    for fact in all_project_facts:
        provenance = safe_json_loads(fact.provenance_json, {})
        if not isinstance(provenance, dict) or provenance.get("superseded_by_chapter") != chapter_no:
            continue
        fact.status = "active"
        fact.valid_to_chapter = None
        provenance.pop("superseded_by_chapter", None)
        fact.provenance_json = json_dumps(provenance)
        session.add(fact)
        reactivated_facts += 1

    for item in facts + clues:
        session.delete(item)
    session.flush()
    return {
        "facts": len(facts),
        "facts_reactivated": reactivated_facts,
        "clues": len(clues),
        "clues_reopened": len(resolved_clues),
        "relations": removed_relations,
        "relations_adjusted": adjusted_relations,
        "characters": removed_characters,
    }


def _find_character_by_name_or_alias(
    session: Session,
    *,
    book_id: Optional[int],
    project_id: Optional[int],
    analysis_run_id: str = "",
    name: str,
) -> Optional[Character]:
    existing = session.exec(
        select(Character).where(
            Character.book_id == book_id,
            Character.project_id == project_id,
            Character.analysis_run_id == analysis_run_id,
            Character.name == name,
        )
    ).first()
    if existing:
        return existing
    candidates = session.exec(
        select(Character).where(
            Character.book_id == book_id,
            Character.project_id == project_id,
            Character.analysis_run_id == analysis_run_id,
        )
    ).all()
    for candidate in candidates:
        aliases = safe_json_loads(candidate.aliases_json, [])
        if not isinstance(aliases, list):
            aliases = []
        if name == candidate.canonical_name or name in aliases:
            return candidate
    return None


def _canonical_character_name(
    session: Session,
    *,
    book_id: Optional[int],
    project_id: Optional[int],
    analysis_run_id: str = "",
    name: str,
) -> str:
    character = _find_character_by_name_or_alias(
        session,
        book_id=book_id,
        project_id=project_id,
        analysis_run_id=analysis_run_id,
        name=name,
    )
    return character.name if character else name


def _memory_text_key(value: Any) -> str:
    return re.sub(r"[^0-9A-Za-z\u4e00-\u9fff]+", "", str(value or "")).lower()


def _memory_references(value: Any) -> List[str]:
    if isinstance(value, list):
        values = value
    elif value is None:
        values = []
    else:
        values = [value]
    return [" ".join(str(item).split())[:260] for item in values if str(item or "").strip()]


def _memory_text_matches(candidate: str, reference: str) -> bool:
    left = _memory_text_key(candidate)
    right = _memory_text_key(reference)
    if not left or not right:
        return False
    if left == right:
        return True
    return min(len(left), len(right)) >= 12 and (left in right or right in left)


def _find_open_clue_reference(
    session: Session,
    *,
    book_id: Optional[int],
    project_id: Optional[int],
    analysis_run_id: str = "",
    references: List[str],
) -> Optional[Clue]:
    if not references:
        return None
    clues = session.exec(
        select(Clue).where(
            Clue.book_id == book_id,
            Clue.project_id == project_id,
            Clue.analysis_run_id == analysis_run_id,
            Clue.status == "open",
        )
    ).all()
    for reference in references:
        for clue in clues:
            if _memory_text_matches(clue.content, reference):
                return clue
    return None


def _normalize_clue_action(item: Dict[str, Any]) -> str:
    value = _memory_text_key(item.get("action") or item.get("status") or "open")
    if value in {"resolved", "resolve", "closed", "paidoff", "回收", "已回收", "解决"}:
        return "resolved"
    if value in {"advance", "advanced", "progress", "progressed", "推进", "加深"}:
        return "advanced"
    return "open"


def _append_clue_evidence(clue: Clue, chapter_no: Optional[int], evidence: Any) -> None:
    if not evidence and chapter_no is None:
        return
    history = safe_json_loads(clue.evidence_json, [])
    if not isinstance(history, list):
        history = []
    entry = {"chapter": chapter_no, "text": str(evidence or "伏笔状态更新")[:240]}
    if entry not in history:
        history.append(entry)
    clue.evidence_json = json_dumps(history[-30:])


def _supersede_fact_references(
    session: Session,
    *,
    book_id: Optional[int],
    project_id: Optional[int],
    analysis_run_id: str = "",
    chapter_no: Optional[int],
    references: List[str],
) -> None:
    if not references:
        return
    facts = session.exec(
        select(Fact).where(
            Fact.book_id == book_id,
            Fact.project_id == project_id,
            Fact.analysis_run_id == analysis_run_id,
            Fact.status == "active",
        )
    ).all()
    for fact in facts:
        if not any(_memory_text_matches(fact.content, reference) for reference in references):
            continue
        fact.status = "superseded"
        if chapter_no is not None:
            fact.valid_to_chapter = max(0, chapter_no - 1)
        provenance = safe_json_loads(fact.provenance_json, {})
        if not isinstance(provenance, dict):
            provenance = {}
        provenance["superseded_by_chapter"] = chapter_no
        fact.provenance_json = json_dumps(provenance)
        session.add(fact)


def persist_extractions(
    session: Session,
    book_id: int = None,
    project_id: int = None,
    chapter_no: int = None,
    analysis_run_id: str = "",
    data: Dict[str, Any] = None,
    replace_chapter: bool = False,
    commit: bool = True,
) -> None:
    data = data or {}
    analysis_run_id = analysis_run_id or ""
    if replace_chapter and project_id is not None and chapter_no is not None:
        clear_project_chapter_extractions(session, project_id, chapter_no)
    for item in data.get("characters", []) or []:
        if not isinstance(item, dict):
            continue
        name = clean_character_name(str(item.get("name", "")))
        if name:
            aliases = _memory_references(item.get("aliases"))
            evidence = item.get("evidence") or item.get("state") or item.get("notes") or ""
            confidence = _extraction_confidence(item, evidence, default=0.45)
            existing = _find_character_by_name_or_alias(
                session,
                book_id=book_id,
                project_id=project_id,
                analysis_run_id=analysis_run_id,
                name=name,
            )
            if existing:
                existing.role = _prefer_existing(existing.role, item.get("role", ""))
                existing.motivation = _prefer_existing(existing.motivation, item.get("motivation", ""))
                next_state = " ".join(str(item.get("state") or "").split())[:260]
                if project_id is not None and chapter_no is not None and next_state:
                    existing.state = next_state
                else:
                    existing.state = _prefer_existing(existing.state, next_state)
                existing.notes = _prefer_existing(existing.notes, item.get("notes", ""))
                existing.canonical_name = existing.canonical_name or name
                current_aliases = safe_json_loads(existing.aliases_json, [])
                if not isinstance(current_aliases, list):
                    current_aliases = []
                existing.aliases_json = json_dumps(
                    list(dict.fromkeys([str(alias) for alias in current_aliases + aliases if str(alias).strip()]))
                )
                existing.confidence = max(existing.confidence or 0.0, confidence)
                if evidence:
                    history = safe_json_loads(existing.evidence_json, [])
                    if not isinstance(history, list):
                        history = []
                    if chapter_no is not None:
                        history = [
                            entry
                            for entry in history
                            if not (isinstance(entry, dict) and entry.get("chapter") == chapter_no)
                        ]
                    history.append(
                        {
                            "chapter": chapter_no,
                            "text": str(evidence)[:240],
                            "state": next_state,
                        }
                    )
                    existing.evidence_json = json_dumps(history[-30:])
                session.add(existing)
            else:
                session.add(
                    Character(
                        book_id=book_id,
                        project_id=project_id,
                        analysis_run_id=analysis_run_id,
                        name=name,
                        role=item.get("role", ""),
                        motivation=item.get("motivation", ""),
                        state=item.get("state", ""),
                        first_seen=str(chapter_no or ""),
                        notes=item.get("notes", ""),
                        canonical_name=name,
                        aliases_json=json_dumps(aliases),
                        confidence=confidence,
                        evidence_json=json_dumps(
                            [
                                {
                                    "chapter": chapter_no,
                                    "text": str(evidence)[:240],
                                    "state": " ".join(str(item.get("state") or "").split())[:260],
                                }
                            ]
                            if evidence
                            else []
                        ),
                    )
                )
    for item in data.get("relations", []) or []:
        if not isinstance(item, dict):
            continue
        source = clean_character_name(str(item.get("source") or item.get("source_name") or ""))
        target = clean_character_name(str(item.get("target") or item.get("target_name") or ""))
        source = _canonical_character_name(
            session,
            book_id=book_id,
            project_id=project_id,
            analysis_run_id=analysis_run_id,
            name=source,
        )
        target = _canonical_character_name(
            session,
            book_id=book_id,
            project_id=project_id,
            analysis_run_id=analysis_run_id,
            name=target,
        )
        relation_type = str(item.get("type", item.get("relation_type", "")) or "关联")
        if source and target:
            evidence = str(item.get("evidence", "") or "")
            confidence = _extraction_confidence(item, evidence, default=0.4)
            existing = session.exec(
                select(Relation).where(
                    Relation.book_id == book_id,
                    Relation.project_id == project_id,
                    Relation.analysis_run_id == analysis_run_id,
                    Relation.source_name == source,
                    Relation.target_name == target,
                    Relation.relation_type == relation_type,
                )
            ).first()
            if existing:
                existing.evidence = _prefer_existing(existing.evidence, item.get("evidence", ""))
                existing.confidence = max(existing.confidence or 0.0, confidence)
                existing.chapter_start = existing.chapter_start or chapter_no
                existing.chapter_end = chapter_no or existing.chapter_end
                session.add(existing)
            else:
                session.add(
                    Relation(
                        book_id=book_id,
                        project_id=project_id,
                        analysis_run_id=analysis_run_id,
                        source_name=source,
                        target_name=target,
                        relation_type=relation_type,
                        evidence=evidence,
                        confidence=confidence,
                        chapter_start=chapter_no,
                        chapter_end=chapter_no,
                        provenance_json=json_dumps({"chapter": chapter_no, "extractor": "layered_analysis"}),
                    )
                )
    for item in data.get("facts", []) or []:
        content = item.get("content") if isinstance(item, dict) else str(item)
        if content:
            content = " ".join(str(content).split())[:260]
            evidence = item.get("evidence", "") if isinstance(item, dict) else ""
            supersedes = _memory_references(item.get("supersedes")) if isinstance(item, dict) else []
            _supersede_fact_references(
                session,
                book_id=book_id,
                project_id=project_id,
                analysis_run_id=analysis_run_id,
                chapter_no=chapter_no,
                references=supersedes,
            )
            confidence = _extraction_confidence(item if isinstance(item, dict) else {}, evidence, default=0.45)
            existing = session.exec(
                select(Fact).where(
                    Fact.book_id == book_id,
                    Fact.project_id == project_id,
                    Fact.analysis_run_id == analysis_run_id,
                    Fact.chapter_no == chapter_no,
                    Fact.content == content,
                )
            ).first()
            if not existing:
                session.add(
                    Fact(
                        book_id=book_id,
                        project_id=project_id,
                        analysis_run_id=analysis_run_id,
                        chapter_no=chapter_no,
                        fact_type=item.get("type", "general") if isinstance(item, dict) else "general",
                        content=content,
                        status=str(item.get("status") or "active") if isinstance(item, dict) else "active",
                        evidence=evidence,
                        confidence=confidence,
                        valid_from_chapter=chapter_no,
                        provenance_json=json_dumps(
                            {
                                "chapter": chapter_no,
                                "extractor": "layered_analysis",
                                "supersedes": supersedes,
                            }
                        ),
                    )
                )
    for item in data.get("clues", []) or []:
        content = item.get("content") if isinstance(item, dict) else str(item)
        if content:
            content = " ".join(str(content).split())[:260]
            evidence = item.get("evidence", "") if isinstance(item, dict) else ""
            action = _normalize_clue_action(item) if isinstance(item, dict) else "open"
            references = _memory_references(
                item.get("matches") or item.get("resolves")
            ) if isinstance(item, dict) else []
            if action != "open" and not references:
                references = [content]
            existing_open = _find_open_clue_reference(
                session,
                book_id=book_id,
                project_id=project_id,
                analysis_run_id=analysis_run_id,
                references=references or ([content] if action == "open" else []),
            )
            if existing_open:
                payoff_hint = str(item.get("payoff_hint") or "") if isinstance(item, dict) else ""
                if payoff_hint:
                    existing_open.payoff_hint = payoff_hint[:260]
                _append_clue_evidence(existing_open, chapter_no, evidence)
                if action == "resolved":
                    existing_open.status = "resolved"
                    existing_open.resolved_chapter = chapter_no
                session.add(existing_open)
                continue
            confidence = _extraction_confidence(item if isinstance(item, dict) else {}, evidence, default=0.4)
            existing = session.exec(
                select(Clue).where(
                    Clue.book_id == book_id,
                    Clue.project_id == project_id,
                    Clue.analysis_run_id == analysis_run_id,
                    Clue.introduced_chapter == chapter_no,
                    Clue.content == content,
                )
            ).first()
            if not existing:
                session.add(
                    Clue(
                        book_id=book_id,
                        project_id=project_id,
                        analysis_run_id=analysis_run_id,
                        introduced_chapter=chapter_no,
                        resolved_chapter=chapter_no if action == "resolved" else None,
                        content=content,
                        status="resolved" if action == "resolved" else "open",
                        payoff_hint=item.get("payoff_hint", "") if isinstance(item, dict) else "",
                        confidence=confidence,
                        evidence_json=json_dumps([{"chapter": chapter_no, "text": str(evidence)[:240]}] if evidence else []),
                        provenance_json=json_dumps({"chapter": chapter_no, "extractor": "layered_analysis"}),
                    )
                )
    if commit:
        session.commit()
    else:
        session.flush()


def _extraction_confidence(item: Dict[str, Any], evidence: Any, default: float) -> float:
    try:
        explicit = float(item.get("confidence", 0) or 0)
    except (TypeError, ValueError):
        explicit = 0.0
    if explicit > 1:
        explicit /= 100
    score = explicit or default
    if evidence:
        score += 0.15
    if item.get("role") or item.get("type") or item.get("relation_type"):
        score += 0.08
    return round(min(0.98, max(0.05, score)), 3)


def upsert_style_profile(
    session: Session,
    book_id: int,
    style: Dict[str, Any],
    lessons: List[Any] = None,
    run_id: str = "",
) -> StyleProfile:
    lessons = lessons or []
    profile = session.exec(
        select(StyleProfile).where(StyleProfile.book_id == book_id, StyleProfile.run_id == (run_id or ""))
    ).first()
    if profile is None:
        profile = StyleProfile(book_id=book_id, run_id=run_id or "")
    profile.tone = str(style.get("tone", ""))
    profile.pacing = str(style.get("pacing", ""))
    profile.sentence = str(style.get("sentence", ""))
    profile.dialogue_ratio = str(style.get("dialogue_ratio", ""))
    profile.description_ratio = str(style.get("description_ratio", ""))
    profile.hooks_json = json_dumps(style.get("hooks", []))
    profile.conflicts_json = json_dumps(style.get("conflicts", []))
    profile.reader_rewards_json = json_dumps(style.get("reader_rewards", []))
    profile.lessons_json = json_dumps(lessons)
    profile.raw_json = json_dumps(style)
    profile.updated_at = now_utc()
    session.add(profile)
    return profile


def _normalize_choice(value: str, choices: set, default: str) -> str:
    normalized = (value or "").strip().lower().replace("-", "_")
    return normalized if normalized in choices else default


def _compact_json(data: Any, max_chars: int) -> str:
    text = json_dumps(data)
    if len(text) <= max_chars:
        return text
    return text[: max_chars - 40].rstrip() + "\n...（已压缩，保留前部结构）"


def _as_text_list(value: Any, limit: int = 8) -> List[str]:
    if not isinstance(value, list):
        value = [value] if value else []
    result: List[str] = []
    for item in value:
        if isinstance(item, dict):
            text = item.get("content") or item.get("summary") or item.get("name") or json_dumps(item)
        else:
            text = str(item)
        text = " ".join(text.split())
        if text:
            result.append(text[:220])
        if len(result) >= limit:
            break
    return result


def _flatten(groups: Iterable[Any]) -> List[Any]:
    result: List[Any] = []
    for group in groups:
        if isinstance(group, list):
            result.extend(group)
        elif group:
            result.append(group)
    return result


def _item_chapter_start(item: Dict[str, Any]) -> int:
    return int(item.get("chapter_start") or item.get("chapter_index") or 1)


def _item_chapter_end(item: Dict[str, Any]) -> int:
    return int(item.get("chapter_end") or item.get("chapter_index") or _item_chapter_start(item))


def _first_line(text: str) -> str:
    return " ".join(text.splitlines()[0:1]).strip() or text[:240]


def _trim(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _should_fallback_from_long_context(exc: Exception) -> bool:
    pending: List[BaseException] = [exc]
    seen = set()
    while pending:
        current = pending.pop()
        if id(current) in seen:
            continue
        seen.add(id(current))
        if isinstance(current, httpx.TimeoutException):
            return True
        if isinstance(current, httpx.HTTPStatusError):
            status = current.response.status_code
            return status in {408, 429} or status >= 500
        if isinstance(current, RetryError):
            retry_error = current.last_attempt.exception()
            if retry_error is not None:
                pending.append(retry_error)
        if current.__cause__ is not None:
            pending.append(current.__cause__)
        if current.__context__ is not None:
            pending.append(current.__context__)
    return False


def session_for_analysis():
    from sqlmodel import Session

    from .database import engine

    return Session(engine)
