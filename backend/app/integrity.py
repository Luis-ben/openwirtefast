import hashlib
from pathlib import Path
from typing import Any, Dict, List, Optional

from sqlmodel import Session, select

from .models import SourceBook, now_utc
from .utils import json_dumps


ANALYSIS_VERSION = "layered-v3"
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
    return next((book for book in books if book.duplicate_of_id is None), books[0])


def duplicate_groups(session: Session) -> List[Dict[str, Any]]:
    books = session.exec(select(SourceBook).where(SourceBook.content_sha256 != "").order_by(SourceBook.id)).all()
    grouped: Dict[str, List[SourceBook]] = {}
    for book in books:
        grouped.setdefault(book.content_sha256, []).append(book)
    groups: List[Dict[str, Any]] = []
    for digest, members in grouped.items():
        if len(members) < 2:
            continue
        canonical = next((item for item in members if item.duplicate_of_id is None), members[0])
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
    effective_mode = "api_partial" if provider_mode == "api" and degraded_stages else provider_mode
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
