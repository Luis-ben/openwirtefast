import hashlib
from pathlib import Path
from typing import Any, Dict, List, Optional

from sqlmodel import Session, select

from .models import AnalysisRun, BookAnalysisReport, ChapterAnalysis, SourceBook, now_utc
from .utils import json_dumps


ANALYSIS_VERSION = "layered-v4"
PARSER_VERSION = "book-parser-v2"


def sha256_path(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def find_canonical_book(session: Session, content_sha256: str) -> Optional[SourceBook]:
    if not content_sha256:
        return None
    books = session.exec(
        select(SourceBook)
        .where(SourceBook.content_sha256 == content_sha256)
        .order_by(SourceBook.duplicate_of_id.is_(None).desc(), SourceBook.id)
    ).all()
    if not books:
        return None
    return max(books, key=lambda book: _canonical_score(session, book))


def duplicate_groups(session: Session) -> List[Dict[str, Any]]:
    books = session.exec(select(SourceBook).where(SourceBook.content_sha256 != "").order_by(SourceBook.id)).all()
    grouped: Dict[str, List[SourceBook]] = {}
    for book in books:
        grouped.setdefault(book.content_sha256, []).append(book)
    groups: List[Dict[str, Any]] = []
    for digest, members in grouped.items():
        if len(members) < 2:
            continue
        canonical = max(members, key=lambda item: _canonical_score(session, item))
        groups.append(
            {
                "content_sha256": digest,
                "canonical_id": canonical.id,
                "books": [
                    {
                        "id": item.id,
                        "title": item.title,
                        "status": item.status,
                        "created_at": item.created_at.isoformat(),
                        "duplicate_of_id": item.duplicate_of_id,
                        "has_file": Path(item.file_path).is_file(),
                    }
                    for item in members
                ],
            }
        )
    return groups


def _canonical_score(session: Session, book: SourceBook) -> tuple:
    active = session.get(AnalysisRun, book.active_analysis_run_id) if book.active_analysis_run_id else None
    if not active:
        active = session.exec(
            select(AnalysisRun)
            .where(AnalysisRun.book_id == book.id)
            .order_by(AnalysisRun.completed_at.desc(), AnalysisRun.updated_at.desc())
        ).first()
    source_score = {"api": 5, "partial": 3, "local_fallback": 2, "demo": 1}.get(
        active.result_source if active else "",
        0,
    )
    chapter_count = len(
        session.exec(select(ChapterAnalysis).where(ChapterAnalysis.book_id == book.id)).all()
    )
    report_count = len(
        session.exec(select(BookAnalysisReport).where(BookAnalysisReport.book_id == book.id)).all()
    )
    return (
        int(bool(active and active.status == "completed")),
        source_score,
        int(book.analysis_mode == "deep_layered"),
        report_count,
        chapter_count,
        int(book.status == "analyzed"),
        int(book.word_count or 0),
        book.analyzed_at.isoformat() if book.analyzed_at else "",
        -int(book.id or 0),
    )


def mark_analysis_provenance(
    session: Session,
    book_id: int,
    result: Dict[str, Any],
    llm_status: Dict[str, Any],
) -> None:
    book = session.get(SourceBook, book_id)
    if not book:
        return
    strategy = result.get("analysis_strategy") if isinstance(result, dict) else {}
    degraded_stages = result.get("degraded_stages", []) if isinstance(result, dict) else []
    degraded_stages = degraded_stages if isinstance(degraded_stages, list) else [str(degraded_stages)]
    provider_mode = str(llm_status.get("mode") or "unknown")
    result_source = str(result.get("result_source") or "") if isinstance(result, dict) else ""
    if provider_mode == "api" and (result_source == "partial" or (not result_source and degraded_stages)):
        effective_mode = "api_partial"
    else:
        effective_mode = result_source or provider_mode
    book.analysis_version = ANALYSIS_VERSION
    book.analysis_mode = str((strategy or {}).get("mode") or "")
    book.llm_mode = effective_mode
    book.analyzed_at = now_utc()
    provenance = {
        "analysis_version": ANALYSIS_VERSION,
        "parser_version": PARSER_VERSION,
        "llm": {
            "mode": effective_mode,
            "provider_mode": provider_mode,
            "chat_model": llm_status.get("chat_model"),
            "embedding_backend": llm_status.get("embedding_backend"),
            "degraded_stages": degraded_stages,
        },
        "strategy": strategy or {},
        "source_sha256": book.content_sha256,
    }
    book.provenance_json = json_dumps(provenance)
    session.add(book)
