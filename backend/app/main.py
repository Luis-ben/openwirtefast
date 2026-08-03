import asyncio
from pathlib import Path
from typing import List

from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, File, HTTPException, Query, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import func
from sqlmodel import Session, select

from .analysis_runs import analysis_run_payload
from .analyzer import activate_analysis_chapters, analyze_book
from .backups import create_database_backup, list_database_backups
from .book_reports import export_book_report_markdown
from .book_parser import chapter_stats, read_book_file, split_chapters
from .character_tasks import character_task_board
from .config import WriterContextConfigError, get_settings, llm_settings_payload, update_llm_settings
from .context_compiler import ContextBudgetExceeded
from .database import get_session, init_db, session_scope
from .graph import book_graph, project_graph, ranked_book_characters, ranked_book_relations
from .graph_summary import summarize_factions
from .integrity import duplicate_groups, find_canonical_book, sha256_path
from .integrations import integration_status
from .jobs import (
    create_durable_job,
    request_job_cancellation,
    retry_job,
    start_job_workers,
    stop_job_workers,
)
from .llm import LLMClient, provider_metrics_snapshot
from .maintenance import maintenance_status, run_trend_refresh, start_maintenance_workers, stop_maintenance_workers
from .market import project_market_reference
from .openwrite_compat import extract_openwrite_settings
from .models import (
    AnalysisRun,
    Chapter,
    ChapterAnalysis,
    ChapterPlan,
    Character,
    Clue,
    Draft,
    Fact,
    Job,
    QualityReport,
    PlotArc,
    Relation,
    SceneCard,
    SourceBook,
    StyleProfile,
    TrendSnapshot,
    WritingProject,
    now_utc,
)
from .observability import request_metrics_middleware, request_metrics_snapshot
from .presets import get_preset, list_presets
from .progress import project_board
from .rag import MemoryIndex, search_project_memory
from .schemas import (
    AnalysisRunRead,
    BookRead,
    ChapterPlanRead,
    ChapterPlanUpdate,
    ChapterRevisionRequest,
    DraftRead,
    DraftRestoreRequest,
    DraftUpdate,
    AutoWriteRequest,
    GenerateBibleRequest,
    GenerateChapterPlanRequest,
    GenerateDraftRequest,
    JobRead,
    LlmSettingsUpdate,
    OpenWriteSettingsImport,
    MaterialPolishRequest,
    NovelMarathonRequest,
    ProjectMaterialPlanRequest,
    ProjectCreate,
    ProjectRead,
    QualityReportRead,
    StyleProfileRead,
    PlotArcRead,
    SceneCardRead,
    ContinueWritingRequest,
    TrendFetchRequest,
    TrendImportRequest,
    TrendMultiFetchRequest,
)
from .trends import (
    analyze_trend_items,
    fetch_multi_rank_metadata,
    fetch_rank_metadata,
    fetch_qidian_newsign,
    is_valid_trend_payload,
    normalized_trend_items,
    parse_csv_items,
    save_snapshot,
    seeded_trend_items,
    trend_source_health,
)
from .utils import count_cjk_words, json_dumps, safe_json_loads
from .writer import (
    continue_writing,
    chapter_context_package,
    continuity_audit,
    delete_chapter,
    delete_project,
    export_project_markdown,
    generate_bible_and_outline,
    generate_chapter_plan,
    generate_draft,
    plan_project_from_material,
    polish_project_material,
    project_quality_debt,
    project_memory,
    project_structure,
    quality_check,
    save_manual_draft,
    update_chapter_plan,
)
from .workflow_handlers import register_default_job_handlers


@asynccontextmanager
async def lifespan(app: FastAPI):
    get_settings().ensure_dirs()
    init_db()
    register_default_job_handlers()
    await start_job_workers()
    await start_maintenance_workers()
    try:
        yield
    finally:
        await stop_maintenance_workers()
        await stop_job_workers()


app = FastAPI(title="WriteFast AI Novel Studio", version="0.1.0", lifespan=lifespan)
app.middleware("http")(request_metrics_middleware)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5174", "http://127.0.0.1:5174"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
def health() -> dict:
    return {"ok": True}


@app.get("/api/system/integrations")
def get_integration_status() -> dict:
    return integration_status()


@app.get("/api/system/metrics")
def get_system_metrics() -> dict:
    return {
        "api": request_metrics_snapshot(),
        "provider": provider_metrics_snapshot(),
        "maintenance": maintenance_status(),
    }


@app.get("/api/system/backups")
def get_database_backups(limit: int = Query(20, ge=1, le=100)) -> dict:
    return {"backups": list_database_backups(limit)}


@app.post("/api/system/backups")
async def create_database_backup_endpoint() -> dict:
    return await run_in_threadpool(create_database_backup, "manual", force=True)


@app.get("/api/llm/status")
def llm_status() -> dict:
    return LLMClient().status()


@app.get("/api/llm/settings")
def get_llm_settings() -> dict:
    return llm_settings_payload()


