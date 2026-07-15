import hashlib
import json
import uuid
from typing import Any, Dict, Optional

from sqlmodel import Session, select

from .models import AnalysisRun, SourceBook, now_utc
from .utils import json_dumps, safe_json_loads


ANALYSIS_PIPELINE_VERSION = "book-analysis-v4"
RUNNING_STATUSES = {"created", "running", "partial", "failed"}


def analysis_config_hash(book: SourceBook, config: Dict[str, Any]) -> str:
    payload = {
        "pipeline": ANALYSIS_PIPELINE_VERSION,
        "source_sha256": book.content_sha256,
        "book_id": book.id if not book.content_sha256 else None,
        "config": config,
    }
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def prepare_analysis_run(
    session: Session,
    book: SourceBook,
    config: Dict[str, Any],
    llm_status: Dict[str, Any],
    run_id: Optional[str] = None,
) -> AnalysisRun:
    config_hash = analysis_config_hash(book, config)
    run = session.get(AnalysisRun, run_id) if run_id else None
    if run and run.book_id != book.id:
        raise ValueError("Analysis run does not belong to this book.")

    if not run:
        run = session.exec(
            select(AnalysisRun)
            .where(
                AnalysisRun.book_id == book.id,
                AnalysisRun.config_hash == config_hash,
                AnalysisRun.status.in_(["running", "partial", "failed"]),
            )
            .order_by(AnalysisRun.updated_at.desc())
        ).first()

    if run:
        run.status = "running"
        run.error = ""
        run.updated_at = now_utc()
        run.model = str(llm_status.get("chat_model") or run.model)
        run.provider_mode = str(llm_status.get("mode") or run.provider_mode)
        session.add(run)
        session.commit()
        session.refresh(run)
        return run

    run = AnalysisRun(
        id=uuid.uuid4().hex,
        book_id=int(book.id),
        config_hash=config_hash,
        mode=str(config.get("mode") or "layered"),
        depth=str(config.get("depth") or "standard"),
        model=str(llm_status.get("chat_model") or ""),
        provider_mode=str(llm_status.get("mode") or "unknown"),
        status="running",
        stage="created",
        progress=0,
        result_source="partial",
    )
    session.add(run)
    session.commit()
    session.refresh(run)
    return run


def cached_completed_run(
    session: Session,
    book: SourceBook,
    config: Dict[str, Any],
) -> Optional[AnalysisRun]:
    config_hash = analysis_config_hash(book, config)
    return session.exec(
        select(AnalysisRun)
        .where(
            AnalysisRun.book_id == book.id,
            AnalysisRun.config_hash == config_hash,
            AnalysisRun.status == "completed",
        )
        .order_by(AnalysisRun.completed_at.desc(), AnalysisRun.updated_at.desc())
    ).first()


def update_analysis_run(
    session: Session,
    run: AnalysisRun,
    *,
    stage: Optional[str] = None,
    progress: Optional[int] = None,
    checkpoint: Optional[Dict[str, Any]] = None,
    quality: Optional[Dict[str, Any]] = None,
    result_source: Optional[str] = None,
) -> AnalysisRun:
    if stage is not None:
        run.stage = stage
    if progress is not None:
        run.progress = max(run.progress, max(0, min(100, int(progress))))
    if checkpoint:
        current = safe_json_loads(run.checkpoint_json, {})
        current.update(checkpoint)
        run.checkpoint_json = json_dumps(current)
    if quality is not None:
        run.quality_json = json_dumps(quality)
    if result_source is not None:
        run.result_source = result_source
    run.status = "running"
    run.updated_at = now_utc()
    session.add(run)
    session.commit()
    return run


def complete_analysis_run(
    session: Session,
    run: AnalysisRun,
    book: SourceBook,
    result: Dict[str, Any],
    *,
    result_source: str,
    quality: Optional[Dict[str, Any]] = None,
) -> AnalysisRun:
    previous = session.exec(
        select(AnalysisRun).where(AnalysisRun.book_id == book.id, AnalysisRun.is_active == True)  # noqa: E712
    ).all()
    for item in previous:
        item.is_active = False
        session.add(item)

    run.status = "completed"
    run.stage = "completed"
    run.progress = 100
    run.result_source = result_source
    run.result_json = json_dumps(result)
    run.quality_json = json_dumps(quality or safe_json_loads(run.quality_json, {}))
    run.error = ""
    run.is_active = True
    run.completed_at = now_utc()
    run.updated_at = now_utc()
    book.active_analysis_run_id = run.id
    book.summary = str(result.get("summary") or book.summary)
    style_profile = result.get("style_profile")
    if isinstance(style_profile, dict):
        book.style_profile_json = json_dumps(style_profile)
    code_stats = result.get("code_stats") if isinstance(result.get("code_stats"), dict) else {}
    if code_stats:
        book.chapter_count = int(code_stats.get("chapter_count") or book.chapter_count or 0)
        book.word_count = int(code_stats.get("total_words") or book.word_count or 0)
    book.status = "analyzed"
    book.analysis_version = ANALYSIS_PIPELINE_VERSION
    book.analysis_mode = run.mode
    book.llm_mode = result_source
    book.analyzed_at = run.completed_at
    book.updated_at = run.updated_at
    session.add(run)
    session.add(book)
    session.commit()
    return run


def fail_analysis_run(session: Session, run: AnalysisRun, error: BaseException | str) -> AnalysisRun:
    checkpoint = safe_json_loads(run.checkpoint_json, {})
    has_artifacts = bool(checkpoint.get("completed_chapters") or checkpoint.get("completed_units"))
    run.status = "partial" if has_artifacts or run.progress > 0 else "failed"
    run.result_source = "partial" if has_artifacts else "failed"
    run.error = str(error)[:8000]
    run.updated_at = now_utc()
    session.add(run)
    session.commit()
    return run


def analysis_result_source(provider_mode: str, degraded_stages: Any = None) -> str:
    degraded = degraded_stages if isinstance(degraded_stages, list) else ([] if not degraded_stages else [degraded_stages])
    if provider_mode == "api":
        return "partial" if degraded else "api"
    if provider_mode == "demo":
        return "demo"
    if provider_mode == "disabled":
        return "failed"
    return "local_fallback"


def analysis_run_payload(run: AnalysisRun, *, include_result: bool = False) -> Dict[str, Any]:
    payload = {
        "id": run.id,
        "book_id": run.book_id,
        "config_hash": run.config_hash,
        "mode": run.mode,
        "depth": run.depth,
        "model": run.model,
        "provider_mode": run.provider_mode,
        "status": run.status,
        "stage": run.stage,
        "progress": run.progress,
        "result_source": run.result_source,
        "is_active": run.is_active,
        "reused_from_run_id": run.reused_from_run_id,
        "checkpoint": safe_json_loads(run.checkpoint_json, {}),
        "quality": safe_json_loads(run.quality_json, {}),
        "error": run.error,
        "started_at": run.started_at.isoformat() if run.started_at else None,
        "completed_at": run.completed_at.isoformat() if run.completed_at else None,
        "created_at": run.created_at.isoformat() if run.created_at else None,
        "updated_at": run.updated_at.isoformat() if run.updated_at else None,
    }
    if include_result:
        payload["result"] = safe_json_loads(run.result_json, {})
    return payload
