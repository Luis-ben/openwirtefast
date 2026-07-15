import re
from typing import Any, Dict, Iterable, List, Optional

from sqlalchemy import text
from sqlmodel import Session

from .migrations import chinese_search_terms
from .models import Chunk


FTS_TABLE = "chunk_fts"


def ensure_fts(session: Session) -> bool:
    try:
        session.connection().execute(
            text(
                "CREATE VIRTUAL TABLE IF NOT EXISTS chunk_fts USING fts5("
                "chunk_id UNINDEXED, book_id UNINDEXED, chapter_id UNINDEXED, content, grams, "
                "tokenize='unicode61 remove_diacritics 2')"
            )
        )
        return True
    except Exception:
        return False


def upsert_chunk_fts(session: Session, chunks: Iterable[Chunk]) -> bool:
    if not ensure_fts(session):
        return False
    connection = session.connection()
    try:
        for chunk in chunks:
            if not chunk.id:
                continue
            connection.execute(text("DELETE FROM chunk_fts WHERE chunk_id = :chunk_id"), {"chunk_id": chunk.id})
            connection.execute(
                text(
                    "INSERT INTO chunk_fts(chunk_id, book_id, chapter_id, content, grams) "
                    "VALUES (:chunk_id, :book_id, :chapter_id, :content, :grams)"
                ),
                {
                    "chunk_id": chunk.id,
                    "book_id": chunk.book_id,
                    "chapter_id": chunk.chapter_id or 0,
                    "content": chunk.content or "",
                    "grams": chinese_search_terms(chunk.content or ""),
                },
            )
        return True
    except Exception:
        return False


def delete_book_fts(session: Session, book_id: int) -> None:
    try:
        session.connection().execute(text("DELETE FROM chunk_fts WHERE book_id = :book_id"), {"book_id": book_id})
    except Exception:
        return


def search_chunks_fts(
    session: Session,
    query: str,
    book_id: Optional[int] = None,
    analysis_run_id: Optional[str] = None,
    limit: int = 12,
) -> List[Dict[str, Any]]:
    if not query.strip() or not ensure_fts(session):
        return []
    terms = _query_terms(query)
    if not terms:
        return []
    match = " OR ".join(f'"{term.replace(chr(34), "")}"' for term in terms[:80])
    if analysis_run_id:
        sql = (
            "SELECT f.chunk_id, f.book_id, f.chapter_id, f.content, "
            "bm25(chunk_fts, 0, 0, 1.0, 0.7) AS rank "
            "FROM chunk_fts f JOIN chunk c ON c.id = CAST(f.chunk_id AS INTEGER) "
            "WHERE chunk_fts MATCH :match AND c.analysis_run_id = :analysis_run_id"
        )
    else:
        sql = (
            "SELECT chunk_id, book_id, chapter_id, content, bm25(chunk_fts, 0, 0, 1.0, 0.7) AS rank "
            "FROM chunk_fts WHERE chunk_fts MATCH :match"
        )
    params: Dict[str, Any] = {"match": match}
    if analysis_run_id:
        params["analysis_run_id"] = analysis_run_id
    if book_id is not None:
        sql += " AND f.book_id = :book_id" if analysis_run_id else " AND book_id = :book_id"
        params["book_id"] = book_id
    sql += " ORDER BY rank LIMIT :limit"
    params["limit"] = max(1, min(limit, 100))
    try:
        rows = session.connection().execute(text(sql), params).mappings().all()
    except Exception:
        return []
    results: List[Dict[str, Any]] = []
    for row in rows:
        raw_rank = float(row["rank"] or 0.0)
        score = 1.0 / (1.0 + abs(raw_rank))
        results.append(
            {
                "chunk_id": int(row["chunk_id"]),
                "book_id": int(row["book_id"]),
                "chapter_id": int(row["chapter_id"] or 0) or None,
                "content": str(row["content"] or "")[:1600],
                "score": round(score, 6),
                "retrieval": "bm25",
            }
        )
    return results


def reciprocal_rank_fusion(*ranked_lists: List[Dict[str, Any]], limit: int = 8) -> List[Dict[str, Any]]:
    merged: Dict[str, Dict[str, Any]] = {}
    for result_list in ranked_lists:
        for rank, item in enumerate(result_list, start=1):
            key = str(item.get("chunk_id") or _content_key(item.get("content", "")))
            current = merged.setdefault(key, dict(item))
            current["rrf_score"] = float(current.get("rrf_score", 0.0)) + 1.0 / (60 + rank)
            current.setdefault("retrieval_scores", {})[item.get("retrieval", "unknown")] = item.get("score", 0.0)
            if len(str(current.get("content", ""))) < len(str(item.get("content", ""))):
                current["content"] = item.get("content", "")
    values = sorted(merged.values(), key=lambda item: item.get("rrf_score", 0.0), reverse=True)
    for item in values:
        item["score"] = round(float(item.get("rrf_score", 0.0)), 6)
        item["retrieval"] = "hybrid"
    return values[: max(1, limit)]


def _backfill_missing(session: Session) -> None:
    rows = session.connection().execute(
        text(
            "SELECT c.id, c.book_id, c.chapter_id, c.content FROM chunk c "
            "LEFT JOIN chunk_fts f ON CAST(f.chunk_id AS INTEGER) = c.id WHERE f.chunk_id IS NULL"
        )
    ).mappings().all()
    if not rows:
        return
    connection = session.connection()
    for row in rows:
        connection.execute(
            text(
                "INSERT INTO chunk_fts(chunk_id, book_id, chapter_id, content, grams) "
                "VALUES (:chunk_id, :book_id, :chapter_id, :content, :grams)"
            ),
            {
                "chunk_id": row["id"],
                "book_id": row["book_id"],
                "chapter_id": row["chapter_id"] or 0,
                "content": row["content"] or "",
                "grams": chinese_search_terms(str(row["content"] or "")),
            },
        )


def _query_terms(query: str) -> List[str]:
    normalized = re.sub(r"[^0-9A-Za-z\u4e00-\u9fff]+", "", query).lower()
    terms: List[str] = []
    seen = set()
    for token in re.findall(r"[a-z0-9]{2,}|[\u4e00-\u9fff]{2,}", normalized):
        candidates = [token]
        if re.fullmatch(r"[\u4e00-\u9fff]+", token):
            candidates = [token[index : index + size] for size in (2, 3) for index in range(len(token) - size + 1)]
        for candidate in candidates:
            if candidate and candidate not in seen:
                seen.add(candidate)
                terms.append(candidate)
    return terms


def _content_key(content: Any) -> str:
    return re.sub(r"\s+", "", str(content or ""))[:240]