@app.put("/api/llm/settings")
def save_llm_settings(payload: LlmSettingsUpdate) -> dict:
    try:
        return update_llm_settings(
            openai_base_url=payload.openai_base_url,
            openai_api_key=payload.openai_api_key,
            wire_api=payload.wire_api,
            auth_mode=payload.auth_mode,
            chat_model=payload.chat_model,
            llm_request_timeout_seconds=payload.llm_request_timeout_seconds,
            llm_max_output_tokens=payload.llm_max_output_tokens,
            llm_max_concurrency=payload.llm_max_concurrency,
            llm_reasoning_effort=payload.llm_reasoning_effort,
            llm_json_mode=payload.llm_json_mode,
            llm_temperature=payload.llm_temperature,
            model_context_limit=payload.model_context_limit,
            reserved_output_tokens=payload.reserved_output_tokens,
            auto_clear_context=payload.auto_clear_context,
            use_anthropic_format=payload.use_anthropic_format,
            system_prompt=payload.system_prompt,
            embedding_model=payload.embedding_model,
            embedding_backend=payload.embedding_backend,
            embedding_model_path=payload.embedding_model_path,
            allow_fake_llm=payload.allow_fake_llm,
            book_analysis_ai_final_report=payload.book_analysis_ai_final_report,
            writer_ai_quality_check=payload.writer_ai_quality_check,
            clear_api_key=payload.clear_api_key,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@app.post("/api/compat/openwrite/settings")
def import_openwrite_settings(payload: OpenWriteSettingsImport) -> dict:
    updates, report = extract_openwrite_settings(
        payload.preferences,
        include_api_key=payload.include_api_key,
    )
    if not updates:
        if report["invalid_keys"]:
            raise HTTPException(
                status_code=422,
                detail={
                    "message": "The preference object contains invalid supported settings.",
                    **report,
                },
            )
        raise HTTPException(
            status_code=400,
            detail="No supported writing settings were found in the preference object.",
        )
    try:
        result = update_llm_settings(**updates)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    return {**result, **report}


@app.post("/api/llm/test")
async def llm_test() -> dict:
    return await LLMClient().smoke_test()


@app.get("/api/presets")
def get_presets() -> List[dict]:
    return list_presets()


@app.get("/api/presets/{preset_id}")
def get_preset_detail(preset_id: str) -> dict:
    preset = get_preset(preset_id)
    if not preset:
        raise HTTPException(status_code=404, detail="Preset not found.")
    return preset


@app.post("/api/books/upload", response_model=BookRead)
async def upload_book(file: UploadFile = File(...), session: Session = Depends(get_session)) -> BookRead:
    settings = get_settings()
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in {".txt", ".md", ".epub"}:
        raise HTTPException(status_code=400, detail="只支持 txt/md/epub 文件。")

    safe_name = Path(file.filename or "book.txt").name
    target = settings.uploads_dir / f"{now_utc().strftime('%Y%m%d%H%M%S')}_{safe_name}"
    max_bytes = settings.max_upload_mb * 1024 * 1024
    written = 0
    try:
        with target.open("wb") as handle:
            while True:
                block = await file.read(1024 * 1024)
                if not block:
                    break
                written += len(block)
                if written > max_bytes:
                    raise HTTPException(
                        status_code=413,
                        detail=f"文件超过 {settings.max_upload_mb}MB 上限。",
                    )
                handle.write(block)

        text = read_book_file(target)
        chapters = split_chapters(text)
        content_sha256 = sha256_path(target)
    except HTTPException:
        target.unlink(missing_ok=True)
        raise
    except Exception as exc:
        target.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail=f"文件解析失败：{exc}") from exc

    canonical = find_canonical_book(session, content_sha256)
    if canonical:
        target.unlink(missing_ok=True)
        return to_book_read(session, canonical, deduplicated=True)

    title = Path(safe_name).stem
    book = SourceBook(
        title=title,
        filename=safe_name,
        file_path=str(target),
        status="parsed",
        word_count=count_cjk_words(text),
        chapter_count=len(chapters),
        content_sha256=content_sha256,
        provenance_json=json_dumps(
            {
                "origin": "upload",
                "parser_version": "book-parser-v2",
                "filename": safe_name,
                "content_sha256": content_sha256,
            }
        ),
    )
    session.add(book)
    session.commit()
    session.refresh(book)

    for idx, (chapter_title, content) in enumerate(chapters, start=1):
        stats = chapter_stats(content)
        session.add(
            Chapter(
                book_id=book.id,
                chapter_index=idx,
                title=chapter_title,
                content=content,
                word_count=stats["word_count"],
            )
        )
    session.commit()
    return to_book_read(session, book)


@app.get("/api/books", response_model=List[BookRead])
def list_books(session: Session = Depends(get_session)) -> List[BookRead]:
    books = session.exec(select(SourceBook).order_by(SourceBook.created_at.desc())).all()
    return [to_book_read(session, book) for book in books]


@app.get("/api/books/duplicates")
def list_duplicate_books(session: Session = Depends(get_session)) -> dict:
    groups = duplicate_groups(session)
    return {
        "groups": groups,
        "duplicate_count": sum(max(0, len(group["books"]) - 1) for group in groups),
        "message": "重复内容只做标记，删除前请先确认保留哪份分析结果。",
    }


@app.get("/api/books/{book_id}")
def get_book(book_id: int, session: Session = Depends(get_session)) -> dict:
    book = session.get(SourceBook, book_id)
    if not book:
        raise HTTPException(status_code=404, detail="Book not found.")
    chapters = session.exec(select(Chapter).where(Chapter.book_id == book_id).order_by(Chapter.chapter_index)).all()
    chapter_analysis_query = select(ChapterAnalysis).where(ChapterAnalysis.book_id == book_id)
    if book.active_analysis_run_id:
        chapter_analysis_query = chapter_analysis_query.where(ChapterAnalysis.run_id == book.active_analysis_run_id)
    chapter_analysis = {
        item.chapter_index: safe_json_loads(item.raw_json, {})
        for item in session.exec(chapter_analysis_query).all()
    }
    characters = ranked_book_characters(session, book_id, limit=80)
    relations = ranked_book_relations(session, book_id, {item.name for item in characters}, limit=120)
    fact_query = select(Fact).where(Fact.book_id == book_id)
    clue_query = select(Clue).where(Clue.book_id == book_id)
    if book.active_analysis_run_id:
        fact_query = fact_query.where(Fact.analysis_run_id == book.active_analysis_run_id)
        clue_query = clue_query.where(Clue.analysis_run_id == book.active_analysis_run_id)
    facts = session.exec(fact_query.limit(120)).all()
    clues = session.exec(clue_query.limit(80)).all()
    style_query = select(StyleProfile).where(StyleProfile.book_id == book_id)
    if book.active_analysis_run_id:
        style_query = style_query.where(StyleProfile.run_id == book.active_analysis_run_id)
    style_profiles = session.exec(style_query.order_by(StyleProfile.id)).all()
    analysis_runs = session.exec(
        select(AnalysisRun).where(AnalysisRun.book_id == book_id).order_by(AnalysisRun.created_at.desc())
    ).all()
    return {
        "book": to_book_read(session, book).model_dump(),
        "chapters": [
            {
                **({key: value for key, value in chapter_analysis.get(chapter.chapter_index, {}).items() if not key.startswith("_")}),
                "id": chapter.id,
                "chapter_index": chapter.chapter_index,
                "title": chapter.title,
                "summary": chapter.summary,
                "word_count": chapter.word_count,
            }
            for chapter in chapters
        ],
        "characters": [item.model_dump() for item in characters],
        "relations": [item.model_dump() for item in relations],
        "facts": [item.model_dump() for item in facts],
        "clues": [item.model_dump() for item in clues],
        "style_profiles": [to_style_profile_read(item).model_dump() for item in style_profiles],
        "analysis_runs": [analysis_run_payload(item) for item in analysis_runs],
    }


@app.get("/api/books/{book_id}/analysis-runs", response_model=List[AnalysisRunRead])
def list_book_analysis_runs(
    book_id: int,
    session: Session = Depends(get_session),
) -> List[AnalysisRunRead]:
    if not session.get(SourceBook, book_id):
        raise HTTPException(status_code=404, detail="Book not found.")
    runs = session.exec(
        select(AnalysisRun).where(AnalysisRun.book_id == book_id).order_by(AnalysisRun.created_at.desc())
    ).all()
    return [AnalysisRunRead(**analysis_run_payload(run)) for run in runs]


@app.get("/api/books/{book_id}/analysis-runs/{run_id}", response_model=AnalysisRunRead)
def get_book_analysis_run(
    book_id: int,
    run_id: str,
    session: Session = Depends(get_session),
) -> AnalysisRunRead:
    run = session.get(AnalysisRun, run_id)
    if not run or run.book_id != book_id:
        raise HTTPException(status_code=404, detail="Analysis run not found.")
    return AnalysisRunRead(**analysis_run_payload(run, include_result=True))


@app.post("/api/books/{book_id}/analysis-runs/{run_id}/activate", response_model=AnalysisRunRead)
def activate_book_analysis_run(
    book_id: int,
    run_id: str,
    session: Session = Depends(get_session),
) -> AnalysisRunRead:
    book = session.get(SourceBook, book_id)
    run = session.get(AnalysisRun, run_id)
    if not book or not run or run.book_id != book_id:
        raise HTTPException(status_code=404, detail="Analysis run not found.")
    if run.status != "completed":
        raise HTTPException(status_code=409, detail="Only a completed analysis run can be activated.")
    for item in session.exec(select(AnalysisRun).where(AnalysisRun.book_id == book_id)).all():
        item.is_active = item.id == run_id
        session.add(item)
    result = safe_json_loads(run.result_json, {})
    book.active_analysis_run_id = run_id
    book.summary = str(result.get("summary") or book.summary)
    style = result.get("style_profile")
    if isinstance(style, dict):
        book.style_profile_json = json_dumps(style)
    book.analysis_mode = run.mode
    book.llm_mode = run.result_source
    book.status = "analyzed"
    book.updated_at = now_utc()
    session.add(book)
    activate_analysis_chapters(session, book_id, run_id)
    session.commit()
    session.refresh(run)
    return AnalysisRunRead(**analysis_run_payload(run, include_result=True))


@app.get("/api/books/{book_id}/search")
async def search_book_memory(
    book_id: int,
    q: str = Query(..., min_length=1),
    limit: int = Query(8, ge=1, le=30),
    session: Session = Depends(get_session),
) -> dict:
    book = session.get(SourceBook, book_id)
    if not book:
        raise HTTPException(status_code=404, detail="Book not found.")
    results = await MemoryIndex().search(session, q, book_id=book_id, limit=limit)
    return {
        "book_id": book_id,
        "query": q,
        "results": results,
    }


@app.get("/api/books/{book_id}/graph")
def get_book_graph(
    book_id: int,
    limit: int = Query(120, ge=20, le=300),
    session: Session = Depends(get_session),
) -> dict:
    if not session.get(SourceBook, book_id):
        raise HTTPException(status_code=404, detail="Book not found.")
    return book_graph(session, book_id, limit)


@app.get("/api/books/{book_id}/graph/factions")
async def get_book_graph_factions(
    book_id: int,
    limit: int = Query(1000, ge=20, le=2000),
    session: Session = Depends(get_session),
) -> dict:
    book = session.get(SourceBook, book_id)
    if not book:
        raise HTTPException(status_code=404, detail="Book not found.")
    title = book.title
    graph = await run_in_threadpool(book_graph, session, book_id, limit)
    return await summarize_factions(graph.get("analysis", {}), book_title=title)


@app.get("/api/books/{book_id}/export")
def export_book_report(book_id: int, session: Session = Depends(get_session)) -> FileResponse:
    settings = get_settings()
    try:
        target = export_book_report_markdown(session, book_id, settings.data_dir / "exports")
    except ValueError:
        raise HTTPException(status_code=404, detail="Book not found.")
    return FileResponse(str(target), filename=target.name, media_type="text/markdown; charset=utf-8")


@app.post("/api/books/{book_id}/analyze", response_model=JobRead)
async def analyze_book_endpoint(
    book_id: int,
    mode: str = Query(None, pattern="^(auto|long_context|layered|deep_layered)$"),
    depth: str = Query(None, pattern="^(fast|standard|deep)$"),
) -> JobRead:
    with session_scope() as session:
        book = session.get(SourceBook, book_id)
        if not book:
            raise HTTPException(status_code=404, detail="Book not found.")
        if book.duplicate_of_id:
            raise HTTPException(status_code=409, detail=f"该书与书籍 {book.duplicate_of_id} 内容重复，请分析原始记录。")
        active_jobs = session.exec(
            select(Job).where(
                Job.job_type == "book_analysis",
                Job.status.in_(["queued", "running"]),
            )
        ).all()
        for job in active_jobs:
            existing = safe_json_loads(job.payload_json, {})
            if int(existing.get("book_id") or 0) == book_id:
                return to_job_read(job)
    job_id = await create_durable_job(
        "book_analysis",
        {"book_id": book_id, "mode": mode, "depth": depth},
        max_attempts=max(1, get_settings().book_analysis_max_attempts),
    )
    return get_job_read(job_id)


@app.websocket("/ws/books/{book_id}/analyze")
async def websocket_analyze_book(websocket: WebSocket, book_id: int):
    """
    WebSocket实时拆书进度推送
    """
    await websocket.accept()

    try:
        # 接收参数
        params = await websocket.receive_json()
        mode = params.get("mode")
        depth = params.get("depth")

        # 定义进度回调
        def progress_callback(percent: int, message: str) -> None:
            async def send_progress() -> None:
                try:
                    await websocket.send_json({
                    "type": "progress",
                    "percent": percent,
                    "message": message,
                    "timestamp": now_utc().isoformat()
                    })
                except Exception:
                    pass

            asyncio.create_task(send_progress())

        # 执行拆书
        result = await analyze_book(book_id, progress_callback, mode=mode, depth=depth)

        # 发送完成消息
        await websocket.send_json({
            "type": "completed",
            "result": result
        })

    except WebSocketDisconnect:
        pass
    except Exception as e:
        try:
            await websocket.send_json({
                "type": "error",
                "error": str(e)
            })
        except Exception:
            pass
    finally:
        try:
            await websocket.close()
        except Exception:
            pass


@app.get("/api/jobs/{job_id}", response_model=JobRead)
def get_job(job_id: str, session: Session = Depends(get_session)) -> JobRead:
    job = session.get(Job, job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found.")
    return to_job_read(job)


@app.post("/api/jobs/{job_id}/cancel", response_model=JobRead)
def cancel_job_endpoint(job_id: str) -> JobRead:
    if not request_job_cancellation(job_id):
        raise HTTPException(status_code=409, detail="任务不存在或已经结束。")
    return get_job_read(job_id)


@app.post("/api/jobs/{job_id}/retry", response_model=JobRead)
def retry_job_endpoint(job_id: str) -> JobRead:
    if not retry_job(job_id):
        raise HTTPException(status_code=409, detail="任务当前不可重试。")
    return get_job_read(job_id)


@app.post("/api/trends/fetch")
async def fetch_trends(payload: TrendFetchRequest = None, session: Session = Depends(get_session)) -> dict:
    payload = payload or TrendFetchRequest()
    try:
        from .trends import fetch_rank_metadata_with_meta

        items, provenance = await fetch_rank_metadata_with_meta(payload.source, payload.url, dynamic=payload.dynamic)
        snapshot = save_snapshot(
            session,
            payload.source,
            items,
            data_kind="live",
            provenance=provenance,
        )
    except Exception as exc:
        snapshot = save_snapshot(
            session,
            payload.source,
            [],
            note=f"实时榜单抓取失败：{exc}",
            data_kind="failed",
            status="failed",
            provenance={"source": payload.source, "error": str(exc), "dynamic": payload.dynamic},
        )
    return trend_snapshot_payload(snapshot)


@app.post("/api/trends/fetch-all")
async def fetch_all_trends(
    payload: TrendMultiFetchRequest = None,
    session: Session = Depends(get_session),
) -> dict:
    """
    一键抓取所有主流平台趋势
    """
    from .trends import fetch_multi_rank_metadata, TREND_SOURCES

    # 获取所有平台列表
    payload = payload or TrendMultiFetchRequest()
    all_sources = payload.sources or list(TREND_SOURCES.keys())

    # 并发抓取
    result = await fetch_multi_rank_metadata(
        sources=all_sources,
        per_source_limit=payload.per_source_limit,
        include_seed_fallback=payload.include_seed_fallback,
        dynamic=payload.dynamic,
    )

    # 保存每个平台的快照
    snapshots = []
    for status in result.get('status', []):
        if status['ok'] and status['count'] > 0:
            source = status['source']
            # 从结果中筛选该平台的items
            source_items = [
                item for item in result.get('items', [])
                if getattr(item, 'source', None) == source
            ]
            if source_items:
                snapshot = save_snapshot(
                    session,
                    source,
                    source_items[: payload.per_source_limit],
                    data_kind=status.get("data_kind", "live"),
                    provenance=status.get("provenance", {"source": source}),
                )
                snapshots.append({
                    'id': snapshot.id,
                    'source': snapshot.source,
                    'count': len(source_items),
                    'platform': status['platform'],
                    'data_kind': snapshot.data_kind,
                })

    return {
        'success': bool(snapshots),
        'snapshots': snapshots,
        'status': result.get('status', []),
        'total_items': len(result.get('items', [])),
        'message': f'成功抓取 {len(snapshots)} 个平台的趋势数据'
    }


@app.get("/api/trends/scheduler")
def get_trend_scheduler_status() -> dict:
    return maintenance_status()


@app.post("/api/trends/scheduler/run")
async def run_scheduled_trend_refresh() -> dict:
    return await run_trend_refresh(force=True)


@app.post("/api/trends/seed")
def seed_trends(session: Session = Depends(get_session)) -> dict:
    snapshot = save_snapshot(
        session,
        "seed_market_patterns",
        seeded_trend_items(),
        data_kind="sample",
        provenance={"origin": "built_in_sample", "explicitly_requested": True},
    )
    return trend_snapshot_payload(snapshot)


@app.post("/api/trends/import")
def import_trends(payload: TrendImportRequest, session: Session = Depends(get_session)) -> dict:
    snapshot = save_snapshot(
        session,
        payload.source,
        payload.items,
        data_kind="imported",
        provenance={"origin": "manual_import"},
    )
    return trend_snapshot_payload(snapshot)


@app.post("/api/trends/import-csv")
async def import_trends_csv(file: UploadFile = File(...), session: Session = Depends(get_session)) -> dict:
    settings = get_settings()
    max_bytes = settings.max_upload_mb * 1024 * 1024
    raw = await file.read(max_bytes + 1)
    if len(raw) > max_bytes:
        raise HTTPException(status_code=413, detail=f"文件超过 {settings.max_upload_mb}MB 上限。")
    content = raw.decode("utf-8-sig", errors="ignore")
    items = parse_csv_items(content)
    snapshot = save_snapshot(
        session,
        Path(file.filename or "trend.csv").stem,
        items,
        data_kind="imported",
        provenance={"origin": "csv_import", "filename": file.filename or "trend.csv"},
    )
    return trend_snapshot_payload(snapshot)


@app.get("/api/trends")
def list_trends(
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    session: Session = Depends(get_session),
) -> List[dict]:
    snapshots = session.exec(
        select(TrendSnapshot).order_by(TrendSnapshot.captured_at.desc()).offset(offset).limit(limit)
    ).all()
    # 返回包含items的完整数据，供总数据页面使用
    return [trend_snapshot_payload(snapshot, include_items=True) for snapshot in snapshots]


@app.get("/api/trends/overview")
def trends_overview(session: Session = Depends(get_session)) -> dict:
    snapshots = session.exec(select(TrendSnapshot).order_by(TrendSnapshot.captured_at.desc())).all()
    usable = [item for item in snapshots if item.status == "ok" and item.data_kind in {"live", "imported"} and item.item_count]
    latest_by_source = {}
    for snapshot in usable:
        latest_by_source.setdefault(snapshot.source, snapshot)
    items = []
    for snapshot in latest_by_source.values():
        normalized = normalized_trend_items(safe_json_loads(snapshot.raw_json, []))
        items.extend(item.model_dump() for item in normalized if is_valid_trend_payload(item.model_dump()))
    platform_counts = {}
    category_counts = {}
    for item in items:
        platform = str(item.get("platform") or "未知平台")
        platform_counts[platform] = platform_counts.get(platform, 0) + 1
        category = str(item.get("category") or "未分类")
        category_counts[category] = category_counts.get(category, 0) + 1
    total = max(1, len(items))
    return {
        "captured_at": now_utc().isoformat(),
        "snapshot_count": len(latest_by_source),
        "item_count": len(items),
        "data_kinds": {kind: sum(1 for item in snapshots if item.data_kind == kind) for kind in ("live", "imported", "sample", "failed")},
        "platforms": [
            {"name": name, "count": count, "percent": round(count / total * 100, 1)}
            for name, count in sorted(platform_counts.items(), key=lambda pair: pair[1], reverse=True)
        ],
        "categories": [
            {"name": name, "count": count, "percent": round(count / total * 100, 1)}
            for name, count in sorted(category_counts.items(), key=lambda pair: pair[1], reverse=True)[:30]
        ],
        "snapshots": [trend_snapshot_payload(item, include_items=False) for item in latest_by_source.values()],
        "source_health": trend_source_health(snapshots),
    }


@app.get("/api/trends/{snapshot_id}")
def get_trend(snapshot_id: int, session: Session = Depends(get_session)) -> dict:
    snapshot = session.get(TrendSnapshot, snapshot_id)
    if not snapshot:
        raise HTTPException(status_code=404, detail="Trend snapshot not found.")
    return trend_snapshot_payload(snapshot)


@app.post("/api/projects", response_model=ProjectRead)
def create_project(payload: ProjectCreate, session: Session = Depends(get_session)) -> ProjectRead:
    project = WritingProject(**payload.model_dump())
    session.add(project)
    session.commit()
    session.refresh(project)
    return to_project_read(project)


@app.post("/api/projects/material-polish")
async def polish_material(payload: MaterialPolishRequest, session: Session = Depends(get_session)) -> dict:
    return await polish_project_material(
        session,
        material=payload.material,
        title_hint=payload.title_hint,
        genre=payload.genre,
        world_type=payload.world_type,
        world_map=payload.world_map,
        writing_style=payload.writing_style,
        preset_id=payload.preset_id,
        trend_snapshot_id=payload.trend_snapshot_id,
        style_reference_book_id=payload.style_reference_book_id,
        target_words=payload.target_words,
        chapter_count=payload.chapter_count,
    )


@app.post("/api/projects/from-material", response_model=ProjectRead)
async def create_project_from_material(
    payload: ProjectMaterialPlanRequest,
    session: Session = Depends(get_session),
) -> ProjectRead:
    project = await plan_project_from_material(
        session,
        payload.material,
        payload.title_hint,
        payload.trend_snapshot_id,
        payload.style_reference_book_id,
        payload.preset_id,
        payload.target_words,
        payload.target_chapters,
    )
    return to_project_read(project)


@app.get("/api/projects", response_model=List[ProjectRead])
def list_projects(session: Session = Depends(get_session)) -> List[ProjectRead]:
    projects = session.exec(select(WritingProject).order_by(WritingProject.created_at.desc())).all()
    return [to_project_read(project) for project in projects]


@app.get("/api/projects/{project_id}")
def get_project(
    project_id: int,
    chapter_limit: int = Query(80, ge=10, le=300),
    before_chapter: int | None = Query(None, ge=1),
    session: Session = Depends(get_session),
) -> dict:
    project = session.get(WritingProject, project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found.")
    latest_plan = session.exec(
        select(func.max(ChapterPlan.chapter_no)).where(ChapterPlan.project_id == project_id)
    ).one()
    latest_draft = session.exec(
        select(func.max(Draft.chapter_no)).where(Draft.project_id == project_id)
    ).one()
    latest_chapter = max(int(latest_plan or 0), int(latest_draft or 0))
    window_end = min(latest_chapter, before_chapter or latest_chapter)
    window_start = max(1, window_end - chapter_limit + 1) if window_end else 1
    plan_query = select(ChapterPlan).where(ChapterPlan.project_id == project_id)
    draft_query = select(Draft).where(Draft.project_id == project_id)
    report_query = select(QualityReport).where(QualityReport.project_id == project_id)
    if window_end:
        plan_query = plan_query.where(ChapterPlan.chapter_no >= window_start, ChapterPlan.chapter_no <= window_end)
        draft_query = draft_query.where(Draft.chapter_no >= window_start, Draft.chapter_no <= window_end)
        report_query = report_query.where(QualityReport.chapter_no >= window_start, QualityReport.chapter_no <= window_end)
    chapter_plans = session.exec(plan_query.order_by(ChapterPlan.chapter_no)).all()
    drafts = session.exec(draft_query.order_by(Draft.chapter_no, Draft.version)).all()
    reports = session.exec(report_query.order_by(QualityReport.chapter_no)).all()
    structure = project_structure(session, project_id, chapter_start=window_start, chapter_end=window_end or None)
    characters = session.exec(select(Character).where(Character.project_id == project_id).limit(80)).all()
    relations = session.exec(select(Relation).where(Relation.project_id == project_id).limit(120)).all()
    return {
        "project": to_project_read(project).model_dump(),
        "plans": [to_plan_read(plan).model_dump() for plan in chapter_plans],
        "drafts": [to_draft_read(draft).model_dump() for draft in drafts],
        "reports": [to_report_read(report).model_dump() for report in reports],
        "arcs": structure["arcs"],
        "scenes": structure["scenes"],
        "characters": [item.model_dump() for item in characters],
        "relations": [item.model_dump() for item in relations],
        "chapter_window": {
            "start": window_start if window_end else 0,
            "end": window_end,
            "latest": latest_chapter,
            "limit": chapter_limit,
            "has_older": window_start > 1,
        },
    }


@app.get("/api/projects/{project_id}/chapters/{chapter_no}")
def get_project_chapter(
    project_id: int,
    chapter_no: int,
    session: Session = Depends(get_session),
) -> dict:
    if not session.get(WritingProject, project_id):
        raise HTTPException(status_code=404, detail="Project not found.")
    plan = session.exec(
        select(ChapterPlan).where(
            ChapterPlan.project_id == project_id,
            ChapterPlan.chapter_no == chapter_no,
        )
    ).first()
    drafts = session.exec(
        select(Draft)
        .where(Draft.project_id == project_id, Draft.chapter_no == chapter_no)
        .order_by(Draft.version, Draft.id)
    ).all()
    reports = session.exec(
        select(QualityReport)
        .where(QualityReport.project_id == project_id, QualityReport.chapter_no == chapter_no)
        .order_by(QualityReport.id)
    ).all()
    structure = project_structure(session, project_id, chapter_start=chapter_no, chapter_end=chapter_no)
    return {
        "chapter_no": chapter_no,
        "plan": to_plan_read(plan).model_dump() if plan else None,
        "drafts": [to_draft_read(draft).model_dump() for draft in drafts],
        "reports": [to_report_read(report).model_dump() for report in reports],
        "scenes": structure["scenes"],
    }


@app.post("/api/projects/{project_id}/bible", response_model=ProjectRead)
async def create_bible(
    project_id: int,
    payload: GenerateBibleRequest,
    session: Session = Depends(get_session),
) -> ProjectRead:
    project = await generate_bible_and_outline(
        session,
        project_id,
        payload.trend_snapshot_id,
        payload.extra_requirements,
        payload.preset_id,
    )
    return to_project_read(project)


@app.post("/api/projects/{project_id}/chapter-plan", response_model=ChapterPlanRead)
async def create_chapter_plan(
    project_id: int,
    payload: GenerateChapterPlanRequest,
    session: Session = Depends(get_session),
) -> ChapterPlanRead:
    try:
        plan = await generate_chapter_plan(session, project_id, payload.chapter_no, payload.user_direction)
    except (ContextBudgetExceeded, WriterContextConfigError) as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    return to_plan_read(plan)


@app.put("/api/projects/{project_id}/chapter-plan/{chapter_no}", response_model=ChapterPlanRead)
def edit_chapter_plan(
    project_id: int,
    chapter_no: int,
    payload: ChapterPlanUpdate,
    session: Session = Depends(get_session),
) -> ChapterPlanRead:
    try:
        plan = update_chapter_plan(
            session,
            project_id,
            chapter_no,
            payload.title,
            payload.arc,
            payload.brief,
            payload.detailed,
        )
    except ValueError:
        raise HTTPException(status_code=404, detail="Project not found.")
    return to_plan_read(plan)


@app.post("/api/projects/{project_id}/draft", response_model=DraftRead)
async def create_draft(
    project_id: int,
    payload: GenerateDraftRequest,
    session: Session = Depends(get_session),
) -> DraftRead:
    try:
        draft = await generate_draft(session, project_id, payload.chapter_no, payload.rewrite, payload.user_direction)
    except (ContextBudgetExceeded, WriterContextConfigError) as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    return to_draft_read(draft)


@app.put("/api/projects/{project_id}/draft/{chapter_no}", response_model=DraftRead)
async def edit_draft(
    project_id: int,
    chapter_no: int,
    payload: DraftUpdate,
    session: Session = Depends(get_session),
) -> DraftRead:
    try:
        draft = await save_manual_draft(session, project_id, chapter_no, payload.title, payload.content, payload.summary)
    except ValueError:
        raise HTTPException(status_code=404, detail="Project not found.")
    return to_draft_read(draft)


@app.post("/api/projects/{project_id}/continue", response_model=List[DraftRead])
async def continue_project(
    project_id: int,
    payload: ContinueWritingRequest,
    session: Session = Depends(get_session),
) -> List[DraftRead]:
    try:
        drafts = await continue_writing(session, project_id, payload.start_chapter, payload.count, payload.user_direction)
    except (ContextBudgetExceeded, WriterContextConfigError) as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    return [to_draft_read(draft) for draft in drafts]


@app.post("/api/projects/{project_id}/continue-job", response_model=JobRead)
async def continue_project_job(project_id: int, payload: ContinueWritingRequest) -> JobRead:
    job_id = await create_durable_job(
        "continue_writing",
        {"project_id": project_id, **payload.model_dump()},
        max_attempts=2,
    )
    return get_job_read(job_id)


@app.post("/api/projects/{project_id}/marathon-job", response_model=JobRead)
async def start_project_marathon_job(
    project_id: int,
    payload: NovelMarathonRequest,
    session: Session = Depends(get_session),
) -> JobRead:
    project = session.get(WritingProject, project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found.")
    active_jobs = session.exec(
        select(Job).where(
            Job.job_type == "novel_marathon",
            Job.status.in_(["queued", "running"]),
        )
    ).all()
    for job in active_jobs:
        existing_payload = safe_json_loads(job.payload_json, {})
        if int(existing_payload.get("project_id") or 0) == project_id:
            return to_job_read(job)

    values = payload.model_dump()
    values["minimum_chapter"] = max(values["start_chapter"], values["minimum_chapter"])
    values["max_chapter"] = max(values["minimum_chapter"], values["max_chapter"])
    job_id = await create_durable_job(
        "novel_marathon",
        {"project_id": project_id, **values},
        max_attempts=10000,
    )
    return get_job_read(job_id)


@app.get("/api/projects/{project_id}/marathon-job", response_model=JobRead)
def get_project_marathon_job(
    project_id: int,
    session: Session = Depends(get_session),
) -> JobRead:
    jobs = session.exec(
        select(Job)
        .where(Job.job_type == "novel_marathon")
        .order_by(Job.created_at.desc())
    ).all()
    for job in jobs:
        payload = safe_json_loads(job.payload_json, {})
        if int(payload.get("project_id") or 0) == project_id:
            return to_job_read(job)
    raise HTTPException(status_code=404, detail="Marathon job not found.")


@app.post("/api/projects/auto-write-job", response_model=JobRead)
async def auto_write_job(payload: AutoWriteRequest) -> JobRead:
    if payload.project_id is None and len(payload.material.strip()) < 20:
        raise HTTPException(status_code=400, detail="新项目自动写作需要至少20字素材。")
    job_id = await create_durable_job("auto_write", payload.model_dump(), max_attempts=2)
    return get_job_read(job_id)


@app.get("/api/projects/{project_id}/memory")
def get_project_memory(project_id: int, session: Session = Depends(get_session)) -> dict:
    if not session.get(WritingProject, project_id):
        raise HTTPException(status_code=404, detail="Project not found.")
    return project_memory(session, project_id)


@app.get("/api/projects/{project_id}/search")
def search_project_memory_endpoint(
    project_id: int,
    q: str = Query(..., min_length=1),
    limit: int = Query(10, ge=1, le=40),
    before_chapter: int = Query(None, ge=1),
    session: Session = Depends(get_session),
) -> dict:
    try:
        results = search_project_memory(session, project_id, q, limit=limit, before_chapter=before_chapter)
    except ValueError:
        raise HTTPException(status_code=404, detail="Project not found.")
    return {
        "project_id": project_id,
        "query": q,
        "before_chapter": before_chapter,
        "results": results,
    }


@app.get("/api/projects/{project_id}/structure")
def get_project_structure(project_id: int, session: Session = Depends(get_session)) -> dict:
    if not session.get(WritingProject, project_id):
        raise HTTPException(status_code=404, detail="Project not found.")
    return project_structure(session, project_id)


@app.get("/api/projects/{project_id}/graph")
def get_project_graph(
    project_id: int,
    limit: int = Query(160, ge=20, le=400),
    session: Session = Depends(get_session),
) -> dict:
    if not session.get(WritingProject, project_id):
        raise HTTPException(status_code=404, detail="Project not found.")
    return project_graph(session, project_id, limit)


@app.get("/api/projects/{project_id}/graph/factions")
async def get_project_graph_factions(
    project_id: int,
    limit: int = Query(1000, ge=20, le=2000),
    session: Session = Depends(get_session),
) -> dict:
    project = session.get(WritingProject, project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found.")
    title = project.title
    graph = await run_in_threadpool(project_graph, session, project_id, limit)
    return await summarize_factions(graph.get("analysis", {}), book_title=title)


@app.get("/api/projects/{project_id}/market")
def get_project_market(
    project_id: int,
    trend_snapshot_id: int = None,
    session: Session = Depends(get_session),
) -> dict:
    try:
        return project_market_reference(session, project_id, trend_snapshot_id)
    except ValueError:
        raise HTTPException(status_code=404, detail="Project not found.")


@app.get("/api/projects/{project_id}/board")
def get_project_board(project_id: int, session: Session = Depends(get_session)) -> dict:
    try:
        return project_board(session, project_id)
    except ValueError:
        raise HTTPException(status_code=404, detail="Project not found.")


@app.get("/api/projects/{project_id}/character-tasks")
def get_project_character_tasks(project_id: int, session: Session = Depends(get_session)) -> dict:
    try:
        return character_task_board(session, project_id)
    except ValueError:
        raise HTTPException(status_code=404, detail="Project not found.")


@app.get("/api/projects/{project_id}/context/{chapter_no}")
async def get_chapter_context(
    project_id: int,
    chapter_no: int,
    user_direction: str = "",
    session: Session = Depends(get_session),
) -> dict:
    try:
        return await chapter_context_package(session, project_id, chapter_no, user_direction)
    except (ContextBudgetExceeded, WriterContextConfigError) as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    except ValueError:
        raise HTTPException(status_code=404, detail="Project not found.")


@app.get("/api/projects/{project_id}/export")
def export_project(project_id: int, session: Session = Depends(get_session)) -> FileResponse:
    settings = get_settings()
    target = export_project_markdown(session, project_id, settings.data_dir / "exports")
    return FileResponse(str(target), filename=target.name, media_type="text/markdown; charset=utf-8")


@app.get("/api/projects/{project_id}/quality-debt")
def get_project_quality_debt(
    project_id: int,
    threshold: int = Query(70, ge=1, le=100),
    session: Session = Depends(get_session),
) -> dict:
    try:
        return project_quality_debt(session, project_id, threshold)
    except ValueError:
        raise HTTPException(status_code=404, detail="Project not found.")


@app.post("/api/projects/{project_id}/quality/{chapter_no}", response_model=QualityReportRead)
async def create_quality_report(project_id: int, chapter_no: int, session: Session = Depends(get_session)) -> QualityReportRead:
    draft = session.exec(
        select(Draft)
        .where(Draft.project_id == project_id, Draft.chapter_no == chapter_no)
        .order_by(Draft.version.desc())
    ).first()
    if not draft:
        raise HTTPException(status_code=404, detail="Draft not found.")
    report = await quality_check(session, project_id, chapter_no, draft.id)
    return to_report_read(report)


@app.post("/api/projects/{project_id}/chapters/{chapter_no}/revision-job", response_model=JobRead)
async def create_chapter_revision_job(
    project_id: int,
    chapter_no: int,
    payload: ChapterRevisionRequest,
    session: Session = Depends(get_session),
) -> JobRead:
    if not session.get(WritingProject, project_id):
        raise HTTPException(status_code=404, detail="Project not found.")
    draft = session.exec(
        select(Draft).where(Draft.project_id == project_id, Draft.chapter_no == chapter_no)
    ).first()
    if not draft:
        raise HTTPException(status_code=404, detail="Draft not found.")
    active_job = _active_project_job(session, project_id)
    if active_job:
        raise HTTPException(
            status_code=409,
            detail=f"项目任务 {active_job.id} 正在运行，请先暂停后再修订章节。",
        )
    job_id = await create_durable_job(
        "revise_chapter",
        {"project_id": project_id, "chapter_no": chapter_no, **payload.model_dump()},
        max_attempts=3,
    )
    return get_job_read(job_id)


@app.post("/api/projects/{project_id}/chapters/{chapter_no}/restore-job", response_model=JobRead)
async def create_draft_restore_job(
    project_id: int,
    chapter_no: int,
    payload: DraftRestoreRequest,
    session: Session = Depends(get_session),
) -> JobRead:
    if not session.get(WritingProject, project_id):
        raise HTTPException(status_code=404, detail="Project not found.")
    draft = session.get(Draft, payload.draft_id)
    if not draft or draft.project_id != project_id or draft.chapter_no != chapter_no:
        raise HTTPException(status_code=404, detail="Draft version not found.")
    active_job = _active_project_job(session, project_id)
    if active_job:
        raise HTTPException(
            status_code=409,
            detail=f"项目任务 {active_job.id} 正在运行，请先暂停后再恢复版本。",
        )
    job_id = await create_durable_job(
        "restore_draft",
        {"project_id": project_id, "chapter_no": chapter_no, "draft_id": payload.draft_id},
        max_attempts=3,
    )
    return get_job_read(job_id)


@app.get("/api/projects/{project_id}/audit")
async def audit_project(project_id: int, session: Session = Depends(get_session)) -> dict:
    try:
        return await continuity_audit(session, project_id)
    except ValueError:
        raise HTTPException(status_code=404, detail="Project not found.")


@app.delete("/api/projects/{project_id}/chapters/{chapter_no}")
def delete_project_chapter(project_id: int, chapter_no: int, session: Session = Depends(get_session)) -> dict:
    active_job = _active_project_job(session, project_id)
    if active_job:
        raise HTTPException(
            status_code=409,
            detail=f"项目任务 {active_job.id} 正在运行，请先取消任务再删除章节。",
        )
    try:
        return delete_chapter(session, project_id, chapter_no)
    except ValueError:
        raise HTTPException(status_code=404, detail="Project not found.")


@app.delete("/api/projects/{project_id}")
def delete_project_endpoint(project_id: int, session: Session = Depends(get_session)) -> dict:
    active_job = _active_project_job(session, project_id)
    if active_job:
        raise HTTPException(
            status_code=409,
            detail=f"项目任务 {active_job.id} 正在运行，请先取消任务再删除项目。",
        )
    try:
        return delete_project(session, project_id)
    except ValueError:
        raise HTTPException(status_code=404, detail="Project not found.")


def _active_project_job(session: Session, project_id: int) -> Job | None:
    jobs = session.exec(
        select(Job).where(Job.status.in_(["queued", "running"])).order_by(Job.created_at.desc())
    ).all()
    for job in jobs:
        payload = safe_json_loads(job.payload_json, {})
        if int(payload.get("project_id") or 0) == project_id:
            return job
    return None


def to_book_read(session: Session, book: SourceBook, deduplicated: bool = False) -> BookRead:
    style_profile = latest_style_profile_payload(session, book.id) or safe_json_loads(book.style_profile_json, {})
    active_run = session.get(AnalysisRun, book.active_analysis_run_id) if book.active_analysis_run_id else None
    return BookRead(
        id=book.id,
        title=book.title,
        filename=book.filename,
        status=book.status,
        word_count=book.word_count,
        chapter_count=book.chapter_count,
        summary=book.summary,
        style_profile=style_profile,
        content_sha256=book.content_sha256,
        duplicate_of_id=book.duplicate_of_id,
        deduplicated=deduplicated,
        provenance=safe_json_loads(book.provenance_json, {}),
        analysis_version=book.analysis_version,
        analysis_mode=book.analysis_mode,
        llm_mode=book.llm_mode,
        active_analysis_run_id=book.active_analysis_run_id,
        analysis_result_source=active_run.result_source if active_run else book.llm_mode,
    )


def to_style_profile_read(profile: StyleProfile) -> StyleProfileRead:
    return StyleProfileRead(
        id=profile.id,
        book_id=profile.book_id,
        run_id=profile.run_id,
        profile_type=profile.profile_type,
        tone=profile.tone,
        pacing=profile.pacing,
        sentence=profile.sentence,
        dialogue_ratio=profile.dialogue_ratio,
        description_ratio=profile.description_ratio,
        hooks=safe_json_loads(profile.hooks_json, []),
        conflicts=safe_json_loads(profile.conflicts_json, []),
        reader_rewards=safe_json_loads(profile.reader_rewards_json, []),
        lessons=safe_json_loads(profile.lessons_json, []),
        raw=safe_json_loads(profile.raw_json, {}),
    )


def latest_style_profile_payload(session: Session, book_id: int) -> dict:
    book = session.get(SourceBook, book_id)
    query = select(StyleProfile).where(StyleProfile.book_id == book_id)
    if book and book.active_analysis_run_id:
        active_profile = session.exec(
            query.where(StyleProfile.run_id == book.active_analysis_run_id).order_by(StyleProfile.id.desc())
        ).first()
        profile = active_profile
    else:
        profile = session.exec(query.order_by(StyleProfile.id.desc())).first()
    if not profile:
        return {}
    return to_style_profile_read(profile).raw or {
        "tone": profile.tone,
        "pacing": profile.pacing,
        "sentence": profile.sentence,
        "dialogue_ratio": profile.dialogue_ratio,
        "description_ratio": profile.description_ratio,
        "hooks": safe_json_loads(profile.hooks_json, []),
        "conflicts": safe_json_loads(profile.conflicts_json, []),
        "reader_rewards": safe_json_loads(profile.reader_rewards_json, []),
    }


def to_job_read(job: Job) -> JobRead:
    return JobRead(
        id=job.id,
        job_type=job.job_type,
        status=job.status,
        progress=job.progress,
        message=job.message,
        result=safe_json_loads(job.result_json, {}),
        checkpoint=safe_json_loads(job.checkpoint_json, {}),
        error=job.error,
        attempts=job.attempts,
        max_attempts=job.max_attempts,
        resumable=job.resumable,
        cancel_requested=job.cancel_requested,
        heartbeat_at=job.heartbeat_at.isoformat() if job.heartbeat_at else None,
    )


def get_job_read(job_id: str) -> JobRead:
    with session_scope() as session:
        job = session.get(Job, job_id)
        return to_job_read(job)


def trend_snapshot_payload(snapshot: TrendSnapshot, include_items: bool = True) -> dict:
    stored_analysis = safe_json_loads(snapshot.analysis_json, {})
    payload = {
        "id": snapshot.id,
        "source": snapshot.source,
        "platform": snapshot.platform,
        "channel": snapshot.channel,
        "data_kind": snapshot.data_kind,
        "status": snapshot.status,
        "item_count": snapshot.item_count,
        "parser_version": snapshot.parser_version,
        "provenance": safe_json_loads(snapshot.provenance_json, {}),
        "captured_at": snapshot.captured_at.isoformat(),
        "analysis": stored_analysis,
    }
    if include_items:
        normalized = normalized_trend_items(safe_json_loads(snapshot.raw_json, []))
        payload["items"] = [item.model_dump() for item in normalized]
        if normalized:
            refreshed = analyze_trend_items(normalized)
            for key in ("delta", "note", "fetch_status"):
                if key in stored_analysis:
                    refreshed[key] = stored_analysis[key]
            payload["analysis"] = refreshed
    return payload


def to_project_read(project: WritingProject) -> ProjectRead:
    return ProjectRead(
        id=project.id,
        title=project.title,
        genre=project.genre,
        audience=project.audience,
        protagonist=project.protagonist,
        requirements=project.requirements,
        taboo=project.taboo,
        target_words=project.target_words,
        target_chapters=project.target_chapters,
        model_name=project.model_name,
        style_reference_book_id=project.style_reference_book_id,
        bible=project.bible,
        outline=project.outline,
        plan_version=project.plan_version,
        planning=safe_json_loads(project.planning_json, {}),
        status=project.status,
    )


def to_plan_read(plan) -> ChapterPlanRead:
    return ChapterPlanRead(
        id=plan.id,
        project_id=plan.project_id,
        chapter_no=plan.chapter_no,
        title=plan.title,
        arc=plan.arc,
        brief=plan.brief,
        detailed=plan.detailed,
        entry_state=safe_json_loads(plan.entry_state_json, {}),
        exit_state=safe_json_loads(plan.exit_state_json, {}),
        quality=safe_json_loads(plan.quality_json, {}),
        status=plan.status,
    )


def to_draft_read(draft: Draft) -> DraftRead:
    return DraftRead(
        id=draft.id,
        project_id=draft.project_id,
        chapter_no=draft.chapter_no,
        title=draft.title,
        content=draft.content,
        summary=draft.summary,
        word_count=draft.word_count,
        version=draft.version,
        generation=safe_json_loads(draft.generation_json, {}),
    )


def to_report_read(report: QualityReport) -> QualityReportRead:
    return QualityReportRead(
        id=report.id,
        project_id=report.project_id,
        chapter_no=report.chapter_no,
        draft_id=report.draft_id,
        score=report.score,
        report=safe_json_loads(report.report_json, {}),
    )
